"""Library configuration: one frozen dataclass; defaults < environment < explicit overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, replace
from typing import Any

DEFAULT_PRICES_URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"


def parse_kv(text: str) -> dict[str, str]:
    """Parse 'a=1,b=2' into {'a': '1', 'b': '2'}; blank parts are skipped."""
    out: dict[str, str] = {}
    for part in text.split(","):
        if "=" in part:
            key, _, value = part.partition("=")
            out[key.strip()] = value.strip()
    return out


def parse_int_kv(text: str) -> dict[str, int]:
    """Parse 'a=1,b=2' into {'a': 1, 'b': 2}."""
    return {k: int(v) for k, v in parse_kv(text).items()}


def parse_bool(text: str) -> bool:
    """Interpret common truthy strings."""
    return str(text).strip().lower() in ("1", "true", "yes", "on")


def parse_list(text: str) -> tuple[str, ...]:
    """Parse 'a,b' into ('a', 'b')."""
    return tuple(p.strip() for p in text.split(",") if p.strip())


@dataclass(frozen=True)
class Config:
    """Every library setting (see README table). Env var is TOKENOMICS_<KEY upper>."""

    enabled: bool = True
    prices_path: str = "./.tokenomics/prices.yaml"
    prices_ttl_days: float = 2.0
    prices_refresh: str = "auto"
    prices_url: str = DEFAULT_PRICES_URL
    bedrock_endpoint: str = "global"
    log_events: bool = False
    session_usd_cap: float = 0.50
    session_token_cap: int = 400000
    turn_model_call_cap: int = 25
    tool_result_chars: int = 4000
    window_messages: int = 12
    window_agents: tuple[str, ...] = ("orchestrator",)
    output_caps: dict[str, int] = field(
        default_factory=lambda: {"orchestrator": 1500, "research": 1200, "analyst": 2500, "writer": 3000}
    )
    routing: dict[str, str] = field(
        default_factory=lambda: {"orchestrator": "strong", "research": "fast", "analyst": "fast", "writer": "fast"}
    )
    tiers: dict[str, str] = field(default_factory=dict)


_PARSERS: dict[str, Any] = {
    "enabled": parse_bool,
    "log_events": parse_bool,
    "prices_ttl_days": float,
    "session_usd_cap": float,
    "session_token_cap": int,
    "turn_model_call_cap": int,
    "tool_result_chars": int,
    "window_messages": int,
    "window_agents": parse_list,
    "output_caps": parse_int_kv,
    "routing": parse_kv,
    "tiers": parse_kv,
}


def load(overrides: dict[str, Any] | None = None, environ: dict[str, str] | None = None) -> Config:
    """Build a Config: defaults, then TOKENOMICS_* env vars, then explicit overrides."""
    env = os.environ if environ is None else environ
    values: dict[str, Any] = {}
    for f in fields(Config):
        raw = env.get(f"TOKENOMICS_{f.name.upper()}")
        if raw is not None and raw != "":
            values[f.name] = _PARSERS.get(f.name, str)(raw)
    for key, value in (overrides or {}).items():
        if key not in {f.name for f in fields(Config)}:
            raise TypeError(f"unknown tokenomics config key: {key}")
        values[key] = value
    return replace(Config(), **values)


def load_dotenv(path: str | None = None) -> bool:
    """Best-effort ``.env`` load (never overrides real env vars); False if python-dotenv is absent."""
    try:
        import dotenv
    except ImportError:
        return False
    return dotenv.load_dotenv(path or dotenv.find_dotenv(usecwd=True), override=False)
