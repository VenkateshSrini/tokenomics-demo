"""Governance: session budget and loop breaker, enforced before each model call."""

from __future__ import annotations

import json
from typing import Any

from strands.hooks import BeforeModelCallEvent, HookRegistry

from . import context
from .meter import Rec, measure, price_measure
from .runtime import Tokenomics


class BudgetExceeded(Exception):
    """Raised before a model call when a budget or turn cap is reached."""

    def __init__(
        self, message: str, *, kind: str, limit: float, observed: float, session_id: str, agent_name: str
    ) -> None:
        """Keep the structured fields the UI uses to name the limit that tripped."""
        super().__init__(message)
        self.kind, self.limit, self.observed = kind, limit, observed
        self.session_id, self.agent_name = session_id, agent_name


class LoopBreak(BudgetExceeded):
    """Raised when one top-level turn makes more model calls than ``turn_model_call_cap``."""


def _inflight(tk: Tokenomics) -> tuple[int, float | None]:
    """Tokens and cost of invocations currently running on this call stack (not yet stored)."""
    tokens, cost, known = 0, 0.0, True
    for inv_id, _ in context._stack.get():
        rec: Rec | None = tk.active.get(inv_id)
        if rec is None:
            continue
        m = measure(rec.agent, rec)
        tokens += m.total
        c = price_measure(rec.agent, m, len(m.calls), tk.config.tiers)["cost_usd"]
        if c is None:
            known = False
        else:
            cost += c
    return tokens, (cost if known else None)


class GovernanceHook:
    """Per-agent HookProvider that blocks model calls. Only BudgetExceeded / LoopBreak escape it."""

    def __init__(self, tk: Tokenomics) -> None:
        """Keep the shared handle."""
        self.tk = tk

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Subscribe to BeforeModelCall."""
        registry.add_callback(BeforeModelCallEvent, self.before_model)

    def before_model(self, event: BeforeModelCallEvent) -> None:
        """Check the loop breaker and the budget; raise before the model is called."""
        try:
            self._check(event)
        except BudgetExceeded:
            raise
        except Exception as exc:
            self.tk.meter_error("governance.before_model", exc)

    def _check(self, event: BeforeModelCallEvent) -> None:
        tk, agent = self.tk, event.agent
        session = context.current_session(agent)
        turn, n_calls = context.count_model_call()
        if tk.flags.get("loop_breaker") and n_calls > tk.flags.get("turn_model_call_cap"):
            cap = tk.flags.get("turn_model_call_cap")
            tk.control(
                "loop_break",
                {"turn_id": turn, "model_calls": n_calls, "cap": cap, "agents_involved": context.stack_names()},
                session,
                agent.name,
            )
            raise LoopBreak(
                f"loop breaker: {n_calls} model calls in one turn (cap {cap})",
                kind="turn_model_calls",
                limit=cap,
                observed=n_calls,
                session_id=session,
                agent_name=agent.name,
            )
        if tk.flags.get("budget_enforcement"):
            self._budget(session, agent.name)

    def _budget(self, session: str, agent_name: str) -> None:
        tk = self.tk
        totals = tk.store.session_totals(session)
        pend_tokens, pend_cost = _inflight(tk)
        tokens = totals["tokens"] + pend_tokens
        usd_cap, tok_cap = tk.flags.get("session_usd_cap"), tk.flags.get("session_token_cap")
        cost = None if totals["cost_usd"] is None or pend_cost is None else totals["cost_usd"] + pend_cost
        hit: tuple[str, str, float, float] | None = None
        if cost is not None and cost >= usd_cap:
            hit = ("session_usd", "usd", usd_cap, cost)
        elif tokens >= tok_cap:
            hit = ("session_tokens", "tokens", tok_cap, tokens)
        if hit is None:
            return
        kind, mode, limit, observed = hit
        note = "soft cap: overshoot is at most the spend of the model call already in flight"
        if cost is None:
            note += "; a model is unpriced, so only the token cap is enforced"
        tk.control(
            "budget_block",
            {
                "kind": kind,
                "limit": limit,
                "observed": observed,
                "session_id": session,
                "agent": agent_name,
                "mode": mode,
                "soft_overshoot_note": note,
            },
            session,
            agent_name,
        )
        self._blocked_row(session, agent_name)
        shown = f"${observed:.4f} of ${limit:.2f}" if mode == "usd" else f"{int(observed)} of {int(limit)} tokens"
        raise BudgetExceeded(
            f"session budget reached ({shown})",
            kind=kind,
            limit=limit,
            observed=observed,
            session_id=session,
            agent_name=agent_name,
        )

    def _blocked_row(self, session: str, agent_name: str) -> None:
        stack = context._stack.get()
        self.tk.store.insert_usage(
            {
                "session_id": session,
                "turn_id": context.current_turn(),
                "invocation_id": stack[-1][0] if stack else None,
                "parent_invocation_id": stack[-2][0] if len(stack) > 1 else None,
                "depth": max(len(stack) - 1, 0),
                "agent_name": agent_name,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "model_calls": 0,
                "tool_calls": 0,
                "latency_ms": 0,
                "cost_usd": 0.0,
                "cost_no_cache_usd": 0.0,
                "priced": True,
                "cost_approx": False,
                "status": "blocked",
                "flags_json": json.dumps(self.tk.flags.as_dict()),
            }
        )
