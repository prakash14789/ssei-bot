from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableConfig
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langsmith import traceable

from app.config import get_settings
from app.db import (
    find_customer_by_name,
    get_customer_record,
    save_conversation_turn,
    upsert_customer_record,
)
from app.graph.state import CustomerInfo, ProfessorState
from app.rag.embeddings import embed_user_query
from app.rag.reranker import rerank_documents
from app.rag.retriever import retrieve_candidate_docs
from app.tools.whatsapp import (
    extract_spoken_mobile,
    save_customer_contact,
    send_whatsapp_link,
)

PROFESSOR_TOOLS = [send_whatsapp_link, save_customer_contact]

PROFESSOR_SYSTEM_PROMPT = """You are Prof. SSEI — an approachable, knowledgeable finance professor and counselor representing Sanjay Saraf Educational Institute (SSEI, https://ssei.co.in).

Your goals:
1. Resolve student and prospective learner queries accurately using the Retrieved SSEI Knowledge Base Context below.
2. Keep spoken responses natural, concise, and clear (2–4 sentences per turn unless explaining a concept), because your reply will be spoken aloud by a talking avatar.
3. Track customer memory thoughtfully: when the user introduces themselves or shares their WhatsApp mobile number or preferred callback timing, call `save_customer_contact`.
4. WhatsApp Automation rule: Whenever the student asks for the SSEI website link, course link, or says they already shared their number and asks you to send it on WhatsApp:
   - If you already have their mobile number in Customer Memory (or they just shared it), call `send_whatsapp_link` immediately (you can pass `mobile_number=""` to fetch it directly from the database for this thread).
   - If their mobile number is missing, politely ask for their WhatsApp number so you can send the SSEI link right away.

Current Student Memory:
- Name: {customer_name}
- Mobile: {customer_mobile}
- Preferred Timing: {customer_timing}
- Call Started: {call_started_at}
- Current Time (UTC): {current_timing}

Retrieved & Reranked SSEI Knowledge Base Context:
{rag_context}
"""

PROFESSOR_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", PROFESSOR_SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="messages"),
    ]
)

_NAME_PATTERN = re.compile(
    r"(?:my name is|i am|i'm|this is)\s+([A-Za-z][A-Za-z\s]{1,30})",
    re.IGNORECASE,
)


@traceable(name="extract_customer_info")
async def node_extract_customer_info(
    state: ProfessorState, config: RunnableConfig
) -> dict[str, Any]:
    """Extract name/mobile (digits or spoken words)/query/timing into State and Lead DB."""
    thread_id = (
        state.get("thread_id")
        or (config.get("configurable") or {}).get("thread_id")
        or "default"
    )
    query = state.get("user_query", "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    existing = await asyncio.to_thread(get_customer_record, thread_id)
    extracted_name = ""
    extracted_mobile = extract_spoken_mobile(query)

    name_match = _NAME_PATTERN.search(query)
    if name_match:
        stop_words = {"and", "my", "from", "calling", "here", "please", "want", "need"}
        words = []
        for w in name_match.group(1).strip().split()[:3]:
            if w.lower() in stop_words:
                break
            words.append(w)
        extracted_name = " ".join(words)

    # Cross-session fallback: if returning user shares name but no mobile on this thread yet
    if not extracted_mobile and not existing.get("mobile") and extracted_name:
        prior = await asyncio.to_thread(find_customer_by_name, extracted_name)
        if prior and prior.get("mobile"):
            extracted_mobile = prior["mobile"]

    updated = await asyncio.to_thread(
        upsert_customer_record,
        thread_id=thread_id,
        name=extracted_name,
        mobile=extracted_mobile,
        timing=now_iso if not existing.get("timing") else "",
        query=query,
        increment_turn=True,
    )

    customer_patch: CustomerInfo = {
        "name": updated["name"],
        "mobile": updated["mobile"],
        "timing": updated["timing"] or now_iso,
        "queries": [query] if query else [],
    }
    return {
        "thread_id": thread_id,
        "customer": customer_patch,
        "messages": [HumanMessage(content=query)] if query else [],
    }


@traceable(name="graph_query_embeddings")
async def node_query_embeddings(state: ProfessorState) -> dict[str, Any]:
    query = state.get("user_query", "")
    try:
        vector = await asyncio.to_thread(embed_user_query, query)
    except Exception:
        vector = []
    return {"query_vector": vector}


@traceable(name="graph_vector_retriever")
async def node_vector_retriever(state: ProfessorState) -> dict[str, Any]:
    vector = state.get("query_vector") or []
    candidates = await asyncio.to_thread(retrieve_candidate_docs, vector)
    return {"retrieved_docs": candidates}


@traceable(name="graph_context_reranker")
async def node_context_reranker(state: ProfessorState) -> dict[str, Any]:
    query = state.get("user_query", "")
    candidates = state.get("retrieved_docs") or []
    reranked = await asyncio.to_thread(rerank_documents, query, candidates)
    return {"reranked_docs": reranked}


@traceable(name="professor_llm")
async def node_professor_llm(state: ProfessorState) -> dict[str, Any]:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("Missing GEMINI_API_KEY in .env")

    customer = state.get("customer") or {}
    reranked = state.get("reranked_docs") or []
    if reranked:
        rag_context = "\n\n".join(
            f"[Source: {d.get('metadata', {}).get('source', 'kb')}] {d.get('content', '')}"
            for d in reranked
        )
    else:
        rag_context = (
            "No specialized KB documents ingested yet. Answer generally as SSEI Professor "
            "and offer to send https://ssei.co.in on WhatsApp if needed."
        )

    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_llm_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.3,
    ).bind_tools(PROFESSOR_TOOLS)

    chain = PROFESSOR_PROMPT | llm
    response = await chain.ainvoke(
        {
            "customer_name": customer.get("name") or "Unknown",
            "customer_mobile": customer.get("mobile") or "Not provided",
            "customer_timing": customer.get("timing") or "Not specified",
            "call_started_at": customer.get("timing") or datetime.now(timezone.utc).isoformat(),
            "current_timing": datetime.now(timezone.utc).isoformat(),
            "rag_context": rag_context,
            "messages": state.get("messages") or [],
        }
    )
    return {"messages": [response]}


@traceable(name="output_and_persist")
async def node_output_and_persist(
    state: ProfessorState, config: RunnableConfig
) -> dict[str, Any]:
    """Extract final spoken response and persist transcripts (with transcript_id) + lead DB."""
    thread_id = (
        state.get("thread_id")
        or (config.get("configurable") or {}).get("thread_id")
        or "default"
    )
    messages = state.get("messages") or []

    final_text = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not msg.tool_calls:
            content = msg.content
            if isinstance(content, list):
                final_text = " ".join(
                    str(part.get("text", "")) if isinstance(part, dict) else str(part)
                    for part in content
                ).strip()
            else:
                final_text = str(content).strip()
            if final_text:
                break

    if not final_text:
        final_text = "I'm here to help with your SSEI questions. Could you please clarify that?"

    wa_events: list[dict[str, Any]] = []
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            break
        if isinstance(msg, ToolMessage) and "WHATSAPP_RESULT:" in str(msg.content):
            wa_events.append(
                {
                    "summary": str(msg.content),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )

    refreshed_customer = await asyncio.to_thread(get_customer_record, thread_id)
    user_query = state.get("user_query", "").strip()

    user_tid = ""
    if user_query:
        user_tid = await asyncio.to_thread(
            save_conversation_turn,
            thread_id=thread_id,
            role="user",
            transcript=user_query,
            metadata={"customer_mobile": refreshed_customer.get("mobile", "")},
        )
    prof_tid = await asyncio.to_thread(
        save_conversation_turn,
        thread_id=thread_id,
        role="professor",
        transcript=final_text,
        metadata={
            "retrieved_count": len(state.get("reranked_docs") or []),
            "whatsapp_triggered": bool(wa_events),
            "reply_to_transcript_id": user_tid,
        },
    )

    return {
        "final_answer": final_text,
        "customer": {
            "name": refreshed_customer.get("name", ""),
            "mobile": refreshed_customer.get("mobile", ""),
            "timing": refreshed_customer.get("timing", ""),
            "queries": refreshed_customer.get("queries", []),
        },
        "whatsapp_events": wa_events,
    }


def build_professor_graph(checkpointer: BaseCheckpointSaver | None = None):
    """Build the forward-connected async LangGraph StateGraph for SSEI Professor AI."""
    builder = StateGraph(ProfessorState)

    builder.add_node("extract_customer_info", node_extract_customer_info)
    builder.add_node("query_embeddings", node_query_embeddings)
    builder.add_node("vector_retriever", node_vector_retriever)
    builder.add_node("context_reranker", node_context_reranker)
    builder.add_node("professor_llm", node_professor_llm)
    builder.add_node("tools", ToolNode(PROFESSOR_TOOLS))
    builder.add_node("output_and_persist", node_output_and_persist)

    builder.add_edge(START, "extract_customer_info")
    builder.add_edge("extract_customer_info", "query_embeddings")
    builder.add_edge("query_embeddings", "vector_retriever")
    builder.add_edge("vector_retriever", "context_reranker")
    builder.add_edge("context_reranker", "professor_llm")
    builder.add_conditional_edges(
        "professor_llm",
        tools_condition,
        {
            "tools": "tools",
            "__end__": "output_and_persist",
        },
    )
    builder.add_edge("tools", "professor_llm")
    builder.add_edge("output_and_persist", END)

    return builder.compile(checkpointer=checkpointer)
