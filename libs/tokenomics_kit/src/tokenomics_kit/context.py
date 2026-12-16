"""Per-call context: session binding, invocation stack, per-turn model-call counters.

Strands copies ``contextvars`` into its worker threads (verified in docs/API_VERIFICATION.md), so
sub-agents invoked from tools see the parent's stack. A host that runs tools in its own threads
must use ``contextvars.copy_context().run`` for attribution to survive.
"""

from __future__ import annotations

import contextvars
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_session: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("tk_session", default=None)
_stack: contextvars.ContextVar[tuple[tuple[str, str], ...]] = contextvars.ContextVar("tk_stack", default=())
_turn: contextvars.ContextVar[str | None] = contextvars.ContextVar("tk_turn", default=None)

_counts: dict[str, int] = {}
_counts_lock = threading.Lock()


@contextmanager
def session(session_id: str, *, user_id: str | None = None, label: str | None = None) -> Iterator[None]:
    """Bind ``session_id`` for every agent invocation inside the block."""
    token = _session.set({"session_id": session_id, "user_id": user_id, "label": label})
    try:
        yield
    finally:
        _session.reset(token)


def bound_session() -> dict[str, Any] | None:
    """The session bound by ``session()``, or None."""
    return _session.get()


def current_session(agent: Any) -> str:
    """Session id: context manager > ``agent.state['tokenomics_session_id']`` > ``agent.agent_id``."""
    bound = _session.get()
    if bound:
        return bound["session_id"]
    try:
        value = agent.state.get("tokenomics_session_id")
        if value:
            return str(value)
    except Exception:
        pass
    return str(getattr(agent, "agent_id", "default"))


def push_invocation(agent_name: str) -> tuple[str, str | None, int]:
    """Register a new invocation; returns ``(invocation_id, parent_id, depth)``."""
    stack = _stack.get()
    invocation_id = uuid.uuid4().hex[:16]
    parent = stack[-1][0] if stack else None
    if not stack:
        _turn.set(invocation_id)
    _stack.set((*stack, (invocation_id, agent_name)))
    return invocation_id, parent, len(stack)


def pop_invocation() -> None:
    """Remove the innermost invocation; clears the turn when the stack empties."""
    stack = _stack.get()
    if not stack:
        return
    finished = stack[:-1]
    _stack.set(finished)
    if not finished:
        turn = _turn.get()
        _turn.set(None)
        if turn:
            with _counts_lock:
                _counts.pop(turn, None)


def current_turn() -> str | None:
    """turn_id of the running top-level invocation, if any."""
    return _turn.get()


def stack_names() -> list[str]:
    """Agent names currently on the invocation stack (outermost first)."""
    return [name for _, name in _stack.get()]


def count_model_call() -> tuple[str | None, int]:
    """Increment and return the model-call counter of the current turn."""
    turn = _turn.get()
    if turn is None:
        return None, 0
    with _counts_lock:
        _counts[turn] = _counts.get(turn, 0) + 1
        return turn, _counts[turn]
