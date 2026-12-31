from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langsmith import traceable

from app.config import get_settings
from app.rag.embeddings import get_embedding_client

COLLECTION_NAME = "ssei_knowledge_base"


def get_vectorstore(persist_dir: Path | None = None) -> Chroma:
    directory = persist_dir or get_settings().chroma_dir
    directory.mkdir(parents=True, exist_ok=True)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=get_embedding_client(),
        persist_directory=str(directory),
    )


@traceable(name="kb_vectorstore_ingestion")
def ingest_embedded_chunks(
    embedded_payload: dict[str, Any],
    persist_dir: Path | None = None,
    reset_collection: bool = True,
) -> dict[str, Any]:
    """Write pre-embedded KB chunks into the persisted Chroma vector store."""
    chunks: list[Document] = embedded_payload.get("chunks") or []
    vectors: list[list[float]] = embedded_payload.get("vectors") or []
    directory = persist_dir or get_settings().chroma_dir
    directory.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(directory))
    if reset_collection:
        try:
            client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    if not chunks:
        return {"ingested": 0, "collection": COLLECTION_NAME}

    ids = [f"chunk_{i}" for i in range(len(chunks))]
    documents = [c.page_content for c in chunks]
    metadatas = [
        {k: str(v) for k, v in (c.metadata or {}).items()} for c in chunks
    ]

    collection.upsert(
        ids=ids,
        embeddings=vectors,
        documents=documents,
        metadatas=metadatas,
    )
    return {
        "ingested": len(chunks),
        "collection": COLLECTION_NAME,
        "persist_directory": str(directory),
    }
