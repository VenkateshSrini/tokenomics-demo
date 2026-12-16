"""Optimization patterns, each one small and guarded by its flag, read at call time."""

from __future__ import annotations

import functools
import importlib
from typing import Any

from strands.agent.conversation_manager import SlidingWindowConversationManager
from strands.hooks import AfterToolCallEvent, BeforeInvocationEvent, BeforeModelCallEvent, HookRegistry
from strands.models import CacheConfig

from . import context, pricing
from .meter import estimate_composition, model_ident
from .runtime import Tokenomics

# Minimum cacheable prefix (tokens) per Anthropic prompt-caching docs, retrieved 2026-12-16.
MIN_PREFIX = {"claude-opus-5-5": 512, "claude-sonnet-5-5": 512, "claude-haiku-5-5": 512}
_UNSET = object()


def originals(agent: Any) -> dict[str, Any]:
    """The one extra attribute we put on host agents: first-seen settings, for honest A/B restores."""
    if not hasattr(agent, "_tk_originals"):
        agent._tk_originals = {}
    return agent._tk_originals


def _cache_capable(model: Any) -> bool:
    """True for Strands Bedrock/Anthropic models, or any model that sets ``supports_cache_config = True``."""
    if getattr(model, "supports_cache_config", False):
        return True
    for module, name in (("strands.models.bedrock", "BedrockModel"), ("strands.models.anthropic", "AnthropicModel")):
        try:
            if isinstance(model, getattr(importlib.import_module(module), name)):
                return True
        except Exception:
            continue
    return False


def _min_prefix(model: Any, model_id: str | None) -> int | None:
    """Minimum cacheable prefix: the model's own ``min_cache_prefix_tokens`` attribute, else the table above."""
    declared = getattr(model, "min_cache_prefix_tokens", None)
    if declared:
        return int(declared)
    for key, value in MIN_PREFIX.items():
        if model_id and key in model_id:
            return value
    return None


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


class PatternHook:
    """Per-agent HookProvider applying caching, routing, caps, windowing and tool-result truncation."""

    def __init__(self, tk: Tokenomics) -> None:
        """Keep the shared handle."""
        self.tk = tk

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        """Subscribe to invocation, model-call and tool-result events."""
        registry.add_callback(BeforeInvocationEvent, self.before_invocation)
        registry.add_callback(BeforeModelCallEvent, self.before_model)
        registry.add_callback(AfterToolCallEvent, self.after_tool)

    @_safe("patterns.before_invocation")
    def before_invocation(self, event: BeforeInvocationEvent) -> None:
        """Install the window wrapper (per invocation, cheap and idempotent)."""
        self._window(event.agent)

    @_safe("patterns.before_model")
    def before_model(self, event: BeforeModelCallEvent) -> None:
        """Apply model-level settings on every call so a shared model object never leaks another agent's."""
        agent = event.agent
        self._routing(agent)
        self._output_cap(agent)
        self._caching(agent)

    # -- model routing ---------------------------------------------------------------------------
    def _routing(self, agent: Any) -> None:
        orig = originals(agent)
        current = agent.model.get_config().get("model_id")
        orig.setdefault("model_id", current)
        cfg = self.tk.config
        if self.tk.flags.get("model_routing"):
            tier = cfg.routing.get(agent.name, "strong")
            target, reason = cfg.tiers.get(tier), "flag_on"
        else:
            tier, target, reason = "strong", orig["model_id"], "flag_off_restore"
        if not target or target == current:
            return
        agent.model.update_config(model_id=target)
        self.tk.control(
            "routing_override",
            {"agent": agent.name, "tier": tier, "from_model": current, "to_model": target, "reason": reason},
            context.current_session(agent),
            agent.name,
        )

    # -- output caps -----------------------------------------------------------------------------
    def _output_cap(self, agent: Any) -> None:
        orig = originals(agent)
        current = agent.model.get_config().get("max_tokens")
        orig.setdefault("max_tokens", current)
        cap = self.tk.config.output_caps.get(agent.name) if self.tk.flags.get("output_caps") else None
        if cap:
            if current == cap:
                return
            agent.model.update_config(max_tokens=cap)
            self.tk.control(
                "output_cap_applied",
                {"agent": agent.name, "cap": cap, "original_max_tokens": orig["max_tokens"], "reason": "flag_on"},
                context.current_session(agent),
                agent.name,
            )
        elif orig["max_tokens"] is not None and current != orig["max_tokens"]:
            agent.model.update_config(max_tokens=orig["max_tokens"])

    # -- prompt caching --------------------------------------------------------------------------
    def _caching(self, agent: Any) -> None:
        orig = originals(agent)
        model = agent.model
        provider, model_id = model_ident(agent)
        capable = _cache_capable(model)
        orig.setdefault("cache_config", model.get_config().get("cache_config", _UNSET))
        if self.tk.flags.get("prompt_caching"):
            if orig.get("cache_state") == "on":
                return
            orig["cache_state"] = "on"
            session = context.current_session(agent)
            if not capable:
                self.tk.control(
                    "cache_unsupported",
                    {
                        "agent": agent.name,
                        "model_id": model_id,
                        "mechanism": "none",
                        "reason": "model has no cache_config",
                    },
                    session,
                    agent.name,
                )
                return
            model.update_config(cache_config=CacheConfig(strategy="auto"))
            if agent.name in self.tk.cache_announced:  # stateless workers are rebuilt per call: announce once
                return
            self.tk.cache_announced.add(agent.name)
            comp = estimate_composition(agent)
            prefix = comp["system_tokens_est"] + comp["tools_tokens_est"]
            min_prefix = _min_prefix(model, model_id)
            self.tk.control(
                "cache_enabled",
                {
                    "agent": agent.name,
                    "model_id": model_id,
                    "mechanism": f"{provider}.cache_config",
                    "system_prompt_tokens_est": comp["system_tokens_est"],
                    "tools_tokens_est": comp["tools_tokens_est"],
                    "min_prefix_tokens": min_prefix,
                    "below_min": bool(min_prefix and prefix < min_prefix),
                },
                session,
                agent.name,
            )
        else:
            self.tk.cache_announced.clear()
            if orig.get("cache_state") != "on":
                return
            orig["cache_state"] = "off"
            if capable:
                model.update_config(cache_config=None if orig["cache_config"] is _UNSET else orig["cache_config"])

    # -- tool result cap -------------------------------------------------------------------------
    @_safe("patterns.after_tool")
    def after_tool(self, event: AfterToolCallEvent) -> None:
        """Truncate an oversized text tool result to head + tail with a marker."""
        flags = self.tk.flags
        if not flags.get("tool_result_cap"):
            return
        cap = int(flags.get("tool_result_chars"))
        content = event.result.get("content", [])
        texts = [b["text"] for b in content if "text" in b]
        original = sum(len(t) for t in texts)
        if original <= cap:
            return
        joined = "\n".join(texts)
        head_n = int(cap * 0.7)
        tail_n = cap - head_n
        removed = len(joined) - head_n - tail_n
        marker = f"\n…[truncated {removed} chars by tokenomics]…\n"
        new = joined[:head_n] + marker + joined[len(joined) - tail_n :]
        event.result["content"] = [{"text": new}, *[b for b in content if "text" not in b]]
        agent = event.agent
        provider, model_id = model_ident(agent)
        est_tokens = removed // 4
        est_usd = pricing.cost(pricing.resolve(model_id, provider), est_tokens, 0, None, None, provider=provider)[0]
        self.tk.control(
            "tool_truncate",
            {
                "agent": agent.name,
                "tool": event.tool_use.get("name"),
                "original_chars": len(joined),
                "kept_chars": head_n + tail_n,
                "removed_chars": removed,
                "est_tokens_removed": est_tokens,
                "cap_chars": cap,
                "est_usd_saved": est_usd,
            },
            context.current_session(agent),
            agent.name,
        )

    # -- context window --------------------------------------------------------------------------
    def _window(self, agent: Any) -> None:
        orig = originals(agent)
        mgr = agent.conversation_manager
        if "conversation_manager" not in orig:
            orig["conversation_manager"] = mgr
        on = self.tk.flags.get("context_window") and agent.name in self.tk.config.window_agents
        if on and not hasattr(mgr, "window_size"):  # host manager cannot window: swap in a sliding one
            mgr = SlidingWindowConversationManager(window_size=int(self.tk.flags.get("window_messages")))
            agent.conversation_manager = mgr
        elif not on and agent.conversation_manager is not orig["conversation_manager"]:
            agent.conversation_manager = mgr = orig["conversation_manager"]
        if hasattr(mgr, "window_size") and not getattr(mgr, "_tk_wrapped", False):
            self._wrap(mgr, agent.name)

    def _wrap(self, mgr: Any, agent_name: str) -> None:
        """Wrap ``apply_management`` once; the wrapper reads the flag at call time."""
        original, tk = mgr.apply_management, self.tk

        def apply_management(agent: Any, **kwargs: Any) -> None:
            if not (tk.flags.get("context_window") and agent.name in tk.config.window_agents):
                return original(agent, **kwargs)
            before, size = len(agent.messages), mgr.window_size
            mgr.window_size = int(tk.flags.get("window_messages"))
            try:
                original(agent, **kwargs)
            finally:
                mgr.window_size = size
            after = len(agent.messages)
            if after < before:
                tk.control(
                    "window_applied",
                    {
                        "agent": agent.name,
                        "window_size": int(tk.flags.get("window_messages")),
                        "messages_before": before,
                        "messages_after": after,
                        "dropped": before - after,
                    },
                    context.current_session(agent),
                    agent.name,
                )

        mgr.apply_management = apply_management
        mgr._tk_wrapped = True
