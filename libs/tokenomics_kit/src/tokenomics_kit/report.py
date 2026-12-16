"""Read-side API: report, snapshot, last_turn, turn_detail. Selects from views only."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from . import pricing, runtime
from .flags import FlagSet
from .store import Store

TABLES = ["sessions", "usage_events", "control_events", "benchmarks", "model_call_events", "flag_state"]
VIEWS = [
    "v_turns",
    "v_session_summary",
    "v_agent_summary",
    "v_model_summary",
    "v_cost_timeline",
    "v_cache_savings",
    "v_control_summary",
    "v_bench_compare",
    "v_feature_impact",
    "v_savings_ledger",
    "v_context_growth",
    "v_input_composition",
    "v_turn_detail",
    "v_output_cap_util",
]
RAW_LIMIT = 5000

# "What would help" rules: (id, predicate(ctx) -> bool, text). ctx = {summary, agents, flags, composition}.
HINTS: list[tuple[str, Callable[[dict[str, Any]], bool], str]] = [
    (
        "caching",
        lambda c: not c["flags"]["prompt_caching"] and (c["summary"].get("cache_hit_ratio") or 0) < 0.1,
        "Cache hit ratio is low or unreported: enable prompt_caching (needs a large, stable system prompt).",
    ),
    (
        "expensive_agent",
        lambda c: not c["flags"]["model_routing"] and any((a.get("cost_share") or 0) > 0.6 for a in c["agents"]),
        "One agent is more than 60% of spend: consider model_routing or output_caps for that agent.",
    ),
    (
        "tool_results",
        lambda c: (
            not c["flags"]["tool_result_cap"]
            and any((r.get("tool_results_tokens") or 0) > 1000 for r in c["composition"])
        ),
        "Tool results average over ~1,000 tokens per call: enable tool_result_cap.",
    ),
    (
        "budget",
        lambda c: not c["flags"]["budget_enforcement"] and (c["summary"].get("cost_usd") or 0) > 0,
        "No spend limit is active: enable budget_enforcement before sharing the demo.",
    ),
]


def _tk() -> runtime.Tokenomics:
    tk = runtime.get()
    if tk is None:
        raise RuntimeError("tokenomics_kit is not started: call tk.start(...) first")
    return tk


def hints(store: Store, flags: FlagSet, session_id: str = "*") -> list[dict[str, str]]:
    """Rule-based suggestions for the given session scope."""
    ctx = {
        "summary": next(iter(store.query("SELECT * FROM v_session_summary WHERE session_id = ?", [session_id])), {}),
        "agents": store.query("SELECT * FROM v_agent_summary WHERE session_id = ?", [session_id]),
        "flags": flags.as_dict(),
        "composition": store.query(
            "SELECT * FROM v_input_composition" + ("" if session_id == "*" else " WHERE session_id = ?"),
            [] if session_id == "*" else [session_id],
        ),
    }
    return [{"id": i, "text": t} for i, pred, t in HINTS if _safe(pred, ctx)]


def _safe(pred: Callable[[dict[str, Any]], bool], ctx: dict[str, Any]) -> bool:
    try:
        return bool(pred(ctx))
    except Exception:
        return False


def price_status(tk: runtime.Tokenomics) -> dict[str, Any]:
    """Price table state plus which models in use are synthetic or unpriced."""
    table = pricing.get_table()
    used = tk.store.query("SELECT DISTINCT model_id, provider, priced FROM usage_events WHERE status <> 'blocked'")
    synthetic = [u for u in used if pricing.is_synthetic(u["model_id"], u["provider"])]
    status = "synthetic_only" if used and len(synthetic) == len(used) else table.status
    return {
        "status": status,
        "origin": table.origin,
        "fetched_at": table.fetched_at,
        "expires_at": table.expires_at,
        "ttl_days": tk.config.prices_ttl_days,
        "error": table.error,
        "synthetic_in_use": bool(synthetic),
        "unpriced_models": sorted({u["model_id"] for u in used if not u["priced"] and u["model_id"]}),
        "models": table.models,
    }


def savings_totals(store: Store) -> dict[str, float | None]:
    """Measured and estimated dollar savings, kept separate (never merged)."""
    out: dict[str, float | None] = {"measured_usd": None, "estimated_usd": None}
    for row in store.query("SELECT basis, SUM(usd_saved) AS usd FROM v_savings_ledger GROUP BY basis"):
        if row["basis"] in ("measured", "estimated"):
            out[f"{row['basis']}_usd"] = row["usd"]
    return out


def report(session_id: str | None = None) -> dict[str, Any]:
    """KPI summary for one session, or all sessions when ``session_id`` is None."""
    tk = _tk()
    sid = session_id or "*"
    summary = next(iter(tk.store.query("SELECT * FROM v_session_summary WHERE session_id = ?", [sid])), {})
    return {
        "session_id": sid,
        "summary": summary,
        "cache_savings": next(iter(tk.store.query("SELECT * FROM v_cache_savings WHERE session_id = ?", [sid])), {}),
        "savings_totals": savings_totals(tk.store),
        "hints": hints(tk.store, tk.flags, sid),
        "price_status": price_status(tk),
    }


def snapshot() -> dict[str, Any]:
    """Every table and view as a list of dicts, plus ``flags``, ``price_status``, ``savings_totals``, ``hints``."""
    tk = _tk()
    out: dict[str, Any] = {}
    for name in TABLES:
        order = " ORDER BY ts DESC" if name in ("usage_events", "control_events", "model_call_events") else ""
        out[name] = tk.store.query(f"SELECT * FROM {name}{order} LIMIT {RAW_LIMIT}")
    for name in VIEWS:
        out[name] = tk.store.query(f"SELECT * FROM {name}")
    out["flags"] = {**tk.flags.as_dict(), "_since": {k: tk.flags.since(k) for k in tk.flags.as_dict()}}
    out["price_status"] = price_status(tk)
    out["savings_totals"] = savings_totals(tk.store)
    out["hints"] = hints(tk.store, tk.flags, "*")
    return out


def last_turn(session_id: str) -> dict[str, Any] | None:
    """Cost, tokens and cache hit of the latest top-level turn of ``session_id``."""
    rows = _tk().store.query("SELECT * FROM v_turns WHERE session_id = ? ORDER BY ended_at DESC LIMIT 1", [session_id])
    return rows[0] if rows else None


def _tree(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order invocation rows parent-first, children by finish time."""
    by_parent: dict[str | None, list[dict[str, Any]]] = {}
    ids = {r["invocation_id"] for r in rows}
    for r in sorted(rows, key=lambda r: r["ts"]):
        key = r["parent_invocation_id"] if r["parent_invocation_id"] in ids else None
        by_parent.setdefault(key, []).append(r)
    out: list[dict[str, Any]] = []

    def walk(parent: str | None) -> None:
        for r in by_parent.get(parent, []):
            out.append(r)
            walk(r["invocation_id"])

    walk(None)
    return out


def turn_detail(turn_id: str) -> dict[str, Any]:
    """Full evidence of one turn: agent tree, model calls, control events, flags, composition."""
    st = _tk().store
    agents = _tree(st.query("SELECT * FROM v_turn_detail WHERE turn_id = ?", [turn_id]))
    events = st.query(
        "SELECT ts, agent_name, kind, detail_json FROM control_events"
        " WHERE json_extract_string(detail_json, '$.turn_id') = ? ORDER BY ts",
        [turn_id],
    )
    for e in events:
        e["detail"] = json.loads(e.pop("detail_json"))
    return {
        "turn_id": turn_id,
        "agents": agents,
        "model_calls": st.query("SELECT * FROM model_call_events WHERE turn_id = ? ORDER BY ts", [turn_id]),
        "control_events": events,
        "flags": json.loads(agents[0]["flags_json"]) if agents and agents[0]["flags_json"] else {},
        "composition": [
            {"agent": a["agent_name"], **json.loads(a["input_breakdown_json"])}
            for a in agents
            if a["input_breakdown_json"]
        ],
    }
