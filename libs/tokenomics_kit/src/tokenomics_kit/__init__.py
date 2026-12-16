"""Public API of tokenomics_kit: observe, optimize and govern the token cost of Strands agents."""

from __future__ import annotations

from typing import Any

from . import report as _report
from . import runtime as _runtime
from .benchmark import ab_compare
from .context import session
from .governance import BudgetExceeded, LoopBreak
from .runtime import Tokenomics, start, stop

__all__ = [
    "BudgetExceeded",
    "LoopBreak",
    "Tokenomics",
    "ab_compare",
    "flags",
    "last_turn",
    "refresh_prices",
    "report",
    "session",
    "snapshot",
    "start",
    "stop",
    "turn_detail",
]


class _Flags:
    """Live view of the running instance's FlagSet (``tk.flags.get/set/as_dict/preset``)."""

    def _fs(self):
        tk = _runtime.get()
        if tk is None:
            raise RuntimeError("tokenomics_kit is not started: call tk.start(...) first")
        return tk.flags

    def get(self, name: str) -> Any:
        """Current value of a flag or parameter."""
        return self._fs().get(name)

    def set(self, name: str, value: Any) -> None:
        """Change a flag or parameter (records a flag_change control event)."""
        self._fs().set(name, value)

    def as_dict(self) -> dict[str, Any]:
        """All flags and parameters."""
        return self._fs().as_dict()

    def preset(self, name: str) -> None:
        """Apply ``baseline`` or ``optimized``."""
        self._fs().preset(name)

    def since(self, name: str) -> str:
        """ISO timestamp of the last change."""
        return self._fs().since(name)


flags = _Flags()
report = _report.report
snapshot = _report.snapshot
last_turn = _report.last_turn
turn_detail = _report.turn_detail


def refresh_prices() -> dict[str, Any]:
    """Force a price refresh now (ignores the TTL); returns the price status."""
    tk = _runtime.get()
    if tk is None:
        raise RuntimeError("tokenomics_kit is not started: call tk.start(...) first")
    tk.load_prices(force=True)
    return _report.price_status(tk)
