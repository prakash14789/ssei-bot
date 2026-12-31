from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from langsmith import traceable

from app.config import get_settings
from app.rag.ingestion import COLLECTION_NAME


@traceable(name="vector_retriever")
def retrieve_candidate_docs(
    query_vector: list[float],
    top_k: int | None = None,
    persist_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Retrieve top-K candidate chunks from Chroma using the precomputed query vector."""
    if not query_vector:
        return []

    settings = get_settings()
    k = top_k or settings.retriever_top_k
    directory = persist_dir or settings.chroma_dir
    if not directory.exists():
        return []

    client = chromadb.PersistentClient(path=str(directory))
    try:
        collection = client.get_collection(COLLECTION_NAME)
    except Exception:
        return []

    count = collection.count()
    if count == 0:
        return []

    results = collection.query(
        query_embeddings=[query_vector],
        n_results=min(k, count),
        include=["documents", "metadatas", "distances"],
    )

    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    distances = (results.get("distances") or [[]])[0]

    candidates: list[dict[str, Any]] = []
    for idx, (text, meta, dist) in enumerate(zip(docs, metas, distances)):
        similarity = round(max(0.0, 1.0 - float(dist)), 4)
        candidates.append(
            {
                "rank_initial": idx + 1,
                "content": text,
                "metadata": meta or {},
                "similarity_score": similarity,
            }
        )
    return candidates
