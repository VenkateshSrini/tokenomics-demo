"""ResearchService: the single entry used by both the Gradio UI and AgentCore."""

from __future__ import annotations

import logging
import threading
from contextlib import nullcontext
from typing import Any, TypedDict

from strands import Agent
from strands.types.exceptions import MaxTokensReachedException

from .agents.orchestrator import build_orchestrator

try:  # the app also runs without the library (plug-and-play both ways)
    import tokenomics_kit as tk
except ImportError:  # pragma: no cover - exercised by tests via monkeypatch
    tk = None

log = logging.getLogger("app.service")


class ChatResult(TypedDict):
    """Result of one chat turn."""

    answer: str
    turn: dict[str, Any] | None
    error: str | None


def friendly_error(exc: BaseException) -> str:
    """User-facing message; names the limit that tripped for tokenomics stops."""
    if tk is not None and isinstance(exc, tk.BudgetExceeded):
        if exc.kind == "session_usd":
            return f"Stopped by tokenomics: session budget ${exc.limit:.2f} reached (${exc.observed:.2f} spent)"
        if exc.kind == "session_tokens":
            return f"Stopped by tokenomics: session token budget {int(exc.limit)} reached ({int(exc.observed)} used)"
        return (
            f"Stopped by tokenomics: loop breaker ({int(exc.observed)} model calls in one turn, cap {int(exc.limit)})"
        )
    if isinstance(exc, MaxTokensReachedException):
        return "The answer was cut off by the output limit (max_tokens). Try again or raise the output cap."
    return f"Something went wrong: {type(exc).__name__}: {str(exc)[:200]}"


class ResearchService:
    """Holds one orchestrator per session (lock-protected, in memory only)."""

    def __init__(self) -> None:
        """Start with no sessions."""
        self._agents: dict[str, Agent] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _get(self, session_id: str) -> tuple[Agent, threading.Lock]:
        with self._guard:
            if session_id not in self._agents:
                self._agents[session_id] = build_orchestrator()
                self._locks[session_id] = threading.Lock()
            return self._agents[session_id], self._locks[session_id]

    def chat(self, session_id: str, message: str) -> ChatResult:
        """Run one turn for ``session_id``."""
        agent, lock = self._get(session_id)
        scope = tk.session(session_id) if tk is not None else nullcontext()
        try:
            with lock, scope:
                answer = str(agent(message))
        except Exception as exc:
            if not (tk is not None and isinstance(exc, tk.BudgetExceeded)):
                log.exception("chat failed")
            return {"answer": "", "turn": self._turn(session_id), "error": friendly_error(exc)}
        return {"answer": answer, "turn": self._turn(session_id), "error": None}

    @staticmethod
    def _turn(session_id: str) -> dict[str, Any] | None:
        if tk is None:
            return None
        try:
            return tk.last_turn(session_id)
        except Exception:
            return None

    @staticmethod
    def turn_detail(turn_id: str) -> dict[str, Any] | None:
        """Per-turn evidence for the UI (None without the library)."""
        return tk.turn_detail(turn_id) if tk is not None else None

    def reset(self, session_id: str) -> None:
        """Forget the session's history."""
        with self._guard:
            self._agents.pop(session_id, None)
            self._locks.pop(session_id, None)

    def sessions(self) -> list[str]:
        """Ids of live sessions."""
        with self._guard:
            return list(self._agents)
