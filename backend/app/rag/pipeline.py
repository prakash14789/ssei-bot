from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableLambda
from langsmith import traceable

from app.rag.embeddings import embed_kb_chunks
from app.rag.ingestion import ingest_embedded_chunks
from app.rag.loader import load_kb_documents
from app.rag.splitter import split_kb_documents


@traceable(name="kb_ingestion_pipeline")
def run_kb_ingestion(kb_dir: Path | None = None) -> dict[str, Any]:
    """
    Executes the full individually-traceable ingestion runnable chain:
    kb_document_loader | kb_text_splitter | kb_vector_embeddings | kb_vectorstore_ingestion
    """
    chain = (
        RunnableLambda(lambda d: load_kb_documents(d))
        | RunnableLambda(split_kb_documents)
        | RunnableLambda(embed_kb_chunks)
        | RunnableLambda(ingest_embedded_chunks)
    )
    return chain.invoke(kb_dir)


if __name__ == "__main__":
    result = run_kb_ingestion()
    print("KB ingestion result:", result)
