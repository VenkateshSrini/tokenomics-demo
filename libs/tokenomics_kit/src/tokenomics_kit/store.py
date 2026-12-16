"""In-memory DuckDB store: schema, views, lock-protected writes and queries. Never touches disk."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

import duckdb

from . import context
from .store_sql import TABLES, VIEWS

USAGE_COLUMNS = (
    "event_id ts session_id turn_id invocation_id parent_invocation_id depth agent_name provider model_id tier "
    "input_tokens output_tokens cache_read_tokens cache_write_tokens total_tokens model_calls tool_calls latency_ms "
    "ctx_messages_start ctx_messages_end input_breakdown_json cost_if_strong_usd cost_usd cost_no_cache_usd "
    "cost_approx priced status stop_reason flags_json cache_read_saving_usd cache_write_premium_usd"
).split()
CALL_COLUMNS = (
    "call_id ts session_id turn_id invocation_id agent_name model_id cycle_index input_tokens output_tokens "
    "cache_read_tokens cache_write_tokens latency_ms stop_reason tools_requested"
).split()


def now() -> datetime:
    """Naive UTC timestamp (DuckDB TIMESTAMP)."""
    return datetime.now(UTC).replace(tzinfo=None)


class Store:
    """Single DuckDB connection guarded by an RLock (Gradio handlers run in a thread pool)."""

    def __init__(self) -> None:
        """Open ``:memory:`` and create tables and views."""
        self._lock = threading.RLock()
        self._con: duckdb.DuckDBPyConnection | None = duckdb.connect(":memory:")
        self.init_schema()

    def init_schema(self) -> None:
        """Create all tables, then all views (dependency order = dict order)."""
        with self._lock:
            for ddl in TABLES:
                self._con.execute(ddl)
            for name, sql in VIEWS.items():
                self._con.execute(f"CREATE OR REPLACE VIEW {name} AS {sql}")

    def _exec(self, sql: str, params: list[Any] | None = None) -> Any:
        with self._lock:
            if self._con is None:
                raise RuntimeError("store is closed")
            return self._con.execute(sql, params or [])

    def _insert(self, table: str, columns: list[str], row: dict[str, Any]) -> None:
        marks = ", ".join("?" for _ in columns)
        self._exec(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})", [row.get(c) for c in columns])

    def upsert_session(
        self,
        session_id: str,
        *,
        user_id: str | None = None,
        label: str | None = None,
        app_name: str | None = None,
        run_tag: str | None = None,
    ) -> None:
        """Create the session or refresh ``last_seen_at`` (keeps first label/run_tag)."""
        ts = now()
        self._exec(
            """INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (session_id) DO UPDATE SET last_seen_at = excluded.last_seen_at,
                 label = COALESCE(sessions.label, excluded.label),
                 run_tag = COALESCE(sessions.run_tag, excluded.run_tag)""",
            [session_id, user_id, label, app_name, ts, ts, run_tag],
        )

    def insert_usage(self, row: dict[str, Any]) -> None:
        """Insert one ``usage_events`` row (missing keys become NULL)."""
        row = {"event_id": uuid.uuid4().hex, "ts": now(), **row}
        self._insert("usage_events", USAGE_COLUMNS, row)

    def insert_model_call(self, row: dict[str, Any]) -> None:
        """Insert one ``model_call_events`` row."""
        row = {"call_id": uuid.uuid4().hex, "ts": now(), **row}
        self._insert("model_call_events", CALL_COLUMNS, row)

    def insert_control(
        self, session_id: str | None, agent_name: str | None, kind: str, detail: dict[str, Any] | None = None
    ) -> None:
        """Insert a control event; the current ``turn_id`` is added to the detail automatically."""
        detail = dict(detail or {})
        turn = context.current_turn()
        if turn and "turn_id" not in detail:
            detail["turn_id"] = turn
        self._exec(
            "INSERT INTO control_events VALUES (?, ?, ?, ?, ?, ?)",
            [uuid.uuid4().hex, now(), session_id, agent_name, kind, json.dumps(detail, default=str)],
        )

    def insert_benchmark(self, row: dict[str, Any]) -> None:
        """Insert one ``benchmarks`` row."""
        cols = ["bench_id", "ts", "label", "variant", "session_id", "flags_json", "prompt_count"]
        self._insert("benchmarks", cols, {"ts": now(), **row})

    def set_flag_state(self, flag: str, value: Any) -> None:
        """Record the current value of a flag (used by ``v_feature_impact`` for status/since)."""
        self._exec(
            """INSERT INTO flag_state VALUES (?, ?, ?)
               ON CONFLICT (flag) DO UPDATE SET value = excluded.value, since = excluded.since""",
            [flag, str(value).lower() if isinstance(value, bool) else str(value), now()],
        )

    def session_totals(self, session_id: str) -> dict[str, Any]:
        """Fast aggregate for governance: tokens, cost (None if any row unpriced), model calls."""
        rows = self.query(
            """SELECT COALESCE(SUM(total_tokens), 0) AS tokens, SUM(cost_usd) AS cost_usd,
                 COUNT(*) FILTER (WHERE priced IS NOT TRUE) AS unpriced,
                 COALESCE(SUM(model_calls), 0) AS model_calls
               FROM usage_events WHERE session_id = ?""",
            [session_id],
        )
        row = rows[0]
        return {**row, "cost_usd": None if row["unpriced"] else (row["cost_usd"] or 0.0)}

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        """Run SQL and return rows as dicts."""
        with self._lock:
            cur = self._exec(sql, params)
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

    def close(self) -> None:
        """Drop everything and close the connection (idempotent)."""
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None
