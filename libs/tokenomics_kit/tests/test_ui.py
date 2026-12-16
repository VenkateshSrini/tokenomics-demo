"""UI: every feature card renders with evidence in a full scenario; Blocks builds; refresh handler runs."""

import gradio as gr
import pytest
import tokenomics_kit as tk
from fakes import CACHE_SEEN, FakeModel
from strands import Agent, tool
from strands.types.exceptions import MaxTokensReachedException
from tokenomics_kit.ui import render_tokenomics_tab, turn_badge, turn_details_html
from tokenomics_kit.ui.views_features import KINDS, feature_pages
from tokenomics_kit.ui.views_overview import efficiency_html, overview_html


@pytest.fixture
def kit(tmp_path):
    CACHE_SEEN.clear()
    handle = tk.start(
        "ui",
        prices_path=str(tmp_path / "p.yaml"),
        prices_refresh="never",
        tiers={"strong": "fake-strong", "fast": "fake-fast"},
    )
    yield handle
    tk.stop()


@tool
def big() -> str:
    """Large output."""
    return "x" * 12000


@tool
def spin() -> str:
    """Spin."""
    return "again"


def scenario():
    """Triggers every feature once (optimized preset)."""
    tk.flags.preset("optimized")
    tk.flags.set("window_messages", 4)
    tk.flags.set("turn_model_call_cap", 3)
    sysmsg = "s" * 4000
    orch = Agent(model=FakeModel(), name="orchestrator", system_prompt=sysmsg, tools=[big], callback_handler=None)
    with tk.session("full"):
        for i in range(4):
            orch.model.plan = [("tool", "big", {})] if i == 0 else []
            orch(f"turn {i}")
    with tk.session("full"):
        with pytest.raises(MaxTokensReachedException):
            Agent(model=FakeModel("fake-strong", stop_reason="max_tokens"), name="research", callback_handler=None)("x")
        looper = Agent(
            model=FakeModel(plan=[("tool", "spin", {})] * 20), name="writer", tools=[spin], callback_handler=None
        )
        with pytest.raises(tk.LoopBreak):
            looper("go")
    tk.flags.set("session_usd_cap", 0.00001)
    with tk.session("full"), pytest.raises(tk.BudgetExceeded):
        Agent(model=FakeModel(), name="analyst", callback_handler=None)("over budget")


def test_all_eight_cards_with_evidence(kit):
    scenario()
    snap = tk.snapshot()
    chunks = "".join(feature_pages(snap))
    for name in KINDS:
        assert f"<h4>{name}</h4>" in chunks
    by = {r["feature"]: r for r in snap["v_feature_impact"]}
    for name in KINDS:
        assert by[name]["status"] == "on" and (by[name]["events"] or 0) > 0, name
    assert "Measured" in chunks and "Estimated" in chunks and "Not quantified" in chunks
    assert "OFF — no evidence recorded" not in chunks
    assert overview_html(snap) and efficiency_html(snap)
    turn = tk.last_turn("full")
    assert "model calls" in turn_badge(turn)
    detail = tk.turn_detail(turn["turn_id"])
    assert "Agent tree" in turn_details_html(detail)


def test_baseline_cards_render_off(kit):
    snap = tk.snapshot()
    chunks = "".join(feature_pages(snap))
    assert chunks.count("OFF — no evidence recorded") == 7  # metering is on by default
    assert "—" in overview_html(snap)


def test_blocks_build_and_refresh(kit):
    scenario()
    with gr.Blocks() as demo:
        render_tokenomics_tab(refresh_seconds=1.0, run=lambda sid, p: None, example_prompts=["a", "b"])
    refresh = next(f.fn for f in demo.fns.values() if getattr(f.fn, "__name__", "") == "refresh")
    out = refresh(None, None, "")
    assert out[0].count('class="kpi') >= 8
