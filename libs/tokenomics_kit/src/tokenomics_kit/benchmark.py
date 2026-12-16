"""A/B benchmark: run the same prompts under two flag sets and compare cost."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any

from . import runtime
from .context import session
from .governance import BudgetExceeded

log = logging.getLogger("tokenomics_kit.benchmark")
HONESTY = "LLM output varies; run at least 3 prompts and treat savings as indicative."


def _verdict(row: dict[str, Any]) -> str:
    pct, tok = row.get("pct_saving"), row.get("token_pct_saving")
    if pct is not None:
        word = "cheaper" if pct >= 0 else "more expensive"
        return f"Variant B was {abs(pct):.1f}% {word} than A (dollars, estimated from list prices)."
    if tok is not None:
        word = "fewer" if tok >= 0 else "more"
        return f"Dollar cost is unavailable (unpriced model); B used {abs(tok):.1f}% {word} tokens than A."
    return "Not enough data to compare."


def ab_compare(
    run: Callable[[str, str], None], *, label: str, a: dict[str, Any], b: dict[str, Any], prompts: list[str]
) -> dict[str, Any]:
    """Run ``prompts`` under flag sets ``a`` and ``b`` (fresh sessions) and return the v_bench_compare row."""
    tk = runtime.get()
    if tk is None:
        raise RuntimeError("tokenomics_kit is not started: call tk.start(...) first")
    bench_id = uuid.uuid4().hex[:8]
    previous = tk.flags.as_dict()
    try:
        for variant, spec in (("A", a), ("B", b)):
            tk.flags.apply(spec)
            sid = f"bench-{bench_id}-{variant}"
            tk.store.upsert_session(sid, label=label, app_name=tk.app_name, run_tag=f"bench:{bench_id}:{variant}")
            with session(sid, label=label):
                for prompt in prompts:
                    try:
                        run(sid, prompt)
                    except BudgetExceeded:
                        continue
                    except Exception as exc:
                        log.warning("benchmark prompt failed: %s", exc)
            tk.store.insert_benchmark(
                {
                    "bench_id": bench_id,
                    "label": label,
                    "variant": variant,
                    "session_id": sid,
                    "flags_json": _dump(tk.flags.as_dict()),
                    "prompt_count": len(prompts),
                }
            )
    finally:
        for name, value in previous.items():
            tk.flags.set(name, value)
    rows = tk.store.query("SELECT * FROM v_bench_compare WHERE bench_id = ?", [bench_id])
    row = rows[0] if rows else {"bench_id": bench_id}
    return {**row, "verdict": _verdict(row), "honesty_note": HONESTY}


def _dump(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value)
