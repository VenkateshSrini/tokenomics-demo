"""Feature-flag registry (single table) and the thread-safe live FlagSet."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .config import Config


@dataclass(frozen=True)
class FlagDef:
    """One registry row: a boolean feature flag or a numeric/str parameter."""

    name: str
    default: Any
    type: type
    pillar: str  # Observe | Optimize | Govern | Param
    description: str


FLAGS: list[FlagDef] = [
    FlagDef("metering", True, bool, "Observe", "Record every agent invocation (tokens, dollars)."),
    FlagDef("prompt_caching", False, bool, "Optimize", "Provider prompt caching for system prompt and tools."),
    FlagDef("tool_result_cap", False, bool, "Optimize", "Truncate each tool result (head + tail)."),
    FlagDef("context_window", False, bool, "Optimize", "Sliding-window conversation manager."),
    FlagDef("model_routing", False, bool, "Optimize", "Route agents to model tiers (strong / fast)."),
    FlagDef("output_caps", False, bool, "Optimize", "Apply a per-agent max_tokens."),
    FlagDef("budget_enforcement", False, bool, "Govern", "Block model calls once the session cap is reached."),
    FlagDef("loop_breaker", False, bool, "Govern", "Stop a turn that makes too many model calls."),
]
PARAMS: list[FlagDef] = [
    FlagDef("session_usd_cap", 0.50, float, "Param", "Per-session dollar budget."),
    FlagDef("session_token_cap", 400000, int, "Param", "Per-session token budget."),
    FlagDef("turn_model_call_cap", 25, int, "Param", "Max model calls in one top-level turn."),
    FlagDef("tool_result_chars", 4000, int, "Param", "Tool output cap (characters)."),
    FlagDef("window_messages", 12, int, "Param", "Sliding window size (messages)."),
]
BY_NAME = {d.name: d for d in FLAGS + PARAMS}
OPTIMIZE_ON = ("prompt_caching", "tool_result_cap", "context_window", "model_routing", "output_caps")
GOVERN_ON = ("budget_enforcement", "loop_breaker")

Recorder = Callable[[str, dict[str, Any]], None]


class FlagSet:
    """Live flags and parameters. Reads are cheap; writes validate and record a control event."""

    def __init__(self, config: Config | None = None, recorder: Recorder | None = None) -> None:
        """Seed values from the registry defaults and the config's numeric parameters."""
        self._lock = threading.RLock()
        self._recorder = recorder
        self._values: dict[str, Any] = {d.name: d.default for d in FLAGS + PARAMS}
        self._since: dict[str, str] = {}
        if config is not None:
            for name in (d.name for d in PARAMS):
                self._values[name] = getattr(config, name)
        now = datetime.now(UTC).isoformat()
        self._since = {d.name: now for d in FLAGS + PARAMS}

    def get(self, name: str) -> Any:
        """Return the current value of a flag or parameter."""
        with self._lock:
            return self._values[name]

    def set(self, name: str, value: Any) -> None:
        """Validate, store and record a ``flag_change`` control event."""
        definition = BY_NAME.get(name)
        if definition is None:
            raise KeyError(f"unknown flag: {name}")
        if definition.type is bool:
            if not isinstance(value, bool):
                raise TypeError(f"{name} expects bool, got {type(value).__name__}")
        else:
            try:
                value = definition.type(value)
            except (TypeError, ValueError) as exc:
                raise TypeError(f"{name} expects {definition.type.__name__}") from exc
        with self._lock:
            old = self._values[name]
            if old == value:
                return
            self._values[name] = value
            self._since[name] = datetime.now(UTC).isoformat()
        if self._recorder is not None:
            self._recorder("flag_change", {"flag": name, "old": old, "new": value})

    def as_dict(self) -> dict[str, Any]:
        """Snapshot of every flag and parameter."""
        with self._lock:
            return dict(self._values)

    def since(self, name: str) -> str:
        """ISO timestamp of the last change of ``name``."""
        with self._lock:
            return self._since[name]

    def apply(self, spec: dict[str, Any]) -> None:
        """Apply ``{"preset": name}`` and/or explicit flag values."""
        for key, value in spec.items():
            if key == "preset":
                self.preset(value)
            else:
                self.set(key, value)

    def preset(self, name: str) -> None:
        """``baseline``: Optimize and Govern off. ``optimized``: all of them on."""
        if name not in ("baseline", "optimized"):
            raise ValueError("preset must be 'baseline' or 'optimized'")
        on = name == "optimized"
        for flag in OPTIMIZE_ON + GOVERN_ON:
            self.set(flag, on)
