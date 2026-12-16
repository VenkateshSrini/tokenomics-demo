"""Price resolution and cost math. The ONLY place token counts are multiplied by prices."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

_RATE_KEYS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")


@dataclass
class PriceTable:
    """Active prices plus where they came from."""

    models: list[dict[str, Any]] = field(default_factory=list)
    status: str = "seed"  # fresh | expired_stale | seed | synthetic_only
    fetched_at: str | None = None
    expires_at: str | None = None
    origin: str = "seed"
    error: str | None = None
    bedrock: dict[str, float] = field(default_factory=lambda: {"global_multiplier": 1.0, "regional_multiplier": 1.1})
    source_url: str | None = None


_lock = threading.Lock()
_table = PriceTable()
_regional = False


def set_table(table: PriceTable, *, regional: bool = False) -> None:
    """Install the active table (called by ``start`` and the refresher)."""
    global _table, _regional
    with _lock:
        _table, _regional = table, regional


def get_table() -> PriceTable:
    """Return the active table."""
    with _lock:
        return _table


def resolve(model_id: str | None, provider: str | None) -> dict[str, Any] | None:
    """Longest-substring match on ``match``; the entry must list the provider or ``any``."""
    if not model_id:
        return None
    best: dict[str, Any] | None = None
    for entry in get_table().models:
        providers = entry.get("providers", ["any"])
        if entry["match"] in model_id and ("any" in providers or provider in providers):
            if best is None or len(entry["match"]) > len(best["match"]):
                best = entry
    return best


def multiplier(provider: str | None) -> float:
    """Bedrock endpoint multiplier (regional premium); 1.0 for everything else."""
    if provider != "bedrock":
        return 1.0
    table = get_table()
    return float(table.bedrock.get("regional_multiplier" if _regional else "global_multiplier", 1.0))


def is_synthetic(model_id: str | None, provider: str | None) -> bool:
    """True when the model resolves to a synthetic (fake) price entry."""
    entry = resolve(model_id, provider)
    return bool(entry and entry.get("synthetic"))


def _rates(price: dict[str, Any], prompt_tokens: int, model_calls: int) -> tuple[dict[str, Any], bool]:
    """Pick base or long-prompt rates from the average prompt size per call; flag ambiguity."""
    tier = price.get("long_prompt")
    if not tier:
        return price, False
    avg = prompt_tokens / max(model_calls, 1)
    return (tier if avg > tier["over_tokens"] else price), (model_calls > 1 and avg > 0.5 * tier["over_tokens"])


def cost(
    price: dict[str, Any] | None,
    input_tokens: int,
    output_tokens: int,
    cache_read: int | None,
    cache_write: int | None,
    model_calls: int = 1,
    *,
    provider: str | None = None,
) -> tuple[float | None, float | None, bool]:
    """Return ``(cost_usd, cost_no_cache_usd, approx)``; ``(None, None, False)`` if unpriced.

    ``input_tokens`` excludes cache tokens. Cache writes use the 5-minute rate. Long-prompt tiers
    (Haiku 5.5) are chosen from the average prompt size per model call; ``approx`` marks the
    ambiguous case (several calls, average above 50% of the threshold).
    """
    if price is None:
        return None, None, False
    cr, cw = cache_read or 0, cache_write or 0
    rates, approx = _rates(price, input_tokens + cr + cw, model_calls)
    mult = multiplier(provider)
    total = input_tokens * rates["input"] + output_tokens * rates["output"]
    total += cr * rates["cache_read"] + cw * rates["cache_write_5m"]
    no_cache = (input_tokens + cr + cw) * rates["input"] + output_tokens * rates["output"]
    return total / 1e6 * mult, no_cache / 1e6 * mult, approx


def cache_breakdown(
    price: dict[str, Any] | None,
    input_tokens: int,
    cache_read: int | None,
    cache_write: int | None,
    model_calls: int = 1,
    *,
    provider: str | None = None,
) -> tuple[float | None, float | None]:
    """Return ``(gross_read_saving_usd, write_premium_usd)``; net saving = gross - premium."""
    if price is None:
        return None, None
    cr, cw = cache_read or 0, cache_write or 0
    rates, _ = _rates(price, input_tokens + cr + cw, model_calls)
    mult = multiplier(provider) / 1e6
    return cr * (rates["input"] - rates["cache_read"]) * mult, cw * (rates["cache_write_5m"] - rates["input"]) * mult
