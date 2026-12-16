"""Feature Impact page: one card per B4 flag with counters, tagged effect, risk signals and evidence."""

from __future__ import annotations

import json
from typing import Any

from ..flags import FLAGS
from .components import NA, chip, esc, json_details, kpi_card, kpi_grid, num, pct, pill, table_html, tag, usd, wrap
from .theme import PALETTE

KINDS = {
    "metering": ["meter_error"],
    "prompt_caching": ["cache_enabled", "cache_unsupported"],
    "tool_result_cap": ["tool_truncate"],
    "context_window": ["window_applied"],
    "model_routing": ["routing_override"],
    "output_caps": ["output_cap_applied"],
    "budget_enforcement": ["budget_block"],
    "loop_breaker": ["loop_break"],
}
HOW = {
    "metering": "coverage = usage rows ÷ (usage rows + meter_error events).",
    "prompt_caching": "net saving = cost_no_cache − cost, where cost_no_cache prices every cache token at the base input rate. "
    "gross read saving = cache_read × (input − cache_read rate); write premium = cache_write × (write − input rate).",
    "tool_result_cap": "est. tokens = removed_chars ÷ 4; est. $ = tokens × that agent's input price (single-send lower bound).",
    "context_window": "average input-side tokens per model call, split by whether the flag was on when the invocation started.",
    "model_routing": "counterfactual = Σ(cost_if_strong_usd − cost_usd): the same token counts priced at the strong tier.",
    "output_caps": "utilisation = average output tokens ÷ the cap; cap hit = stop_reason max_tokens / length.",
    "budget_enforcement": "gauge = session spend and tokens (stored rows plus in-flight) vs the caps; soft by about one model call.",
    "loop_breaker": "model calls per turn (all agents in the turn) vs turn_model_call_cap.",
}


def _fmt_since(value: Any) -> str:
    return str(value)[11:19] if value else "—"


def _events(snap: dict[str, Any], feature: str, limit: int = 20) -> list[dict[str, Any]]:
    out = []
    for e in snap["control_events"]:
        if e["kind"] in KINDS[feature]:
            out.append(
                {
                    **json.loads(e["detail_json"] or "{}"),
                    "time": str(e["ts"])[11:19],
                    "agent": e["agent_name"],
                    "kind": e["kind"],
                }
            )
            if len(out) == limit:
                break
    return out


def _evidence(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<div class="na">No evidence recorded.</div>'
    keys = ["time", "kind"]
    for r in rows:
        keys += [k for k in r if k not in keys and k not in ("turn_id", "est_usd_saved")]
    keys = keys[:9]
    return table_html(rows, [(k, k, None) for k in keys])


def _fx(label: str, value: str, basis: str) -> str:
    return f"<div>{esc(label)}: <b>{value}</b>{tag(basis)}</div>"


def _gauge(label: str, used: float | None, cap: float, fmt) -> str:
    frac = 0 if used is None or not cap else min(used / cap, 1)
    colour = PALETTE["red"] if frac >= 1 else PALETTE["amber"] if frac > 0.8 else PALETTE["green"]
    return f'<div>{esc(label)}: {fmt(used)} of {fmt(cap)}</div><div class="bar"><span style="width:{frac * 100:.0f}%;background:{colour}"></span></div>'


def _build(
    feature: str, f: dict[str, Any], snap: dict[str, Any]
) -> tuple[list[str], list[str], list[tuple[str, str]], str]:
    """Return (counters, effects, risks, extra_html) for one feature."""
    c: list[str] = []
    e: list[str] = []
    r: list[tuple[str, str]] = []
    extra = ""
    flags = snap["flags"]
    if feature == "metering":
        c = [f"rows recorded {f['rows_recorded']}", f"hook failures {f['hook_failures']}"]
        e = [_fx("coverage", pct(f["coverage"]), "measured")]
        if f["hook_failures"]:
            r.append((f"{f['hook_failures']} metering hook failure(s)", "bad"))
    elif feature == "prompt_caching":
        c = [
            f"enabled ×{f['events'] or 0}",
            f"cache read {num(f['cache_read_tokens'])}",
            f"cache write {num(f['cache_write_tokens'])}",
        ]
        e = [
            _fx("hit ratio", pct(f["cache_hit_ratio"]), "measured"),
            _fx("gross read saving", usd(f["gross_read_saving_usd"]), "measured"),
            _fx("write premium paid", usd(f["write_premium_usd"]), "measured"),
            _fx("net saving", usd(f["net_saving_usd"]), "measured"),
        ]
        if f["below_min_events"]:
            r.append(
                (
                    f"{f['below_min_events']} agent(s) have a prompt below the provider's minimum cacheable size — caching does nothing for them",
                    "warn",
                )
            )
        if f["wasted_writes"]:
            r.append(("cache writes were never followed by reads (wasted write premium)", "warn"))
        if f["unsupported_events"]:
            r.append((f"{f['unsupported_events']} cache_unsupported event(s)", "warn"))
    elif feature == "tool_result_cap":
        c = [f"truncations {f['truncations']}", f"chars removed {num(f['chars_removed'])}"]
        e = [
            _fx("est. tokens removed", num(f["est_tokens_removed"]), "estimated"),
            _fx("est. saving (lower bound)", usd(f["est_usd_saved"], est=True), "estimated"),
        ]
        if f["heavy_truncations"]:
            r.append(
                (
                    f"tool output cut by more than 50% {f['heavy_truncations']} time(s) — possible information loss",
                    "warn",
                )
            )
        top = sorted(_events(snap, feature, 5000), key=lambda x: -(x.get("original_chars") or 0))[:10]
        extra = '<div class="sec">Largest tool outputs (top 10)</div>' + table_html(
            top,
            [
                ("agent", "agent", None),
                ("tool", "tool", None),
                ("original_chars", "chars", num),
                ("removed_chars", "removed", num),
            ],
        )
    elif feature == "context_window":
        c = [f"trims {f['window_trims']}", f"messages dropped {f['messages_dropped']}"]
        e = [
            _fx("avg input/call with window", num(f["avg_input_per_call_with"]), "measured"),
            _fx("avg input/call without", num(f["avg_input_per_call_without"]), "measured"),
            f"<div>dollar effect{tag('not_quantified')}</div>",
        ]
        if f["messages_dropped"]:
            r.append(
                (
                    f"{f['messages_dropped']} message(s) dropped — early context is no longer visible to the model",
                    "warn",
                )
            )
    elif feature == "model_routing":
        c = [f"overrides {f['routing_overrides']}", f"fast-tier share {pct(f['fast_tier_share'])}"]
        e = [_fx("counterfactual saving", usd(f["counterfactual_saving_usd"], est=True), "estimated")]
        if f["fast_tier_problem_calls"]:
            r.append(
                (f"{f['fast_tier_problem_calls']} fast-tier call(s) ended in max_tokens/length or an error", "warn")
            )
        tiers: dict[str, list[float]] = {}
        for u in snap["usage_events"]:
            if u["tier"] and u["status"] != "blocked":
                t = tiers.setdefault(u["tier"], [0, 0.0])
                t[0] += 1
                t[1] += u["cost_usd"] or 0.0
        rows = [{"tier": k, "invocations": v[0], "cost_usd": v[1]} for k, v in tiers.items()]
        extra = '<div class="sec">Cost per tier</div>' + table_html(
            rows, [("tier", "tier", None), ("invocations", "invocations", None), ("cost_usd", "cost", lambda v: usd(v))]
        )
    elif feature == "output_caps":
        c = [f"applications {f['cap_applications']}", f"cap hits {f['cap_hits']}"]
        e = [
            _fx("avg output tokens (capped runs)", num(f["avg_output_tokens"]), "measured"),
            f"<div>dollar effect{tag('not_quantified')}</div>",
        ]
        if f["cap_hits"]:
            r.append((f"{f['cap_hits']} answer(s) hit the output cap (truncated)", "bad"))
        extra = '<div class="sec">Cap utilisation per agent</div>' + table_html(
            snap["v_output_cap_util"],
            [
                ("agent_name", "agent", None),
                ("cap", "cap", num),
                ("avg_output_tokens", "avg output", num),
                ("utilisation", "utilisation", pct),
                ("cap_hits", "hits", None),
            ],
        )
    elif feature == "budget_enforcement":
        c = [f"blocks {f['blocks']}"]
        e = [_fx("blocks", str(f["blocks"] or 0), "measured")]
        if f["blocks"]:
            r.append((f"{f['blocks']} model call(s) blocked by the budget", "bad"))
        if snap["price_status"]["unpriced_models"]:
            r.append(("a model is unpriced: the USD cap cannot be enforced for it, tokens are used instead", "warn"))
        gauges = "".join(
            f"<div class='sec'>{esc(s['session_id'])}</div>"
            + _gauge("spend", s["cost_usd"], flags["session_usd_cap"], lambda v: usd(v))
            + _gauge("tokens", s["total_tokens"], flags["session_token_cap"], num)
            for s in snap["v_session_summary"]
            if s["session_id"] != "*"
        )
        last = (
            f"<div class='sec'>Last block</div><pre>{esc(f['last_block_detail'])}</pre>"
            if f["last_block_detail"]
            else ""
        )
        extra = (gauges or '<div class="na">No sessions yet.</div>') + last
    elif feature == "loop_breaker":
        c = [f"breaks {f['loop_breaks']}"]
        e = [
            _fx("avg model calls per turn", num(f["avg_calls_per_turn"], 1), "measured"),
            _fx("max model calls in a turn", num(f["max_calls_per_turn"]), "measured"),
            f"<div>cap: {flags['turn_model_call_cap']}</div>",
        ]
        if f["loop_breaks"]:
            r.append((f"{f['loop_breaks']} turn(s) stopped by the loop breaker", "bad"))
    return c, e, r, extra


def card_html(f: dict[str, Any], snap: dict[str, Any]) -> str:
    """One feature card. Always rendered, also when the flag is OFF."""
    d = next(x for x in FLAGS if x.name == f["feature"])
    counters, effects, risks, extra = _build(f["feature"], f, snap)
    on = f["status"] == "on"
    evidence = _events(snap, f["feature"])
    nothing = not evidence and not (f["events"] or 0)
    note = '<div class="na">OFF — no evidence recorded</div>' if (not on and nothing) else ""
    if on and nothing and f["feature"] != "metering":
        note = '<div class="na">ON — waiting for the first event</div>'
    head = f'<div class="head"><h4>{esc(d.name)}</h4>{pill("ON" if on else "OFF", "on" if on else "off")}<span class="na">since {_fmt_since(f["since"])}</span></div>'
    return wrap(
        f'<div class="card">{head}<div class="desc">{esc(d.description)}</div>{note}'
        f'<div class="sec">What it did</div>{"".join(chip(x) for x in counters)}'
        f'<div class="sec">Effect</div>{"".join(effects) or NA}{extra}'
        f'<div class="sec">Risk signals</div>{"".join(chip(t, tone) for t, tone in risks) or chip("none raised", "good")}'
        f'<div class="sec">Evidence (latest 20)</div>{_evidence(evidence)}'
        f'<details><summary>How this is computed</summary><div class="desc">{esc(HOW[f["feature"]])}</div></details></div>'
    )


def scorecard_html(snap: dict[str, Any]) -> str:
    """Pillar strip: features ON per pillar, plus the two separate savings totals."""
    rows = snap["v_feature_impact"]
    cards = []
    for pillar in ("Observe", "Optimize", "Govern"):
        group = [r for r in rows if r["pillar"] == pillar]
        on = sum(1 for r in group if r["status"] == "on")
        cards.append(kpi_card(pillar, f"{on}/{len(group)}", "features on", "good" if on else "neutral"))
    totals = snap["savings_totals"]
    cards.append(kpi_card("Net measured", usd(totals["measured_usd"]), "caching", "good"))
    cards.append(kpi_card("Net estimated", usd(totals["estimated_usd"], est=True), "routing + tool cap", "warn"))
    return wrap(kpi_grid(cards))


def feature_pages(snap: dict[str, Any]) -> list[str]:
    """Scorecard followed by pillar headers and cards, as a list of HTML chunks (one per Gradio HTML slot)."""
    by_name = {r["feature"]: r for r in snap["v_feature_impact"]}
    out = [scorecard_html(snap)]
    for pillar in ("Observe", "Optimize", "Govern"):
        header = wrap(f'<div class="pillar">{pillar}</div>')
        cards = "".join(card_html(by_name[d.name], snap) for d in FLAGS if d.pillar == pillar and d.name in by_name)
        out.append(header + cards)
    return out


__all__ = ["card_html", "feature_pages", "json_details", "scorecard_html"]
