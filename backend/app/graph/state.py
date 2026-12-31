from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class CustomerInfo(TypedDict):
    name: str
    mobile: str
    timing: str
    queries: list[str]


def merge_customer(
    left: CustomerInfo | None, right: CustomerInfo | None
) -> CustomerInfo:
    """Reducer that merges non-empty customer attributes and appends unique queries."""
    base: CustomerInfo = {
        "name": (left or {}).get("name", ""),
        "mobile": (left or {}).get("mobile", ""),
        "timing": (left or {}).get("timing", ""),
        "queries": list((left or {}).get("queries", [])),
    }
    if not right:
        return base

    if right.get("name"):
        base["name"] = right["name"].strip()
    if right.get("mobile"):
        base["mobile"] = right["mobile"].strip()
    if right.get("timing"):
        base["timing"] = right["timing"].strip()

    for q in right.get("queries", []):
        clean = (q or "").strip()
        if clean and (not base["queries"] or base["queries"][-1] != clean):
            base["queries"].append(clean)

    return base


def append_whatsapp_events(
    left: list[dict[str, Any]] | None, right: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Reducer that accumulates WhatsApp link send events within the thread state."""
    return [*(left or []), *(right or [])]


class ProfessorState(TypedDict):
    thread_id: str
    messages: Annotated[list[BaseMessage], add_messages]
    user_query: str
    customer: Annotated[CustomerInfo, merge_customer]
    query_vector: list[float]
    retrieved_docs: list[dict[str, Any]]
    reranked_docs: list[dict[str, Any]]
    whatsapp_events: Annotated[list[dict[str, Any]], append_whatsapp_events]
    final_answer: str
