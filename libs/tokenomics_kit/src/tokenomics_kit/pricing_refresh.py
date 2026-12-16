"""Fetch, parse, validate and cache the price table. Never raises; never blocks > fetch timeout."""

from __future__ import annotations

import logging
import os
import re
import tempfile
import urllib.request
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from .config import Config
from .pricing import PriceTable

log = logging.getLogger("tokenomics_kit.pricing")

ALWAYS_TRACK = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
USER_AGENT = "tokenomics-kit/0.1 (public price-table refresher)"
Fetcher = Callable[[str, float], str]
Recorder = Callable[[str, dict[str, Any]], None]
_RATE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*MTok", re.I)
_OVER = re.compile(r"(up to|over)\s+([0-9][0-9,]*)\s+tokens", re.I)
_COLS = {
    "input": ("base input", "input"),
    "cache_write_5m": ("5m",),
    "cache_write_1h": ("1h",),
    "cache_read": ("hits",),
    "output": ("output",),
}
_warned_unwritable = False


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None
    except (ValueError, AttributeError):
        return None


def _to_table(data: dict[str, Any], status: str, error: str | None = None) -> PriceTable:
    return PriceTable(
        models=list(data.get("models", [])),
        status=status,
        fetched_at=data.get("fetched_at"),
        expires_at=data.get("expires_at"),
        origin=data.get("origin", "seed"),
        error=error,
        bedrock=dict(data.get("bedrock") or {"global_multiplier": 1.0, "regional_multiplier": 1.1}),
        source_url=data.get("source_url"),
    )


def load_seed() -> dict[str, Any]:
    """Read the packaged, verified seed."""
    text = (resources.files("tokenomics_kit") / "prices.seed.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(text)


def load_cache(path: str) -> dict[str, Any] | None:
    """Read the cache file; None if missing or invalid."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    ok = isinstance(data, dict) and data.get("schema") == 1 and isinstance(data.get("models"), list)
    return data if ok and _parse_ts(data.get("fetched_at")) else None


def needs_refresh(data: dict[str, Any] | None, ttl_days: float, now: datetime) -> bool:
    """Expired = missing, or now >= the earlier of the file's expires_at and fetched_at + current TTL.

    Uses the file's own timestamps (not mtime); taking the earlier bound lets a shorter TTL in ``.env``
    (including 0 = refresh every start) take effect on an existing cache.
    """
    if data is None:
        return True
    by_ttl = _parse_ts(data["fetched_at"]) + timedelta(days=ttl_days)
    stamped = _parse_ts(data.get("expires_at"))
    return now >= (min(stamped, by_ttl) if stamped else by_ttl)


def fetch(url: str, timeout: float = 5.0) -> str:
    """HTTP GET with a descriptive User-Agent (stdlib only)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def _model_key(name: str) -> str:
    base = name.split("(")[0].strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse(markdown: str, extra_ids: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Parse the 'Model pricing' table into model entries (columns mapped by header text)."""
    section = re.split(r"^## Model pricing\s*$", markdown, maxsplit=1, flags=re.M)
    if len(section) < 2:
        return []
    body = re.split(r"^## ", section[1], maxsplit=1, flags=re.M)[0]
    rows = [ln for ln in body.splitlines() if ln.strip().startswith("|")]
    if len(rows) < 3:
        return []
    header = [h.lower() for h in _cells(rows[0])]
    colmap: dict[str, int] = {}
    for key, needles in _COLS.items():
        for i, h in enumerate(header):
            if any(n in h for n in needles) and i not in colmap.values():
                colmap[key] = i
                break
    if len(colmap) < 5:
        return []
    extras = [i for i in extra_ids if i]
    out: dict[str, dict[str, Any]] = {}
    for line in rows[2:]:
        cells = _cells(line)
        if len(cells) <= max(colmap.values()):
            continue
        rates = {k: _RATE.search(cells[i]) for k, i in colmap.items()}
        if not all(rates.values()):
            continue
        values = {k: float(m.group(1)) for k, m in rates.items()}  # type: ignore[union-attr]
        key = _model_key(cells[0])
        over = _OVER.search(cells[0])
        if over and over.group(1).lower() == "over":
            entry = out.setdefault(key, {"match": key})
            entry["long_prompt"] = {"over_tokens": int(over.group(2).replace(",", "")), **values}
        else:
            entry = out.setdefault(key, {"match": key})
            entry.update(values)
            if over:  # "up to N tokens" marks the base tier of a length-priced model
                entry.setdefault("long_prompt_threshold", int(over.group(2).replace(",", "")))
    result = []
    for key, entry in out.items():
        if "input" not in entry or not (key in ALWAYS_TRACK or any(key in i for i in extras)):
            continue
        entry.pop("long_prompt_threshold", None)
        entry["providers"] = ["anthropic", "bedrock"]
        result.append(entry)
    return result


def validate(new: list[dict[str, Any]], previous: list[dict[str, Any]]) -> tuple[bool, str, list[str]]:
    """Return ``(ok, reason, warnings)``; reject the refresh on any structural problem."""
    if len(new) < 3:
        return False, f"only {len(new)} models parsed", []
    new_keys = {m["match"] for m in new}
    for old in previous:
        if re.fullmatch(r"claude-.*-5-5", old["match"]) and old["match"] not in new_keys:
            return False, f"model {old['match']} missing", []
    warnings: list[str] = []
    for m in new:
        for tier in (m, m.get("long_prompt") or m):
            if min(tier[k] for k in ("input", "output", "cache_read", "cache_write_5m")) <= 0:
                return False, f"non-positive rate for {m['match']}", []
            if tier["output"] < tier["input"]:
                return False, f"output < input for {m['match']}", []
            if tier["cache_read"] >= tier["input"]:
                return False, f"cache_read >= input for {m['match']}", []
            if tier["cache_write_5m"] < tier["input"]:
                return False, f"cache_write_5m < input for {m['match']}", []
    prev = {m["match"]: m for m in previous}
    for m in new:
        old = prev.get(m["match"])
        if old and old["input"] and not 1 / 3 <= m["input"] / old["input"] <= 3:
            warnings.append(f"{m['match']} input moved {old['input']} -> {m['input']} (>3x)")
    return True, "ok", warnings


def write_atomic(path: str, data: dict[str, Any]) -> None:
    """Write YAML next to the target and ``os.replace`` it into place."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            yaml.safe_dump(data, fh, sort_keys=False)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _merge(base: dict[str, Any], new: list[dict[str, Any]], now: datetime, ttl: float, url: str) -> dict[str, Any]:
    kept = [m for m in base["models"] if m.get("synthetic")]
    return {
        **{k: v for k, v in base.items() if k not in ("models", "origin", "fetched_at", "expires_at", "source_url")},
        "origin": "refreshed",
        "fetched_at": _iso(now),
        "expires_at": _iso(now + timedelta(days=ttl)),
        "source_url": url.removesuffix(".md"),
        "models": new + kept,
    }


def _diff(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[str]:
    prev = {m["match"]: m for m in old}
    return [
        f"{m['match']}: {prev[m['match']]['input']}/{prev[m['match']]['output']} -> {m['input']}/{m['output']}"
        for m in new
        if m["match"] in prev and (prev[m["match"]]["input"], prev[m["match"]]["output"]) != (m["input"], m["output"])
    ]


def _try_refresh(
    cfg: Config, base: dict[str, Any], now: datetime, fetcher: Fetcher, extra: Iterable[str], record: Recorder
) -> dict[str, Any] | None:
    global _warned_unwritable
    try:
        new = parse(fetcher(cfg.prices_url, 5.0), extra)
        ok, reason, warnings = validate(new, base["models"])
        if not ok:
            raise ValueError(reason)
    except Exception as exc:
        record("prices_refresh_failed", {"reason": f"{type(exc).__name__}: {str(exc)[:120]}"})
        return None
    for w in warnings:
        log.warning("price anomaly: %s", w)
    data = _merge(base, new, now, cfg.prices_ttl_days, cfg.prices_url)
    try:
        write_atomic(cfg.prices_path, data)
    except OSError as exc:
        if not _warned_unwritable:
            log.warning("price cache not writable (%s); keeping prices in memory only", exc)
            _warned_unwritable = True
    record("prices_refreshed", {"changed": _diff(base["models"], new), "warnings": warnings})
    return data


def ensure_fresh(
    cfg: Config,
    now: datetime | None = None,
    fetcher: Fetcher | None = None,
    extra_ids: Iterable[str] = (),
    recorder: Recorder | None = None,
    force: bool = False,
) -> PriceTable:
    """Load cache or seed, refresh when expired (or ``force``), and return the resulting table."""
    record: Recorder = recorder or (lambda kind, detail: None)
    now = now or datetime.now(UTC)
    try:
        seed = load_seed()
        cache = load_cache(cfg.prices_path)
        base = cache or seed
        expired = needs_refresh(cache, cfg.prices_ttl_days, now)
        if cfg.prices_refresh == "never" or not (expired or force):
            status = "fresh" if cache and not expired else ("expired_stale" if cache else "seed")
            return _to_table(base, status)
        data = _try_refresh(cfg, base, now, fetcher or fetch, extra_ids, record)
        if data is not None:
            return _to_table(data, "fresh")
        return _to_table(base, "expired_stale" if cache else "seed", error="refresh failed")
    except Exception as exc:
        log.warning("price loading failed: %s", exc)
        return _to_table(load_seed(), "seed", error=str(exc)[:120])
