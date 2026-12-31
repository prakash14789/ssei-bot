from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document
from langsmith import traceable
from pypdf import PdfReader

from app.config import get_settings

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}


@traceable(name="kb_document_loader")
def load_kb_documents(kb_dir: Path | None = None) -> list[Document]:
    """Load .pdf, .md, and .txt files from the knowledge_base directory."""
    directory = kb_dir or get_settings().kb_dir
    if not directory.exists():
        return []

    documents: list[Document] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if path.suffix.lower() == ".pdf":
            reader = PdfReader(str(path))
            for page_idx, page in enumerate(reader.pages):
                text = (page.extract_text() or "").strip()
                if text:
                    documents.append(
                        Document(
                            page_content=text,
                            metadata={"source": path.name, "page": page_idx + 1},
                        )
                    )
        else:
            text = path.read_text(encoding="utf-8").strip()
            if text:
                documents.append(
                    Document(
                        page_content=text,
                        metadata={"source": path.name},
                    )
                )

    return documents
