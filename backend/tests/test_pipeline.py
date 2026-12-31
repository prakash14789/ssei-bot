from __future__ import annotations

import asyncio
import io
import os
import struct
import wave
from pathlib import Path

os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app import db
from app.audio import resample_wav_to_16khz
from app.graph import professor_graph
from app.graph.state import append_whatsapp_events, merge_customer
from app.rag.loader import load_kb_documents
from app.rag.splitter import split_kb_documents
from app.tools.whatsapp import (
    extract_spoken_mobile,
    normalize_mobile,
    send_whatsapp_link,
)


def _make_wav(samples: list[int], rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


def test_resample_wav_to_16khz():
    wav_8k = _make_wav([0, 1000, 2000, 3000], 8000)
    res = resample_wav_to_16khz(wav_8k)
    assert res["input_sample_rate"] == 8000
    assert res["output_sample_rate"] == 16000
    assert res["resampled"] is True
    assert res["sample_count"] == 8

    wav_16k = _make_wav([100, 200, 300, 400], 16000)
    res2 = resample_wav_to_16khz(wav_16k)
    assert res2["resampled"] is False
    assert res2["sample_count"] == 4


def test_spoken_mobile_extraction():
    assert extract_spoken_mobile("my number is 98765 43210") == "+919876543210"
    assert (
        extract_spoken_mobile("call me on nine eight seven six five four three two one zero")
        == "+919876543210"
    )
    assert (
        extract_spoken_mobile("double nine double eight seven seven six six five five")
        == "+919988776655"
    )


def test_customer_and_conversation_db(tmp_path: Path):
    test_db = tmp_path / "test_ssei.db"
    db.init_db(test_db)

    updated = db.upsert_customer_record(
        "t1",
        name="Rohan",
        mobile="+919876543210",
        timing="5pm",
        query="CFA fees?",
        increment_turn=True,
        db_path=test_db,
    )
    assert updated["name"] == "Rohan"
    assert updated["mobile"] == "+919876543210"
    assert updated["queries"] == ["CFA fees?"]
    assert updated["call_started_at"] != ""
    assert updated["last_called_at"] != ""
    assert updated["turn_count"] == 1

    updated2 = db.upsert_customer_record(
        "t1", query="FRM syllabus?", increment_turn=True, db_path=test_db
    )
    assert updated2["name"] == "Rohan"
    assert updated2["mobile"] == "+919876543210"
    assert updated2["queries"] == ["CFA fees?", "FRM syllabus?"]
    assert updated2["turn_count"] == 2

    tid1 = db.save_conversation_turn("t1", "user", "CFA fees?", db_path=test_db)
    tid2 = db.save_conversation_turn(
        "t1", "professor", "CFA details are on ssei.co.in", db_path=test_db
    )
    assert tid1 != tid2
    history = db.get_conversation_history("t1", db_path=test_db)
    assert len(history) == 2
    assert history[0]["transcript_id"] == tid1
    assert history[1]["transcript_id"] == tid2


def test_state_reducers():
    merged = merge_customer(
        {"name": "Ananya", "mobile": "", "timing": "", "queries": ["Q1"]},
        {"name": "", "mobile": "+919999988888", "timing": "Evening", "queries": ["Q2"]},
    )
    assert merged["name"] == "Ananya"
    assert merged["mobile"] == "+919999988888"
    assert merged["timing"] == "Evening"
    assert merged["queries"] == ["Q1", "Q2"]

    events = append_whatsapp_events([{"a": 1}], [{"b": 2}])
    assert events == [{"a": 1}, {"b": 2}]


def test_kb_loader_and_splitter():
    docs = load_kb_documents()
    assert len(docs) >= 1
    chunks = split_kb_documents(docs)
    assert len(chunks) >= 1
    assert "chunk_index" in chunks[0].metadata


def test_whatsapp_tool_missing_and_mock(monkeypatch, tmp_path: Path):
    test_db = tmp_path / "wa.db"
    monkeypatch.setattr(
        "app.tools.whatsapp.get_customer_record",
        lambda tid: db.get_customer_record(tid, db_path=test_db),
    )
    monkeypatch.setattr(
        "app.tools.whatsapp.upsert_customer_record",
        lambda **kw: db.upsert_customer_record(db_path=test_db, **kw),
    )
    monkeypatch.setattr(
        "app.tools.whatsapp.save_whatsapp_log",
        lambda **kw: db.save_whatsapp_log(db_path=test_db, **kw),
    )

    assert normalize_mobile("9876543210") == "+919876543210"

    async def _run():
        missing = await send_whatsapp_link.ainvoke(
            {"mobile_number": "", "topic": "CFA"},
            config={"configurable": {"thread_id": "t_wa"}},
        )
        assert "MISSING_MOBILE" in missing

        sent = await send_whatsapp_link.ainvoke(
            {"mobile_number": "9876543210", "topic": "CFA"},
            config={"configurable": {"thread_id": "t_wa"}},
        )
        assert "WHATSAPP_RESULT: status=mock_sent" in sent
        assert "+919876543210" in sent
        assert "https://ssei.co.in" in sent

    asyncio.run(_run())


def test_realtime_db_lookup_via_toolnode_and_concurrency(monkeypatch, tmp_path: Path):
    test_db = tmp_path / "graph_ssei.db"
    ckpt_db = tmp_path / "checkpoints.db"

    for mod in ("app.graph.professor_graph", "app.tools.whatsapp"):
        monkeypatch.setattr(
            f"{mod}.get_customer_record",
            lambda tid: db.get_customer_record(tid, db_path=test_db),
        )
        monkeypatch.setattr(
            f"{mod}.upsert_customer_record",
            lambda **kw: db.upsert_customer_record(db_path=test_db, **kw),
        )
        monkeypatch.setattr(
            f"{mod}.find_customer_by_name",
            lambda name: db.find_customer_by_name(name, db_path=test_db),
        )

    monkeypatch.setattr(
        "app.graph.professor_graph.save_conversation_turn",
        lambda **kw: db.save_conversation_turn(db_path=test_db, **kw),
    )
    monkeypatch.setattr(
        "app.tools.whatsapp.save_whatsapp_log",
        lambda **kw: db.save_whatsapp_log(db_path=test_db, **kw),
    )
    monkeypatch.setattr(
        "app.graph.professor_graph.embed_user_query", lambda q: [0.1, 0.2, 0.3]
    )
    monkeypatch.setattr(
        "app.graph.professor_graph.retrieve_candidate_docs", lambda vec: []
    )
    monkeypatch.setattr(
        "app.graph.professor_graph.rerank_documents", lambda q, docs: []
    )

    async def fake_llm(state):
        msgs = state.get("messages") or []
        last = msgs[-1]
        if isinstance(last, ToolMessage):
            return {
                "messages": [
                    AIMessage(content=f"Done! {last.content}")
                ]
            }
        q = state.get("user_query", "").lower()
        if "whatsapp" in q:
            return {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "send_whatsapp_link",
                                "args": {"mobile_number": "", "topic": "CFA"},
                                "id": "call_wa_1",
                            }
                        ],
                    )
                ]
            }
        return {
            "messages": [
                AIMessage(content=f"Prof SSEI reply to: {state['user_query']}")
            ]
        }

    monkeypatch.setattr("app.graph.professor_graph.node_professor_llm", fake_llm)

    async def _run():
        async with AsyncSqliteSaver.from_conn_string(str(ckpt_db)) as saver:
            graph = professor_graph.build_professor_graph(checkpointer=saver)
            cfg = {"configurable": {"thread_id": "student_42"}}

            # Turn 1: Student gives name + spoken phone number
            res1 = await graph.ainvoke(
                {
                    "thread_id": "student_42",
                    "user_query": "My name is Priya, my number is nine eight seven six five four three two one zero",
                },
                config=cfg,
            )
            assert res1["customer"]["name"] == "Priya"
            assert res1["customer"]["mobile"] == "+919876543210"

            # Turn 2: Student says "send me the link on WhatsApp" WITHOUT repeating number
            res2 = await graph.ainvoke(
                {
                    "thread_id": "student_42",
                    "user_query": "I have provided my number, send me the link on WhatsApp",
                },
                config=cfg,
            )
            assert "+919876543210" in res2["final_answer"]
            assert len(res2["whatsapp_events"]) == 1

            # Concurrent bulk check: 5 simultaneous student threads
            names = ["Aarav", "Bhavya", "Chirag", "Divya", "Esha"]

            async def run_student(idx: int):
                tid = f"bulk_student_{idx}"
                return await graph.ainvoke(
                    {
                        "thread_id": tid,
                        "user_query": f"My name is {names[idx]} and my number is 987654321{idx}",
                    },
                    config={"configurable": {"thread_id": tid}},
                )

            bulk_results = await asyncio.gather(*(run_student(i) for i in range(5)))
            for i, br in enumerate(bulk_results):
                assert br["customer"]["name"] == names[i]
                assert br["customer"]["mobile"] == f"+91987654321{i}"

    asyncio.run(_run())
