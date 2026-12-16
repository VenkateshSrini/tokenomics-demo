"""Auto-attach: wraps ``strands.Agent.__init__`` so new agents get the hooks, and unwraps budget errors."""

from __future__ import annotations

import functools
import inspect
from typing import Any

import strands

from .governance import BudgetExceeded
from .runtime import Tokenomics

_originals: dict[str, Any] = {}


def find_budget_error(exc: BaseException) -> BudgetExceeded | None:
    """Strands wraps hook errors from later cycles in EventLoopException; dig the BudgetExceeded out."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, BudgetExceeded):
            return exc
        seen.add(id(exc))
        exc = getattr(exc, "original_exception", None) or exc.__cause__ or exc.__context__
    return None


def _unwrapping(fn: Any) -> Any:
    """Re-raise a wrapped BudgetExceeded as itself so hosts only ever catch one type."""
    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def awrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return await fn(*args, **kwargs)
            except BudgetExceeded:
                raise
            except Exception as exc:
                found = find_budget_error(exc)
                if found is None:
                    raise
                raise found from None

        return awrapper

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except BudgetExceeded:
            raise
        except Exception as exc:
            found = find_budget_error(exc)
            if found is None:
                raise
            raise found from None

    return wrapper


def install(tk: Tokenomics) -> None:
    """Patch ``Agent.__init__`` (+ call entry points) once; agents created earlier are not retrofitted."""
    if _originals:
        return
    from .governance import GovernanceHook
    from .meter import MeterHook
    from .patterns import PatternHook

    agent_cls = strands.Agent
    _originals.update(__init__=agent_cls.__init__, __call__=agent_cls.__call__, invoke_async=agent_cls.invoke_async)
    original_init = _originals["__init__"]

    @functools.wraps(original_init)
    def patched(self: Any, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        try:
            if getattr(self, "_tk_attached", False):
                return
            self._tk_attached = True
            for hook in (MeterHook(tk), GovernanceHook(tk), PatternHook(tk)):  # Meter outermost
                self.hooks.add_hook(hook)
        except Exception as exc:
            tk.warn_once("injector", exc)

    agent_cls.__init__ = patched
    agent_cls.__call__ = _unwrapping(_originals["__call__"])
    agent_cls.invoke_async = _unwrapping(_originals["invoke_async"])


def uninstall() -> None:
    """Restore the original methods."""
    for name, original in _originals.items():
        setattr(strands.Agent, name, original)
    _originals.clear()
