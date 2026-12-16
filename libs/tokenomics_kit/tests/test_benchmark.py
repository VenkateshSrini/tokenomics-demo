"""A/B benchmark and portability."""

import runpy
from pathlib import Path

import pytest
import tokenomics_kit as tk
from fakes import FakeModel
from strands import Agent


@pytest.fixture
def kit(tmp_path):
    handle = tk.start(
        "bench",
        prices_path=str(tmp_path / "p.yaml"),
        prices_refresh="never",
        tiers={"strong": "fake-strong", "fast": "fake-fast"},
    )
    yield handle
    tk.stop()


def run(session_id, prompt):
    model = FakeModel("fake-strong", usage={"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100})
    Agent(model=model, name="research", callback_handler=None)(prompt)


def test_ab_compare_saving_matches_hand_computed(kit):
    before = tk.flags.as_dict()
    out = tk.ab_compare(run, label="routing", a={"preset": "baseline"}, b={"preset": "optimized"}, prompts=["p1", "p2"])
    # A: 2 x (1000*3 + 100*15)/1e6 = 0.009 ; B (routed to fake-fast): 2 x 0.00045 = 0.0009 -> 90%
    assert out["a_cost"] == pytest.approx(0.009) and out["b_cost"] == pytest.approx(0.0009)
    assert out["pct_saving"] == pytest.approx(90.0)
    assert "cheaper" in out["verdict"] and "at least 3 prompts" in out["honesty_note"]
    assert tk.flags.as_dict() == before  # flags restored
    assert kit.store.query("SELECT COUNT(*) AS n FROM benchmarks")[0]["n"] == 2


def test_ab_compare_restores_flags_on_error(kit):
    def boom(session_id, prompt):
        raise tk.BudgetExceeded("x", kind="session_usd", limit=1, observed=2, session_id=session_id, agent_name="a")

    tk.ab_compare(boom, label="x", a={"preset": "baseline"}, b={"preset": "optimized"}, prompts=["p"])
    assert tk.flags.get("model_routing") is False


def test_portability_minimal_app(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("TOKENOMICS_PRICES_REFRESH", "never")
    monkeypatch.setenv("TOKENOMICS_PRICES_PATH", str(tmp_path / "p.yaml"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    runpy.run_path(str(Path(__file__).parents[3] / "examples" / "minimal_app.py"), run_name="__main__")
    out = capsys.readouterr().out
    assert "Hello from the stub" in out and "'total_tokens': 128" in out
    tk.stop()
