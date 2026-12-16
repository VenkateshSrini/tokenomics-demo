"""Controls page helpers (activity log, prices card) and A/B result card."""

from __future__ import annotations

import json
from typing import Any

from .components import banner, esc, kpi_card, kpi_grid, num, table_html, usd, wrap
from .views_overview import price_chip


def activity_html(snap: dict[str, Any], limit: int = 100) -> str:
    """Newest-first control-event log."""
    rows = []
    for e in snap["control_events"][:limit]:
        detail = json.loads(e["detail_json"] or "{}")
        detail.pop("turn_id", None)
        rows.append(
            {
                "time": str(e["ts"])[11:19],
                "kind": e["kind"],
                "agent": e["agent_name"],
                "detail": ", ".join(f"{k}={v}" for k, v in list(detail.items())[:6]),
            }
        )
    table = table_html(
        rows,
        [("time", "time", None), ("kind", "kind", None), ("agent", "agent", None), ("detail", "detail", None)],
        "No control events yet.",
    )
    return wrap(f'<div class="sec">Activity log (newest first)</div>{table}')


def prices_html(snap: dict[str, Any], message: str = "") -> str:
    """Prices card: status, origin, timestamps, TTL (read-only) and the active rate table."""
    ps = snap["price_status"]
    cards = kpi_grid(
        [
            kpi_card("Status", price_chip(ps)),
            kpi_card("Origin", esc(ps["origin"])),
            kpi_card("Fetched", esc(str(ps["fetched_at"] or "—")[:19])),
            kpi_card("Expires", esc(str(ps["expires_at"] or "—")[:19])),
            kpi_card("TTL (days, from .env)", esc(ps["ttl_days"])),
        ]
    )
    table = table_html(
        ps["models"],
        [
            ("match", "model", None),
            ("input", "input", lambda v: usd(v, digits=3)),
            ("output", "output", lambda v: usd(v, digits=3)),
            ("cache_read", "cache read", lambda v: usd(v, digits=3)),
            ("cache_write_5m", "write 5m", lambda v: usd(v, digits=3)),
            ("synthetic", "synthetic", lambda v: "yes" if v else "no"),
        ],
    )
    msg = banner(message, "warn") if message else ""
    return wrap(f'<div class="sec">Prices ($ per million tokens)</div>{msg}{cards}{table}')


def bench_html(result: dict[str, Any]) -> str:
    """A/B result card: tokens, calls, cost, per-turn cost, % saving, verdict and honesty note."""
    rows = [
        {"metric": "tokens", "A": num(result["a_tokens"]), "B": num(result["b_tokens"])},
        {"metric": "model calls", "A": result["a_model_calls"], "B": result["b_model_calls"]},
        {"metric": "cost (est.)", "A": usd(result["a_cost"], est=True), "B": usd(result["b_cost"], est=True)},
        {
            "metric": "cost per turn",
            "A": usd(result["a_cost_per_turn"], est=True),
            "B": usd(result["b_cost_per_turn"], est=True),
        },
    ]
    table = table_html(rows, [("metric", "", None), ("A", "A", lambda v: str(v)), ("B", "B", lambda v: str(v))])
    saving = result.get("pct_saving")
    big = kpi_card(
        "% saving (cost)",
        "—" if saving is None else f"{saving:.1f}%",
        "B vs A, estimated",
        "good" if (saving or 0) > 0 else "warn",
    )
    return wrap(
        f'{kpi_grid([big])}{table}<div class="desc">{esc(result["verdict"])}</div><div class="desc">{esc(result["honesty_note"])}</div>'
    )
