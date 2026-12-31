from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]

# Load root .env first, then allow backend/.env overrides
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env", override=True)


def _sync_langsmith_env() -> None:
    """Propagate LangSmith variables so LangChain/LangGraph auto-tracing works."""
    tracing = os.getenv("LANGCHAIN_TRACING_V2", "true")
    os.environ["LANGCHAIN_TRACING_V2"] = tracing
    os.environ.setdefault("LANGSMITH_TRACING", tracing)
    if os.getenv("LANGSMITH_API_KEY"):
        os.environ.setdefault("LANGCHAIN_API_KEY", os.environ["LANGSMITH_API_KEY"])
    if os.getenv("LANGSMITH_PROJECT"):
        os.environ.setdefault("LANGCHAIN_PROJECT", os.environ["LANGSMITH_PROJECT"])
    if os.getenv("LANGSMITH_ENDPOINT"):
        os.environ.setdefault("LANGCHAIN_ENDPOINT", os.environ["LANGSMITH_ENDPOINT"])


_sync_langsmith_env()


@dataclass(frozen=True)
class Settings:
    # Gemini LLM + Embeddings (Paid API Key)
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_llm_model: str = os.getenv("GEMINI_LLM_MODEL", "gemini-2.5-flash").strip()
    gemini_embedding_model: str = os.getenv(
        "GEMINI_EMBEDDING_MODEL", "models/gemini-embedding-001"
    ).strip()
    gemini_reranker_model: str = os.getenv(
        "GEMINI_RERANKER_MODEL", os.getenv("GEMINI_LLM_MODEL", "gemini-2.5-flash")
    ).strip()

    # Sarvam STT & TTS
    sarvam_stt_tts_api_key: str = (
        os.getenv("SARVAM_STT_TTS_API_KEY", "").strip()
        or os.getenv("SARVAM_API_KEY", "").strip()
    )
    sarvam_tts_speaker: str = os.getenv("SARVAM_TTS_SPEAKER", "shubh").strip()

    # LangSmith
    langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY", "").strip()
    langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "ssei-professor-ai").strip()

    # Paths
    data_dir: Path = BACKEND_DIR / "data"
    kb_dir: Path = BACKEND_DIR / "knowledge_base"
    chroma_dir: Path = BACKEND_DIR / "data" / "chroma"
    app_db_path: Path = BACKEND_DIR / "data" / "ssei.db"
    checkpoint_db_path: Path = BACKEND_DIR / "data" / "checkpoints.db"

    # WhatsApp Automation Tool
    ssei_site_url: str = os.getenv("SSEI_SITE_URL", "https://ssei.co.in").strip()
    whatsapp_provider: str = os.getenv("WHATSAPP_PROVIDER", "mock").strip().lower()
    whatsapp_access_token: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    whatsapp_webhook_url: str = os.getenv("WHATSAPP_WEBHOOK_URL", "").strip()
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_whatsapp_from: str = os.getenv("TWILIO_WHATSAPP_FROM", "").strip()

    # RAG tuning
    chunk_size: int = int(os.getenv("RAG_CHUNK_SIZE", "800"))
    chunk_overlap: int = int(os.getenv("RAG_CHUNK_OVERLAP", "150"))
    retriever_top_k: int = int(os.getenv("RAG_RETRIEVER_TOP_K", "8"))
    reranker_top_n: int = int(os.getenv("RAG_RERANKER_TOP_N", "3"))


def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.kb_dir.mkdir(parents=True, exist_ok=True)
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    return settings
