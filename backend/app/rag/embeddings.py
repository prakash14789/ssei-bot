from __future__ import annotations

from typing import Any

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langsmith import traceable

from app.config import get_settings


def get_embedding_client() -> GoogleGenerativeAIEmbeddings:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("Missing GEMINI_API_KEY in .env")
    return GoogleGenerativeAIEmbeddings(
        model=settings.gemini_embedding_model,
        google_api_key=settings.gemini_api_key,
    )


@traceable(name="kb_vector_embeddings")
def embed_kb_chunks(chunks: list[Document]) -> dict[str, Any]:
    """Compute embeddings for all KB chunks using the configured embedding model."""
    if not chunks:
        return {"chunks": [], "vectors": [], "model": get_settings().gemini_embedding_model}

    client = get_embedding_client()
    texts = [doc.page_content for doc in chunks]
    vectors = client.embed_documents(texts)
    return {
        "chunks": chunks,
        "vectors": vectors,
        "count": len(vectors),
        "dimensions": len(vectors[0]) if vectors else 0,
        "model": get_settings().gemini_embedding_model,
    }


@traceable(name="query_embeddings")
def embed_user_query(query: str) -> list[float]:
    """Embed a single live user query using the configured embedding model."""
    clean = query.strip()
    if not clean:
        return []
    client = get_embedding_client()
    return client.embed_query(clean)
