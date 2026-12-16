"""Overview, Sessions, Agents & Models and Efficiency pages: pure functions of ``snapshot()``."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

from .components import (
    NA,
    banner,
    esc,
    kpi_card,
    kpi_grid,
    num,
    pct,
    pill,
    table_html,
    tag,
    usd,
    wrap,
)
from .theme import PALETTE

PLOT_LAYOUT = dict(
    paper_bgcolor=PALETTE["surface"],
    plot_bgcolor=PALETTE["surface"],
    font={"color": PALETTE["text"]},
    margin={"l": 40, "r": 16, "t": 30, "b": 30},
    height=260,
    xaxis={"gridcolor": PALETTE["border"]},
    yaxis={"gridcolor": PALETTE["border"]},
)


def total_row(snap: dict[str, Any]) -> dict[str, Any]:
    """The all-sessions row of v_session_summary (empty dict before any usage)."""
    return next((r for r in snap["v_session_summary"] if r["session_id"] == "*"), {})


def price_chip(ps: dict[str, Any]) -> str:
    """Status chip for the price table (green fresh, amber stale/seed, violet synthetic)."""
    status = ps["status"]
    if status == "synthetic_only":
        return pill("SYNTHETIC DATA", "cache")
    if status == "fresh":
        return pill(
            f"prices: fresh · fetched {str(ps['fetched_at'])[:10]} · expires {str(ps['expires_at'] or '—')[:10]}",
            "good",
        )
    if status == "expired_stale":
        return pill("expired — using cached prices", "warn")
    return pill("seed prices (offline)", "warn")


def banners(ps: dict[str, Any]) -> str:
    """Unpriced / synthetic banners."""
    out = ""
    if ps["synthetic_in_use"]:
        out += banner("SYNTHETIC DATA: fake model prices are in use (demo only, not real prices).", "cache")
    if ps["unpriced_models"]:
        out += banner(
            f"Some models are unpriced: {', '.join(ps['unpriced_models'])}. Their cost shows — and is excluded from dollar totals."
        )
    return out


def ledger_html(snap: dict[str, Any]) -> str:
    """Savings ledger with two separate totals (measured, estimated); never summed together."""
    rows = snap["v_savings_ledger"]
    totals = snap["savings_totals"]
    table = table_html(
        rows,
        [
            ("feature", "feature", None),
            ("basis", "basis", tag),
            ("tokens_saved", "tokens saved", num),
            ("usd_saved", "$ saved", lambda v: usd(v)),
            ("evidence_count", "evidence", None),
            ("note", "how", None),
        ],
    )
    cards = kpi_grid(
        [
            kpi_card("Measured savings", usd(totals["measured_usd"]), "read from provider usage", "good"),
            kpi_card("Estimated savings", usd(totals["estimated_usd"], est=True), "counterfactual / chars÷4", "warn"),
        ]
    )
    return wrap(f'<div class="sec">Savings ledger</div>{cards}{table}')


def overview_html(snap: dict[str, Any]) -> str:
    """Title chip, banners and the KPI grid."""
    t, ps = total_row(snap), snap["price_status"]
    saved = next((r for r in snap["v_cache_savings"] if r["session_id"] == "*"), {})
    approx = bool(t.get("cost_approx"))
    cards = [
        kpi_card(
            "Spend (est.)", usd(t.get("cost_usd"), est=True, approx=approx), "list prices, not an invoice", "tokens"
        ),
        kpi_card(
            "Tokens",
            num(t.get("total_tokens")),
            f"in {num(t.get('input_side_tokens'))} / out {num(t.get('output_tokens'))}",
            "tokens",
        ),
        kpi_card("Output per $", num(t.get("output_per_usd")), "↑ better", "good"),
        kpi_card("Cache hit ratio", pct(t.get("cache_hit_ratio")), "↑ better", "cache"),
        kpi_card(
            "Context load",
            num(t.get("context_load"), 2) if t.get("context_load") is not None else NA,
            "input ÷ output, ↓ better",
        ),
        kpi_card("Cache savings $", usd(saved.get("saved_usd")), "net of write premium", "cache"),
        kpi_card("Turns", str(t.get("turns", 0))),
        kpi_card("Blocked calls", str(t.get("blocked_calls", 0)), tone="bad" if t.get("blocked_calls") else "neutral"),
    ]
    head = f'<div class="head"><b>Tokenomics</b>{price_chip(ps)}</div>'
    return wrap(head + banners(ps) + kpi_grid(cards))


def _fig(fig: go.Figure) -> go.Figure:
    fig.update_layout(**PLOT_LAYOUT)
    return fig


def cost_timeline_fig(snap: dict[str, Any]) -> go.Figure:
    """Cost per minute (cyan = tokens/spend)."""
    rows = [r for r in snap["v_cost_timeline"] if r["cost_usd"] is not None]
    fig = go.Figure(
        go.Scatter(
            x=[r["minute"] for r in rows],
            y=[r["cost_usd"] for r in rows],
            mode="lines+markers",
            line={"color": PALETTE["cyan"]},
        )
    )
    return _fig(fig).update_layout(title="Cost per minute (est. $)")


def cost_by_agent_fig(snap: dict[str, Any]) -> go.Figure:
    """Spend by agent across all sessions."""
    rows = [r for r in snap["v_agent_summary"] if r["session_id"] == "*" and r["cost_usd"] is not None]
    fig = go.Figure(
        go.Bar(x=[r["agent_name"] for r in rows], y=[r["cost_usd"] for r in rows], marker_color=PALETTE["cyan"])
    )
    return _fig(fig).update_layout(title="Cost by agent (est. $)")


def context_growth_fig(snap: dict[str, Any], turn_id: str | None) -> go.Figure:
    """Input-side tokens by cycle, one line per agent, for one turn."""
    rows = [r for r in snap["v_context_growth"] if r["turn_id"] == turn_id]
    fig = go.Figure()
    for agent in sorted({r["agent_name"] for r in rows}):
        pts = sorted((r for r in rows if r["agent_name"] == agent), key=lambda r: r["cycle_index"])
        fig.add_trace(
            go.Scatter(
                x=[p["cycle_index"] for p in pts],
                y=[p["input_side_tokens"] for p in pts],
                mode="lines+markers",
                name=agent,
            )
        )
    return _fig(fig).update_layout(title="Context growth per model call (input-side tokens)", xaxis_title="cycle")


def turn_choices(snap: dict[str, Any]) -> list[tuple[str, str]]:
    """(label, turn_id) pairs, newest first."""
    turns = sorted(snap["v_turns"], key=lambda r: r["ended_at"], reverse=True)
    return [
        (f"{str(t['ended_at'])[11:19]} · {t['top_agent']} · {num(t['total_tokens'])} tok", t["turn_id"]) for t in turns
    ]


def sessions_rows(snap: dict[str, Any]) -> list[list[Any]]:
    """Plain rows for the sessions Dataframe (select-able)."""
    out = []
    for r in snap["v_session_summary"]:
        out.append(
            [
                r["session_id"],
                r["turns"],
                r["total_tokens"],
                None if r["cost_usd"] is None else round(r["cost_usd"], 5),
                None if r["cache_hit_ratio"] is None else round(r["cache_hit_ratio"], 3),
                None if r["output_per_usd"] is None else round(r["output_per_usd"], 1),
            ]
        )
    return out


def session_turns_html(snap: dict[str, Any], session_id: str | None) -> str:
    """Per-turn table for a session with the orchestrator → worker tree (indented by depth) per turn."""
    if not session_id:
        return wrap('<div class="na">Select a session row.</div>')
    turns = [t for t in snap["v_turns"] if session_id == "*" or t["session_id"] == session_id]
    detail: dict[str, list[dict[str, Any]]] = {}
    for d in sorted(snap["v_turn_detail"], key=lambda r: str(r["ts"])):
        detail.setdefault(d["turn_id"], []).append(d)
    out = ""
    for t in sorted(turns, key=lambda r: r["ended_at"]):
        rows = [{**d, "agent_tree": esc(d["agent_tree"]).replace(" ", "&nbsp;")} for d in detail.get(t["turn_id"], [])]
        inner = table_html(
            rows,
            [
                ("agent_tree", "agent", lambda v: v),
                ("model_id", "model", None),
                ("input_tokens", "in", num),
                ("output_tokens", "out", num),
                ("model_calls", "calls", None),
                ("cost_usd", "cost", lambda v: usd(v, est=True)),
            ],
        )
        out += (
            f"<details><summary>{esc(str(t['ended_at'])[11:19])} · {num(t['total_tokens'])} tokens · {usd(t['cost_usd'], est=True)} · "
            f"{t['model_calls']} calls · {esc(t['agents'])}</summary>{inner}</details>"
        )
    return wrap(out or '<div class="na">No turns yet.</div>')


def agents_models_html(snap: dict[str, Any]) -> str:
    """Agent and model summaries with spend-share bars; flags the most expensive agent."""
    agents = sorted((r for r in snap["v_agent_summary"] if r["session_id"] == "*"), key=lambda r: -(r["cost_usd"] or 0))

    def share(v: float | None) -> str:
        return (
            NA
            if v is None
            else f'<div class="bar" style="width:140px"><span style="width:{v * 100:.0f}%;background:{PALETTE["cyan"]}"></span></div> {v * 100:.0f}%'
        )

    top = (
        f"<div>Most expensive agent: <b>{esc(agents[0]['agent_name'])}</b></div>"
        if agents and agents[0]["cost_usd"]
        else ""
    )
    a = table_html(
        agents,
        [
            ("agent_name", "agent", None),
            ("invocations", "invocations", None),
            ("total_tokens", "tokens", num),
            ("cost_usd", "cost", lambda v: usd(v, est=True)),
            ("cost_share", "share", share),
            ("avg_model_calls", "avg model calls", lambda v: num(v, 1)),
        ],
    )
    models = sorted(snap["v_model_summary"], key=lambda r: -(r["cost_usd"] or 0))
    m = table_html(
        models,
        [
            ("model_id", "model", None),
            ("invocations", "invocations", None),
            ("total_tokens", "tokens", num),
            ("cost_usd", "cost", lambda v: usd(v, est=True)),
            ("cost_share", "share", share),
        ],
    )
    return wrap(f'<div class="sec">Agents</div>{top}{a}<div class="sec">Models</div>{m}')


def efficiency_html(snap: dict[str, Any]) -> str:
    """Four efficiency signals per session plus rule-based hints."""
    rows = [r for r in snap["v_session_summary"]]
    table = table_html(
        rows,
        [
            ("session_id", "session", None),
            ("output_per_usd", "Output/$ ↑", num),
            ("context_load", "Context load ↓", lambda v: num(v, 2)),
            ("cache_hit_ratio", "Cache hit ↑", pct),
            ("session_id", "Reasoning ratio", lambda v: '<span class="na" title="not reported by provider">n/a</span>'),
        ],
    )
    hints = "".join(f'<div class="chip warn">{esc(h["text"])}</div><br>' for h in snap.get("hints", []))
    return wrap(
        f'<div class="sec">Efficiency signals</div>{table}<div class="sec">What would help</div>{hints or "No suggestions right now."}'
    )
