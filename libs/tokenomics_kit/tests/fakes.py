"""Scripted fake Strands model: canned steps, deterministic usage, optional cache behaviour."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from strands.models import Model

CACHE_SEEN: set[str] = set()


class FakeModel(Model):
    """Plays ``plan`` steps: ``("tool", name, args)`` or ``("text", str)``; then answers ``done``.

    ``usage`` (list or dict) overrides computed usage per call so tests can use hand-computed numbers.
    """

    supports_cache_config = True

    def __init__(
        self,
        model_id: str = "fake-strong",
        plan: list[tuple] | None = None,
        usage: Any = None,
        max_tokens: int = 1000,
        stop_reason: str | None = None,
    ) -> None:
        self.config: dict[str, Any] = {"model_id": model_id, "max_tokens": max_tokens}
        self.plan, self.fixed_usage, self.n, self.forced_stop = list(plan or []), usage, 0, stop_reason
        self.emitted: list[dict[str, Any]] = []

    def update_config(self, **kw: Any) -> None:
        self.config.update(kw)

    def get_config(self) -> dict[str, Any]:
        return self.config

    def _usage(self, system_prompt: str | None, messages: list[Any], out_chars: int) -> dict[str, int]:
        if isinstance(self.fixed_usage, list):
            return dict(self.fixed_usage[min(self.n - 1, len(self.fixed_usage) - 1)])
        if isinstance(self.fixed_usage, dict):
            return dict(self.fixed_usage)
        sys_tokens = len(system_prompt or "") // 4
        total_in = sys_tokens + len(json.dumps(messages, default=str)) // 4
        out = max(out_chars // 4, 1)
        if self.config.get("cache_config") is not None and sys_tokens:
            key = system_prompt or ""
            if key in CACHE_SEEN:
                return {
                    "inputTokens": total_in - sys_tokens,
                    "outputTokens": out,
                    "cacheReadInputTokens": sys_tokens,
                    "totalTokens": total_in + out,
                }
            CACHE_SEEN.add(key)
            return {
                "inputTokens": total_in - sys_tokens,
                "outputTokens": out,
                "cacheWriteInputTokens": sys_tokens,
                "totalTokens": total_in + out,
            }
        return {"inputTokens": total_in, "outputTokens": out, "totalTokens": total_in + out}

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kw) -> AsyncIterator[dict[str, Any]]:
        self.n += 1
        step = self.plan.pop(0) if self.plan else ("text", "done")
        yield {"messageStart": {"role": "assistant"}}
        if step[0] == "tool":
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"t{self.n}", "name": step[1]}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(step[2] if len(step) > 2 else {})}}}}
            yield {"contentBlockStop": {}}
            stop, out_chars = "tool_use", 8
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": step[1]}}}
            yield {"contentBlockStop": {}}
            stop, out_chars = "end_turn", len(step[1])
        yield {"messageStop": {"stopReason": self.forced_stop or stop}}
        usage = self._usage(system_prompt, messages, out_chars)
        self.emitted.append(usage)
        yield {"metadata": {"usage": usage, "metrics": {"latencyMs": 1}}}

    async def structured_output(self, *a, **k):
        if False:
            yield
