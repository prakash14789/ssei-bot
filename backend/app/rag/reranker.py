from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langsmith import traceable

from app.config import get_settings

RERANK_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a precision passage reranker for SSEI (Sanjay Saraf Educational Institute). "
            "Given a student query and numbered candidate passages, return ONLY a JSON array of the "
            "most relevant passage indices sorted best-first, e.g. [2, 0, 1].",
        ),
        ("human", "Query: {query}\n\nCandidates:\n{candidates}"),
    ]
)


def _lexical_overlap(query: str, text: str) -> float:
    q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    t_tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    if not q_tokens:
        return 0.0
    return len(q_tokens & t_tokens) / len(q_tokens)


@traceable(name="context_reranker")
def rerank_documents(
    query: str,
    candidates: list[dict[str, Any]],
    top_n: int | None = None,
) -> list[dict[str, Any]]:
    """
    Reranks retrieved passages using Gemini listwise scoring with deterministic
    hybrid similarity+lexical fallback, returning top-N ranked chunks.
    """
    if not candidates:
        return []

    settings = get_settings()
    limit = min(top_n or settings.reranker_top_n, len(candidates))

    if len(candidates) <= 1 or not settings.gemini_api_key:
        scored = sorted(
            candidates,
            key=lambda c: c.get("similarity_score", 0.0)
            + 0.25 * _lexical_overlap(query, c.get("content", "")),
            reverse=True,
        )
        return scored[:limit]

    formatted = "\n\n".join(
        f"[{i}] (sim={c.get('similarity_score', 0):.3f}) {c.get('content', '')[:500]}"
        for i, c in enumerate(candidates)
    )

    try:
        llm = ChatGoogleGenerativeAI(
            model=settings.gemini_reranker_model,
            google_api_key=settings.gemini_api_key,
            temperature=0,
        )
        chain = RERANK_PROMPT | llm | StrOutputParser()
        raw = chain.invoke({"query": query, "candidates": formatted})
        match = re.search(r"\[[\d,\s]+\]", raw)
        if match:
            indices = [
                int(i)
                for i in json.loads(match.group(0))
                if isinstance(i, int) and 0 <= i < len(candidates)
            ]
            seen: set[int] = set()
            ranked: list[dict[str, Any]] = []
            for idx in indices:
                if idx not in seen:
                    seen.add(idx)
                    item = dict(candidates[idx])
                    item["rerank_position"] = len(ranked) + 1
                    ranked.append(item)
            if ranked:
                return ranked[:limit]
    except Exception:
        pass

    fallback = sorted(
        candidates,
        key=lambda c: c.get("similarity_score", 0.0)
        + 0.25 * _lexical_overlap(query, c.get("content", "")),
        reverse=True,
    )
    for idx, item in enumerate(fallback[:limit]):
        item["rerank_position"] = idx + 1
    return fallback[:limit]
