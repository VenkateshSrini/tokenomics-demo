"""Deterministic scripted Strands model for FAKE_LLM=true (tests and keyless demos). Synthetic usage only."""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from typing import Any

from strands.models import Model

_CACHE: set[str] = set()  # prompt prefixes this "provider" has already cached (TTL not modelled)
MIN_PREFIX = 512
SAVE_WORDS = ("save", "export", "write to", "markdown file", ".md")
FAKE_NOTE = "(FAKE_LLM: synthetic content, not real research)"


def _text_of(message: dict[str, Any]) -> str:
    return " ".join(b["text"] for b in message.get("content", []) if "text" in b)


def _current_turn(messages: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """User text of the latest real user message, and the tool names already used since then."""
    start = max((i for i, m in enumerate(messages) if m["role"] == "user" and _text_of(m)), default=0)
    used = [b["toolUse"]["name"] for m in messages[start:] for b in m.get("content", []) if "toolUse" in b]
    return _text_of(messages[start]) if messages else "", used


def _brief(text: str, long: bool) -> str:
    body = (
        f"## Product brief {FAKE_NOTE}\n\n**Good features**\n- Strong core performance\n- Solid build quality\n\n"
        "**Manufacturers**\n- not found\n\n**Price range**\n- starting: not found\n- ending: not found\n\n"
        "**Vendors**\n| vendor | price quote | notes | source |\n|---|---|---|---|\n| not found | not found | | |\n"
    )
    return body * (24 if long else 1)  # ~1,950 tokens: above the 1,500 output cap, below the 4,096 baseline


def plan(tool_names: set[str], messages: list[dict[str, Any]]) -> tuple[str, str, dict[str, Any] | str]:
    """Return ``("tool", name, input)`` or ``("text", "", text)`` for this role, given the turn so far."""
    user, used = _current_turn(messages)
    low = user.lower()
    if "research_product" in tool_names:  # orchestrator
        if "[loop]" in low and len(used) < 40:
            return "tool", "research_product", {"task": f"loop query {len(used)}"}
        if "research_product" not in used:
            return "tool", "research_product", {"task": user}
        if "analyze_findings" not in used:
            return "tool", "analyze_findings", {"task": "Analyse the research notes. " + user}
        if (
            "write_markdown_report" in tool_names
            and any(w in low for w in SAVE_WORDS)
            and "write_markdown_report" not in used
        ):
            return "tool", "write_markdown_report", {"task": "Save the brief as brief.md"}
        return "text", "", _brief(user, "[long]" in low)
    if "ddg_search" in tool_names:  # research worker
        if used.count("ddg_search") < 2:
            return (
                "tool",
                "ddg_search",
                {"query": f"{user[:60]} {['overview and features', 'price vendors'][len(used) % 2]}"},
            )
        return "text", "", f"Raw notes {FAKE_NOTE}: sources https://example.com/a https://example.com/b"
    if "write_md_file" in tool_names:  # writer
        if "write_md_file" not in used:
            return "tool", "write_md_file", {"filename": "brief.md", "content": _brief(user, False)}
        return "text", "", "Saved the brief."
    return "text", "", _brief(user, False)  # analyst


class FakeLLM(Model):
    """Plays a role-specific script and reports synthetic usage, including cache tokens when caching is on."""

    supports_cache_config = True
    min_cache_prefix_tokens = MIN_PREFIX

    def __init__(self, model_id: str, max_tokens: int) -> None:
        """Model id is fake-strong / fake-fast; priced by the synthetic entries of the price table."""
        self.config: dict[str, Any] = {"model_id": model_id, "max_tokens": max_tokens}

    def update_config(self, **kwargs: Any) -> None:
        """Apply config overrides (model_id, max_tokens, cache_config)."""
        self.config.update(kwargs)

    def get_config(self) -> dict[str, Any]:
        """Current config."""
        return self.config

    def _usage(
        self, system_prompt: str | None, tool_specs: Any, messages: list[Any], out_tokens: int
    ) -> dict[str, int]:
        prefix = len(system_prompt or "") // 4 + len(json.dumps(tool_specs or [], default=str)) // 4
        total_in = prefix + len(json.dumps(messages, default=str)) // 4
        usage = {"outputTokens": out_tokens}
        if self.config.get("cache_config") is not None and prefix >= MIN_PREFIX:
            key = hashlib.sha1(f"{self.config['model_id']}|{system_prompt}|{tool_specs}".encode()).hexdigest()
            field = "cacheReadInputTokens" if key in _CACHE else "cacheWriteInputTokens"
            _CACHE.add(key)
            usage[field], usage["inputTokens"] = prefix, total_in - prefix
        else:
            usage["inputTokens"] = total_in
        usage["totalTokens"] = sum(usage.values())
        return usage

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs) -> AsyncIterator[dict[str, Any]]:
        """Emit the scripted next step in Strands stream-event format."""
        names = {s["name"] for s in tool_specs or []}
        kind, name, payload = plan(names, messages)
        yield {"messageStart": {"role": "assistant"}}
        if kind == "tool":
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"t{len(messages)}", "name": name}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(payload)}}}}
            yield {"contentBlockStop": {}}
            stop, out_tokens = "tool_use", 20
        else:
            text, cap = str(payload), int(self.config.get("max_tokens") or 4096)
            stop, out_tokens = "end_turn", len(text) // 4
            if out_tokens > cap:
                text, out_tokens, stop = text[: cap * 4], cap, "max_tokens"
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": text}}}
            yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": stop}}
        yield {
            "metadata": {
                "usage": self._usage(system_prompt, tool_specs, messages, out_tokens),
                "metrics": {"latencyMs": 1},
            }
        }

    async def structured_output(self, *args: Any, **kwargs: Any):
        """Not used by the demo."""
        if False:
            yield
