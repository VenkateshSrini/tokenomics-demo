"""The ``Tokenomics`` handle (config, store, flags) plus ``start`` / ``stop`` wiring."""

from __future__ import annotations

import atexit
import logging
import threading
from typing import Any

import yaml

from . import config as config_mod
from . import pricing, pricing_refresh
from .flags import FlagSet
from .store import Store

log = logging.getLogger("tokenomics_kit")
_instance: Tokenomics | None = None
_lock = threading.Lock()


class Tokenomics:
    """Everything the hooks need: config, store, flags, app name and the in-flight invocation registry."""

    def __init__(self, app_name: str, cfg: config_mod.Config) -> None:
        """Create the in-memory store, the flag set and register initial flag state."""
        self.app_name = app_name
        self.config = cfg
        self.store = Store()
        self.flags = FlagSet(cfg, recorder=self._on_flag_change)
        self.active: dict[str, Any] = {}  # invocation_id -> meter record (for in-flight budget checks)
        self.cache_announced: set[str] = set()  # agent names that already emitted cache_enabled
        self._warned: set[str] = set()
        for name, value in self.flags.as_dict().items():
            self.store.set_flag_state(name, value)

    def _on_flag_change(self, kind: str, detail: dict[str, Any]) -> None:
        self.store.insert_control(None, None, kind, detail)
        self.store.set_flag_state(detail["flag"], detail["new"])

    def control(
        self, kind: str, detail: dict[str, Any], session_id: str | None = None, agent: str | None = None
    ) -> None:
        """Record a control event; never raises (metering must not break the host)."""
        try:
            self.store.insert_control(session_id, agent, kind, detail)
        except Exception as exc:
            self.warn_once("control", exc)

    def warn_once(self, hook: str, exc: BaseException) -> None:
        """Log a library failure once per hook name at WARNING."""
        if hook not in self._warned:
            self._warned.add(hook)
            log.warning("tokenomics_kit: %s failed (%s: %s); continuing", hook, type(exc).__name__, exc)

    def meter_error(self, hook: str, exc: BaseException) -> None:
        """Count a hook failure as a ``meter_error`` control event."""
        self.warn_once(hook, exc)
        try:
            msg = str(exc)[:120]
            self.store.insert_control(
                None, None, "meter_error", {"hook": hook, "exc_type": type(exc).__name__, "msg_short": msg}
            )
        except Exception:
            pass

    def load_prices(self, force: bool = False) -> pricing.PriceTable:
        """(Re)load prices; never raises."""
        table = pricing_refresh.ensure_fresh(
            self.config,
            extra_ids=self.config.tiers.values(),
            recorder=lambda kind, d: self.control(kind, d),
            force=force,
        )
        pricing.set_table(table, regional=self.config.bedrock_endpoint == "regional")
        return table


def get() -> Tokenomics | None:
    """The running instance, if any."""
    return _instance


def start(app_name: str, *, config_path: str | None = None, **overrides: Any) -> Tokenomics:
    """Idempotent. Create store, load prices, install the injector, register the atexit wipe."""
    global _instance
    with _lock:
        if _instance is not None:
            return _instance
        config_mod.load_dotenv()
        merged: dict[str, Any] = {}
        if config_path:
            with open(config_path, encoding="utf-8") as fh:
                merged.update(yaml.safe_load(fh) or {})
        merged.update(overrides)
        if "tiers" in merged:  # explicit tiers win over the env var but keep any env-only tiers
            merged["tiers"] = {**config_mod.load().tiers, **merged["tiers"]}
        tk = Tokenomics(app_name, config_mod.load(merged))
        tk.load_prices()
        if tk.config.enabled:
            from . import injector

            injector.install(tk)
        atexit.register(stop)
        _instance = tk
        return tk


def stop() -> None:
    """Uninstall the injector and drop the in-memory store (also registered with atexit)."""
    global _instance
    with _lock:
        tk, _instance = _instance, None
    if tk is None:
        return
    from . import injector

    injector.uninstall()
    tk.store.close()
