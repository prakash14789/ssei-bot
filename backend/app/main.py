from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langsmith import traceable
from pydantic import BaseModel

from app.audio import (
    resample_wav_to_16khz,
    sarvam_stt,
    sarvam_tts,
    verify_and_resample_tts_audio,
)
from app.config import get_settings
from app.db import (
    get_conversation_history,
    get_customer_record,
    init_db,
    list_all_leads,
)
from app.graph.professor_graph import build_professor_graph
from app.rag.pipeline import run_kb_ingestion


class ChatTurnRequest(BaseModel):
    message: str
    thread_id: str | None = None
    speak: bool = False


class IngestRequest(BaseModel):
    kb_dir: str | None = None


_thread_locks: dict[str, asyncio.Lock] = {}


def _get_thread_lock(thread_id: str) -> asyncio.Lock:
    lock = _thread_locks.get(thread_id)
    if lock is None:
        lock = asyncio.Lock()
        _thread_locks[thread_id] = lock
    return lock


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db(settings.app_db_path)

    async with AsyncSqliteSaver.from_conn_string(
        str(settings.checkpoint_db_path)
    ) as checkpointer:
        app.state.checkpointer = checkpointer
        app.state.graph = build_professor_graph(checkpointer=checkpointer)
        yield


app = FastAPI(
    title="SSEI Professor AI Backend",
    description="LangChain + LangGraph + LangSmith observable RAG & voice agent",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "llm_model": settings.gemini_llm_model,
        "embedding_model": settings.gemini_embedding_model,
        "whatsapp_provider": settings.whatsapp_provider,
        "langsmith_project": settings.langsmith_project,
        "has_gemini_key": bool(settings.gemini_api_key),
        "has_sarvam_key": bool(settings.sarvam_stt_tts_api_key),
        "has_langsmith_key": bool(settings.langsmith_api_key),
    }


@traceable(name="ssei_voice_turn")
async def _execute_voice_turn(
    audio_bytes: bytes,
    thread_id: str,
    input_sample_rate: int | None,
    graph: Any,
) -> dict[str, Any]:
    resampled = resample_wav_to_16khz(audio_bytes, input_sample_rate)
    stt = await sarvam_stt(resampled["wav_bytes"])
    transcript = stt["transcript"]

    if not transcript:
        return {
            "thread_id": thread_id,
            "user_transcript": "",
            "reply_text": "",
            "audio_base64": "",
            "customer": get_customer_record(thread_id),
            "whatsapp_events": [],
            "retrieved_count": 0,
            "transcript_ids": [],
        }

    async with _get_thread_lock(thread_id):
        result = await graph.ainvoke(
            {"thread_id": thread_id, "user_query": transcript},
            config={
                "configurable": {"thread_id": thread_id},
                "metadata": {"thread_id": thread_id, "channel": "voice"},
            },
        )

    reply_text = result.get("final_answer", "")
    tts = await sarvam_tts(reply_text)
    tts_checked = verify_and_resample_tts_audio(tts["audio_base64"])
    history = get_conversation_history(thread_id)
    latest_ids = [h["transcript_id"] for h in history[-2:]]

    return {
        "thread_id": thread_id,
        "user_transcript": transcript,
        "reply_text": reply_text,
        "audio_base64": tts_checked["audio_base64"],
        "sample_rate": tts_checked["sample_rate"],
        "customer": result.get("customer") or get_customer_record(thread_id),
        "whatsapp_events": result.get("whatsapp_events") or [],
        "retrieved_count": len(result.get("reranked_docs") or []),
        "transcript_ids": latest_ids,
    }


@app.post("/api/voice-turn")
async def voice_turn(
    audio: UploadFile = File(...),
    thread_id: str = Form(default=""),
    input_sample_rate: int | None = Form(default=None),
) -> dict[str, Any]:
    tid = thread_id.strip() or str(uuid4())
    raw_bytes = await audio.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload")

    try:
        return await _execute_voice_turn(
            raw_bytes, tid, input_sample_rate, app.state.graph
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@traceable(name="ssei_text_turn")
async def _execute_text_turn(
    message: str, thread_id: str, speak: bool, graph: Any
) -> dict[str, Any]:
    async with _get_thread_lock(thread_id):
        result = await graph.ainvoke(
            {"thread_id": thread_id, "user_query": message},
            config={
                "configurable": {"thread_id": thread_id},
                "metadata": {"thread_id": thread_id, "channel": "text"},
            },
        )

    reply_text = result.get("final_answer", "")
    audio_b64 = ""
    if speak and reply_text:
        tts = await sarvam_tts(reply_text)
        checked = verify_and_resample_tts_audio(tts["audio_base64"])
        audio_b64 = checked["audio_base64"]

    history = get_conversation_history(thread_id)
    latest_ids = [h["transcript_id"] for h in history[-2:]]

    return {
        "thread_id": thread_id,
        "user_transcript": message,
        "reply_text": reply_text,
        "audio_base64": audio_b64,
        "customer": result.get("customer") or get_customer_record(thread_id),
        "whatsapp_events": result.get("whatsapp_events") or [],
        "retrieved_count": len(result.get("reranked_docs") or []),
        "transcript_ids": latest_ids,
    }


@app.post("/api/chat-turn")
async def chat_turn(req: ChatTurnRequest) -> dict[str, Any]:
    tid = (req.thread_id or "").strip() or str(uuid4())
    clean = req.message.strip()
    if not clean:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    try:
        return await _execute_text_turn(clean, tid, req.speak, app.state.graph)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/kb/ingest")
async def ingest_kb(req: IngestRequest | None = None) -> dict[str, Any]:
    try:
        target = Path(req.kb_dir) if (req and req.kb_dir) else None
        return await asyncio.to_thread(run_kb_ingestion, target)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/threads/{thread_id}")
async def get_thread(thread_id: str) -> dict[str, Any]:
    state_snapshot = await app.state.graph.aget_state(
        {"configurable": {"thread_id": thread_id}}
    )
    return {
        "thread_id": thread_id,
        "customer": get_customer_record(thread_id),
        "conversations": get_conversation_history(thread_id),
        "checkpoint_values": {
            "customer": (state_snapshot.values or {}).get("customer"),
            "final_answer": (state_snapshot.values or {}).get("final_answer"),
            "message_count": len((state_snapshot.values or {}).get("messages") or []),
        },
    }


@app.get("/api/leads")
def get_leads() -> dict[str, Any]:
    return {"leads": list_all_leads()}
