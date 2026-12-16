"""Metering hook: one ``usage_events`` row per agent invocation, plus per-model-call rows."""

from __future__ import annotations

import functools
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from strands.hooks import (
    AfterInvocationEvent,
    AfterModelCallEvent,
    BeforeInvocationEvent,
    BeforeModelCallEvent,
    BeforeToolCallEvent,
    HookRegistry,
)

from . import context, pricing
from .runtime import Tokenomics


@dataclass
class Rec:
    """State of one in-flight invocation."""

    invocation_id: str
    parent_id: str | None
    depth: int
    turn_id: str | None
    session_id: str
    agent: Any
    t0: float
    usage0: dict[str, int]
    inv0: Any  # last AgentInvocation object seen at start (identity), or None
    cycles0: int  # its cycle count at start
    flags_json: str
    ctx_start: int
    record: bool = True
    tools: int = 0
    calls: list[dict[str, Any]] = field(default_factory=list)
    call_t0: float | None = None
    breakdown: str | None = None


@dataclass
class Measure:
    """Normalised token totals (input excludes cache tokens) and priced cost of one invocation."""

    input: int = 0
    output: int = 0
    cache_read: int | None = None
    cache_write: int | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total(self) -> int:
        """Input side plus output tokens."""
        return self.input + self.output + (self.cache_read or 0) + (self.cache_write or 0)


def model_ident(agent: Any) -> tuple[str, str | None]:
    """Return ``(provider, model_id)`` for the agent's model."""
    name = type(agent.model).__name__.lower()
    provider = "bedrock" if "bedrock" in name else "anthropic" if "anthropic" in name else "other"
    try:
        return provider, agent.model.get_config().get("model_id")
    except Exception:
        return provider, None


def normalise(usage: dict[str, Any]) -> tuple[int, int, int | None, int | None]:
    """Strands Usage -> ``(input_excl_cache, output, cache_read|None, cache_write|None)``.

    If ``inputTokens + outputTokens == totalTokens`` and cache fields exist, the provider already folded
    cache tokens into ``inputTokens`` (see docs/API_VERIFICATION.md row 2c); subtract them.
    """
    inp, out = int(usage.get("inputTokens", 0)), int(usage.get("outputTokens", 0))
    cr, cw = usage.get("cacheReadInputTokens"), usage.get("cacheWriteInputTokens")
    if (cr is not None or cw is not None) and usage.get("totalTokens") == inp + out:
        inp = max(inp - (cr or 0) - (cw or 0), 0)
    return inp, out, cr, cw


def _sum_opt(values: list[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _last_invocation(agent: Any) -> tuple[Any, int]:
    """(last AgentInvocation object, its cycle count) - Strands may append the new one before or after our hook."""
    invs = agent.event_loop_metrics.agent_invocations
    return (invs[-1], len(invs[-1].cycles)) if invs else (None, 0)


def measure(agent: Any, rec: Rec) -> Measure:
    """Usage of the invocation so far, from per-cycle usage (fallback: accumulated delta)."""
    metrics = agent.event_loop_metrics
    parts: list[tuple[int, int, int | None, int | None]] = []
    if metrics.agent_invocations:
        current = metrics.agent_invocations[-1]
        start = rec.cycles0 if current is rec.inv0 else 0
        parts = [normalise(dict(c.usage)) for c in current.cycles[start:]]
    if not parts:
        now = dict(metrics.accumulated_usage)
        delta = {k: v - rec.usage0.get(k, 0) for k, v in now.items() if isinstance(v, int)}
        if any(delta.values()):
            parts = [normalise(delta)]
    calls = [{"input": p[0], "output": p[1], "cache_read": p[2], "cache_write": p[3]} for p in parts]
    return Measure(
        input=sum(p[0] for p in parts),
        output=sum(p[1] for p in parts),
        cache_read=_sum_opt([p[2] for p in parts]),
        cache_write=_sum_opt([p[3] for p in parts]),
        calls=calls,
    )


def price_measure(agent: Any, m: Measure, n_calls: int, tiers: dict[str, str]) -> dict[str, Any]:
    """Price a Measure at the agent's model and at the strong tier (counterfactual)."""
    provider, model_id = model_ident(agent)
    price = pricing.resolve(model_id, provider)
    args = (m.input, m.output, m.cache_read, m.cache_write, n_calls)
    cost, no_cache, approx = pricing.cost(price, *args, provider=provider)
    gross, prem = pricing.cache_breakdown(price, m.input, m.cache_read, m.cache_write, n_calls, provider=provider)
    strong_id = tiers.get("strong")
    strong_cost = pricing.cost(pricing.resolve(strong_id, provider), *args, provider=provider)[0] if strong_id else None
    return {
        "provider": provider,
        "model_id": model_id,
        "priced": price is not None,
        "cost_usd": cost,
        "cost_no_cache_usd": no_cache,
        "cost_approx": approx,
        "cost_if_strong_usd": strong_cost if cost is not None else None,
        "cache_read_saving_usd": gross,
        "cache_write_premium_usd": prem,
        "tier": {v: k for k, v in tiers.items()}.get(model_id),
    }


def estimate_composition(agent: Any) -> dict[str, Any]:
    """Estimated prompt composition (chars/4): system, tools, history, tool results, user."""
    try:
        tools_chars = len(json.dumps(agent.tool_registry.get_all_tool_specs(), default=str))
    except Exception:
        tools_chars = 0
    chars = {
        "system": len(getattr(agent, "system_prompt", None) or ""),
        "tools": tools_chars,
        "history": 0,
        "tool_results": 0,
        "user": 0,
    }
    messages = agent.messages
    for i, msg in enumerate(messages):
        for block in msg.get("content", []):
            if "text" in block:
                chars["user" if (i == len(messages) - 1 and msg.get("role") == "user") else "history"] += len(
                    block["text"]
                )
            elif "toolResult" in block:
                chars["tool_results"] += len(json.dumps(block["toolResult"], default=str))
            else:
                chars["history"] += len(json.dumps(block, default=str))
    out: dict[str, Any] = {f"{k}_tokens_est": v // 4 for k, v in chars.items()}
    out["estimator"] = "chars/4"
    return out


def _safe(name: str):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, event):
            try:
                return fn(self, event)
            except Exception as exc:
                self.tk.meter_error(name, exc)

        return wrapper

    return deco


class MeterHook:
    """Per-agent HookProvider that records usage; always outermost (registered first)."""

    def __init__(self, tk: Tokenomics) -> None:
        """Keep the shared handle; ``_stack`` holds this agent's in-flight invocations."""
        self.tk = tk
        self._stack: list[Rec] = []

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Subscribe to invocation, model-call and tool-call events."""
        registry.add_callback(BeforeInvocationEvent, self.before_invocation)
        registry.add_callback(AfterInvocationEvent, self.after_invocation)
        registry.add_callback(BeforeModelCallEvent, self.before_model)
        registry.add_callback(AfterModelCallEvent, self.after_model)
        registry.add_callback(BeforeToolCallEvent, self.before_tool)

    @_safe("meter.before_invocation")
    def before_invocation(self, event: BeforeInvocationEvent) -> None:
        """Push the invocation, snapshot usage, flags and time."""
        agent, tk = event.agent, self.tk
        inv_id, parent, depth = context.push_invocation(agent.name)
        session = context.current_session(agent)
        record = tk.flags.get("metering")
        rec = Rec(
            inv_id,
            parent,
            depth,
            context.current_turn(),
            session,
            agent,
            time.perf_counter(),
            {k: v for k, v in dict(agent.event_loop_metrics.accumulated_usage).items() if isinstance(v, int)},
            *_last_invocation(agent),
            json.dumps(tk.flags.as_dict()),
            len(agent.messages),
            record=record,
        )
        self._stack.append(rec)
        tk.active[inv_id] = rec
        if record:
            bound = context.bound_session() or {}
            tk.store.upsert_session(
                session, user_id=bound.get("user_id"), label=bound.get("label"), app_name=tk.app_name
            )

    def _top(self) -> Rec | None:
        return self._stack[-1] if self._stack else None

    @_safe("meter.before_model")
    def before_model(self, event: BeforeModelCallEvent) -> None:
        """Start the per-call timer; estimate prompt composition at the first call."""
        rec = self._top()
        if rec is None:
            return
        rec.call_t0 = time.perf_counter()
        if rec.record and rec.breakdown is None:
            rec.breakdown = json.dumps(estimate_composition(event.agent))

    @_safe("meter.after_model")
    def after_model(self, event: AfterModelCallEvent) -> None:
        """Record latency, stop reason and requested tool names of the call."""
        rec = self._top()
        if rec is None:
            return
        latency = int((time.perf_counter() - rec.call_t0) * 1000) if rec.call_t0 else None
        stop, tools = None, []
        if event.stop_response is not None:
            stop = event.stop_response.stop_reason
            tools = [b["toolUse"]["name"] for b in event.stop_response.message.get("content", []) if "toolUse" in b]
        rec.calls.append({"latency_ms": latency, "stop_reason": stop, "tools": ",".join(tools) or None})

    @_safe("meter.before_tool")
    def before_tool(self, event: BeforeToolCallEvent) -> None:
        """Count tool calls of the running invocation."""
        if self._stack:
            self._stack[-1].tools += 1

    def after_invocation(self, event: AfterInvocationEvent) -> None:
        """Compute deltas, price them and insert the row; always pops the invocation."""
        rec = self._stack.pop() if self._stack else None
        try:
            if rec is not None and rec.record:
                self._write(event, rec)
        except Exception as exc:
            self.tk.meter_error("meter.after_invocation", exc)
        finally:
            if rec is not None:
                self.tk.active.pop(rec.invocation_id, None)
            context.pop_invocation()

    def _write(self, event: AfterInvocationEvent, rec: Rec) -> None:
        tk, agent = self.tk, event.agent
        m = measure(agent, rec)
        n_calls = len(m.calls) or len(rec.calls)
        priced = price_measure(agent, m, n_calls, tk.config.tiers)
        result = event.result
        stop = getattr(result, "stop_reason", None) if result is not None else None
        if stop is None and rec.calls:
            stop = rec.calls[-1]["stop_reason"]
        row = {
            "ts": datetime.now(UTC).replace(tzinfo=None),
            "session_id": rec.session_id,
            "turn_id": rec.turn_id,
            "invocation_id": rec.invocation_id,
            "parent_invocation_id": rec.parent_id,
            "depth": rec.depth,
            "agent_name": agent.name,
            "input_tokens": m.input,
            "output_tokens": m.output,
            "cache_read_tokens": m.cache_read,
            "cache_write_tokens": m.cache_write,
            "total_tokens": m.total,
            "model_calls": n_calls,
            "tool_calls": rec.tools,
            "latency_ms": int((time.perf_counter() - rec.t0) * 1000),
            "ctx_messages_start": rec.ctx_start,
            "ctx_messages_end": len(agent.messages),
            "input_breakdown_json": rec.breakdown,
            "status": "ok" if result is not None else "error",
            "stop_reason": stop,
            "flags_json": rec.flags_json,
            **priced,
        }
        tk.store.insert_usage(row)
        for i, call in enumerate(m.calls):
            extra = rec.calls[i] if i < len(rec.calls) else {}
            tk.store.insert_model_call(
                {
                    "session_id": rec.session_id,
                    "turn_id": rec.turn_id,
                    "invocation_id": rec.invocation_id,
                    "agent_name": agent.name,
                    "model_id": priced["model_id"],
                    "cycle_index": i,
                    "input_tokens": call["input"],
                    "output_tokens": call["output"],
                    "cache_read_tokens": call["cache_read"],
                    "cache_write_tokens": call["cache_write"],
                    "latency_ms": extra.get("latency_ms"),
                    "stop_reason": extra.get("stop_reason"),
                    "tools_requested": extra.get("tools"),
                }
            )
        tk.store.upsert_session(rec.session_id)
        if tk.config.log_events:
            print("TOKENOMICS_EVENT " + json.dumps(row, default=str), flush=True)
