from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from langsmith import traceable

from app.config import get_settings


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_settings().app_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                thread_id TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                mobile TEXT NOT NULL DEFAULT '',
                timing TEXT NOT NULL DEFAULT '',
                queries_json TEXT NOT NULL DEFAULT '[]',
                call_started_at TEXT NOT NULL DEFAULT '',
                last_called_at TEXT NOT NULL DEFAULT '',
                turn_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        # Safe column migration for existing local DBs
        existing_cust_cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(customers)").fetchall()
        }
        for col_def in [
            ("call_started_at", "TEXT NOT NULL DEFAULT ''"),
            ("last_called_at", "TEXT NOT NULL DEFAULT ''"),
            ("turn_count", "INTEGER NOT NULL DEFAULT 0"),
        ]:
            if col_def[0] not in existing_cust_cols:
                conn.execute(
                    f"ALTER TABLE customers ADD COLUMN {col_def[0]} {col_def[1]}"
                )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transcript_id TEXT NOT NULL DEFAULT '',
                thread_id TEXT NOT NULL,
                role TEXT NOT NULL,
                transcript TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """
        )
        existing_conv_cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(conversations)").fetchall()
        }
        if "transcript_id" not in existing_conv_cols:
            conn.execute(
                "ALTER TABLE conversations ADD COLUMN transcript_id TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_thread ON conversations(thread_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_customers_mobile ON customers(mobile)"
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL,
                mobile TEXT NOT NULL,
                link TEXT NOT NULL,
                provider TEXT NOT NULL,
                status TEXT NOT NULL,
                response_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _row_to_customer(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "thread_id": row["thread_id"],
        "name": row["name"],
        "mobile": row["mobile"],
        "timing": row["timing"],
        "queries": json.loads(row["queries_json"] or "[]"),
        "call_started_at": row["call_started_at"],
        "last_called_at": row["last_called_at"],
        "turn_count": row["turn_count"],
        "updated_at": row["updated_at"],
    }


@traceable(name="db_get_customer_record")
def get_customer_record(
    thread_id: str, db_path: Path | None = None
) -> dict[str, Any]:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE thread_id = ?", (thread_id,)
        ).fetchone()
        if not row:
            return {
                "thread_id": thread_id,
                "name": "",
                "mobile": "",
                "timing": "",
                "queries": [],
                "call_started_at": "",
                "last_called_at": "",
                "turn_count": 0,
                "updated_at": "",
            }
        return _row_to_customer(row)


@traceable(name="db_lookup_customer_by_name")
def find_customer_by_name(
    name: str, db_path: Path | None = None
) -> dict[str, Any] | None:
    clean = name.strip().lower()
    if not clean:
        return None
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM customers
            WHERE LOWER(name) = ? AND mobile != ''
            ORDER BY updated_at DESC LIMIT 1
            """,
            (clean,),
        ).fetchone()
        return _row_to_customer(row) if row else None


@traceable(name="db_upsert_customer_record")
def upsert_customer_record(
    thread_id: str,
    name: str = "",
    mobile: str = "",
    timing: str = "",
    query: str = "",
    increment_turn: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    init_db(db_path)
    existing = get_customer_record(thread_id, db_path=db_path)
    merged_name = name.strip() or existing["name"]
    merged_mobile = mobile.strip() or existing["mobile"]
    merged_timing = timing.strip() or existing["timing"]
    queries: list[str] = list(existing["queries"])
    clean_query = query.strip()
    if clean_query and (not queries or queries[-1] != clean_query):
        queries.append(clean_query)

    now = _utc_now()
    call_started = existing["call_started_at"] or now
    turn_count = existing["turn_count"] + (1 if increment_turn else 0)

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO customers (
                thread_id, name, mobile, timing, queries_json,
                call_started_at, last_called_at, turn_count, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET
                name = excluded.name,
                mobile = excluded.mobile,
                timing = excluded.timing,
                queries_json = excluded.queries_json,
                call_started_at = excluded.call_started_at,
                last_called_at = excluded.last_called_at,
                turn_count = excluded.turn_count,
                updated_at = excluded.updated_at
            """,
            (
                thread_id,
                merged_name,
                merged_mobile,
                merged_timing,
                json.dumps(queries),
                call_started,
                now,
                turn_count,
                now,
            ),
        )
        conn.commit()

    return {
        "thread_id": thread_id,
        "name": merged_name,
        "mobile": merged_mobile,
        "timing": merged_timing,
        "queries": queries,
        "call_started_at": call_started,
        "last_called_at": now,
        "turn_count": turn_count,
        "updated_at": now,
    }


@traceable(name="db_save_conversation_turn")
def save_conversation_turn(
    thread_id: str,
    role: str,
    transcript: str,
    metadata: dict[str, Any] | None = None,
    transcript_id: str | None = None,
    db_path: Path | None = None,
) -> str:
    init_db(db_path)
    tid = transcript_id or str(uuid4())
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO conversations (transcript_id, thread_id, role, transcript, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                thread_id,
                role,
                transcript,
                json.dumps(metadata or {}),
                _utc_now(),
            ),
        )
        conn.commit()
    return tid


def get_conversation_history(
    thread_id: str, db_path: Path | None = None
) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, transcript_id, thread_id, role, transcript, metadata_json, created_at
            FROM conversations
            WHERE thread_id = ?
            ORDER BY id ASC
            """,
            (thread_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "transcript_id": r["transcript_id"],
                "thread_id": r["thread_id"],
                "role": r["role"],
                "transcript": r["transcript"],
                "metadata": json.loads(r["metadata_json"] or "{}"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def save_whatsapp_log(
    thread_id: str,
    mobile: str,
    link: str,
    provider: str,
    status: str,
    response: dict[str, Any],
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO whatsapp_logs (thread_id, mobile, link, provider, status, response_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (thread_id, mobile, link, provider, status, json.dumps(response), _utc_now()),
        )
        conn.commit()


def list_all_leads(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM customers ORDER BY updated_at DESC"
        ).fetchall()
        return [_row_to_customer(r) for r in rows]
