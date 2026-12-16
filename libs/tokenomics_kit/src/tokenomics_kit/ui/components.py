"""Shared HTML helpers: honest number formatting, KPI cards, pills, tables, turn badge and details."""

from __future__ import annotations

import html
import json
from typing import Any

from .theme import CSS, PALETTE, TONES

NA = '<span class="na" title="not reported / unpriced">—</span>'
TAG_LABEL = {"measured": "Measured", "estimated": "Estimated", "not_quantified": "Not quantified"}


def esc(value: Any) -> str:
    """HTML-escape any value."""
    return html.escape(str(value))


def style_block() -> str:
    """Inline <style> fallback so the tab looks right even when the host did not pass CSS to launch()."""
    return f"<style>{CSS}</style>"


def wrap(inner: str) -> str:
    """Scope content under the .tkx class."""
    return f'<div class="tkx">{inner}</div>'


def usd(value: float | None, *, est: bool = False, approx: bool = False, digits: int = 4) -> str:
    """Dollar amount; unknown shows a dash (never $0.00)."""
    if value is None:
        return NA
    text = f"${value:,.{digits}f}"
    return text + (' <span class="tag estimated">est.</span>' if est else "") + ("~" if approx else "")


def compact(value: float, digits: int = 1) -> str:
    """Plain-text compact count (14.2k, 1.2M)."""
    for limit, suffix in ((1e6, "M"), (1e3, "k")):
        if abs(value) >= limit:
            return f"{value / limit:.{digits}f}{suffix}"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"


def num(value: float | None, digits: int = 1) -> str:
    """Compact count (14.2k, 1.2M); unknown shows a dash."""
    return NA if value is None else compact(value, digits)


def pct(value: float | None, digits: int = 0) -> str:
    """Ratio 0..1 as percent; unknown shows n/a."""
    return (
        '<span class="na" title="provider did not report">n/a</span>' if value is None else f"{value * 100:.{digits}f}%"
    )


def tag(basis: str) -> str:
    """Measured / Estimated / Not quantified label."""
    return f'<span class="tag {basis}">{TAG_LABEL[basis]}</span>'


def pill(text: str, tone: str = "neutral") -> str:
    """Rounded status pill (on/off/good/warn/bad/cache/neutral)."""
    return f'<span class="pill {tone}">{esc(text)}</span>'


def chip(text: str, tone: str = "") -> str:
    """Small chip, optionally amber/red/green."""
    return f'<span class="chip {tone}">{esc(text)}</span>'


def banner(text: str, tone: str = "warn") -> str:
    """Full-width notice."""
    return f'<div class="banner {tone}">{esc(text)}</div>'


def kpi_card(label: str, value: str, sub: str | None = None, tone: str = "neutral") -> str:
    """The one KPI-card renderer. ``value`` and ``sub`` are trusted HTML produced by the helpers above."""
    sub_html = f'<div class="s">{sub}</div>' if sub else ""
    assert tone in TONES, tone
    return f'<div class="kpi tone-{tone}"><div class="l">{esc(label)}</div><div class="v">{value}</div>{sub_html}</div>'


def kpi_grid(cards: list[str]) -> str:
    """Grid wrapper for KPI cards."""
    return f'<div class="grid">{"".join(cards)}</div>'


def table_html(rows: list[dict[str, Any]], columns: list[tuple[str, str, Any]], empty: str = "No data yet.") -> str:
    """HTML table; each column is ``(key, header, formatter|None)``; formatter output is trusted HTML."""
    if not rows:
        return f'<div class="na">{esc(empty)}</div>'
    head = "".join(f"<th>{esc(h)}</th>" for _, h, _ in columns)
    body = ""
    for row in rows:
        cells = ""
        for key, _, fmt in columns:
            value = row.get(key)
            cells += f"<td>{fmt(value) if fmt else (NA if value is None else esc(value))}</td>"
        body += f"<tr>{cells}</tr>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def stacked_bar(parts: list[tuple[str, float, str]]) -> str:
    """Horizontal stacked bar with legend; ``parts`` = (label, value, palette colour name)."""
    total = sum(v for _, v, _ in parts) or 1
    spans = "".join(
        f'<span title="{esc(label)}: {num(v)}" style="width:{v / total * 100:.1f}%;background:{PALETTE[c]}"></span>'
        for label, v, c in parts
        if v
    )
    legend = "".join(
        f'<span><i style="background:{PALETTE[c]}"></i>{esc(label)} {num(v)}</span>' for label, v, c in parts
    )
    return f'<div class="bar">{spans}</div><div class="legend">{legend}</div>'


def json_details(summary: str, payload: Any) -> str:
    """Expandable pretty-printed JSON."""
    return f"<details><summary>{esc(summary)}</summary><pre>{esc(json.dumps(payload, indent=2, default=str))}</pre></details>"


def turn_badge(turn: dict[str, Any] | None) -> str:
    """One-line badge under a chat answer: tokens, cache hit, model calls, dollars (honest about unknowns)."""
    if not turn:
        return ""
    cost = (
        usd(turn.get("cost_usd"), est=True, approx=bool(turn.get("cost_approx")))
        if turn.get("cost_usd") is not None
        else "$ —"
    )
    side = turn.get("input_side_tokens") or 0
    return wrap(
        f'<div class="badge">this turn · {num(side + (turn.get("output_tokens") or 0))} tokens '
        f"(in {num(side)} / out {num(turn.get('output_tokens'))}) · cache hit {pct(turn.get('cache_hit_ratio'))} · "
        f"{turn.get('model_calls') or 0} model calls · {cost}</div>"
    )


def turn_badge_text(turn: dict[str, Any] | None) -> str:
    """Plain-text one-line badge for chat messages (no HTML); unknown cost is ``$ —``, unreported cache is n/a."""
    if not turn:
        return ""
    side, out = turn.get("input_side_tokens") or 0, turn.get("output_tokens") or 0
    hit = turn.get("cache_hit_ratio")
    cost = turn.get("cost_usd")
    money = "$ —" if cost is None else f"${cost:.4f} est." + ("~" if turn.get("cost_approx") else "")
    return (
        f"this turn · {compact(side + out)} tokens (in {compact(side)} / out {compact(out)}) · "
        f"cache hit {'n/a' if hit is None else f'{hit * 100:.0f}%'} · {turn.get('model_calls') or 0} model calls · {money}"
    )


def _kind_summary(events: list[dict[str, Any]]) -> list[tuple[str, int, dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        out.setdefault(e["kind"], []).append(e)
    return [(kind, len(items), items[0]) for kind, items in out.items()]


def turn_details_html(detail: dict[str, Any]) -> str:
    """Agent tree, 'where do the tokens go', control-event chips and the flag state of one turn."""
    rows = [{**a, "agent_tree": esc(a["agent_tree"]).replace(" ", "&nbsp;")} for a in detail["agents"]]
    tree = table_html(
        rows,
        [
            ("agent_tree", "agent", lambda v: v),
            ("model_id", "model", None),
            ("tier", "tier", None),
            ("input_tokens", "in", num),
            ("output_tokens", "out", num),
            ("cache_read_tokens", "cache r", num),
            ("cache_write_tokens", "cache w", num),
            ("model_calls", "calls", None),
            ("tool_calls", "tools", None),
            ("latency_ms", "ms", None),
            ("cost_usd", "cost", lambda v: usd(v, est=True)),
        ],
    )
    comp = detail["composition"]
    keys = [
        ("system", "system", "violet"),
        ("tools", "tools", "cyan"),
        ("history", "history", "amber"),
        ("tool_results", "tool results", "red"),
        ("user", "user", "green"),
    ]
    sums = [(label, sum(c.get(f"{k}_tokens_est", 0) for c in comp), colour) for k, label, colour in keys]
    bar = (
        stacked_bar(sums) + '<div class="na">estimated, chars/4, at each agent\'s first model call</div>'
        if comp
        else NA
    )
    chips = ""
    for kind, count, first in _kind_summary(detail["control_events"]):
        d = first["detail"]
        extra = f" · {d.get('removed_chars', 0)} chars removed" if kind == "tool_truncate" else ""
        extra = f" {d.get('agent')}→{d.get('tier')}" if kind == "routing_override" else extra
        chips += chip(f"{kind} ×{count}{extra}")
    flags_on = [k for k, v in detail["flags"].items() if v is True]
    return wrap(
        f'<div class="sec">Agent tree</div>{tree}<div class="sec">Where do the tokens go? (estimated)</div>{bar}'
        f'<div class="sec">Control events in this turn</div>{chips or NA}'
        f"{json_details('event details', detail['control_events'])}"
        f'<div class="sec">Flags used</div>{"".join(chip(f, "good") for f in flags_on) or "baseline (all optimisation off)"}'
    )
