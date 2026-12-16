"""FAKE_LLM scenario through the real service: every tokenomics feature leaves evidence."""

import tokenomics_kit as tk
from tokenomics_kit.ui.views_features import KINDS, feature_pages

from app.service import ResearchService


def test_optimized_preset_triggers_all_eight_features(kit):
    svc = ResearchService()
    tk.flags.preset("optimized")
    tk.flags.set("window_messages", 4)
    tk.flags.set("turn_model_call_cap", 25)
    for prompt in ("Research a standing desk", "Research a robot vacuum", "Research headphones and save it to a file"):
        assert svc.chat("main", prompt)["error"] is None
    cap = svc.chat("main", "Research a desk [long]")  # answer longer than the orchestrator output cap
    assert cap["error"] and "output limit" in cap["error"]
    loop = svc.chat("loop", "Research things [loop]")
    assert loop["error"] and "loop breaker" in loop["error"]
    tk.flags.set("session_usd_cap", 0.0001)
    blocked = svc.chat("main", "Research another desk")
    assert blocked["error"] and "session budget" in blocked["error"]

    snap = tk.snapshot()
    impact = {r["feature"]: r for r in snap["v_feature_impact"]}
    for name in KINDS:
        assert impact[name]["status"] == "on" and (impact[name]["events"] or 0) > 0, name
    ledger = {r["feature"]: r for r in snap["v_savings_ledger"]}
    assert ledger["prompt_caching"]["basis"] == "measured" and ledger["model_routing"]["basis"] == "estimated"
    assert ledger["model_routing"]["usd_saved"] > 0 and ledger["prompt_caching"]["usd_saved"] > 0
    html = "".join(feature_pages(snap))
    assert "OFF — no evidence recorded" not in html
    # workers' prompts are below the minimum cacheable size: the UI must be able to show exactly that
    assert impact["prompt_caching"]["below_min_events"] > 0


def test_baseline_preset_cards_render(kit):
    svc = ResearchService()
    assert svc.chat("s", "Research a desk")["error"] is None
    snap = tk.snapshot()
    assert all(r["status"] == "off" for r in snap["v_feature_impact"] if r["feature"] != "metering")
    assert "OFF — no evidence recorded" in "".join(feature_pages(snap))
