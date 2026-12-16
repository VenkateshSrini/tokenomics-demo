"""Engine: metering, nesting, flags, governance, feature evidence, failure isolation. No network."""

import json
import time

import pytest
import tokenomics_kit as tk
from fakes import CACHE_SEEN, FakeModel
from strands import Agent, tool
from strands.types.exceptions import MaxTokensReachedException

TIERS = {"strong": "fake-strong", "fast": "fake-fast"}


@pytest.fixture
def kit(tmp_path):
    CACHE_SEEN.clear()
    handle = tk.start("test", prices_path=str(tmp_path / "p.yaml"), prices_refresh="never", tiers=TIERS)
    yield handle
    tk.stop()


def agent(name="orchestrator", model=None, tools=None, system_prompt="s" * 400, **kw):
    return Agent(
        model=model or FakeModel(),
        name=name,
        tools=tools or [],
        system_prompt=system_prompt,
        callback_handler=None,
        **kw,
    )


def usage_rows(kit, where="1=1"):
    return kit.store.query(f"SELECT * FROM usage_events WHERE {where} AND status <> 'blocked' ORDER BY ts")


def kinds(kit, kind):
    return [
        dict(r, detail=json.loads(r["detail_json"]))
        for r in kit.store.query("SELECT * FROM control_events WHERE kind = ?", [kind])
    ]


def test_single_invocation_one_row(kit):
    m = FakeModel(usage={"inputTokens": 100, "outputTokens": 20, "totalTokens": 120})
    with tk.session("s1"):
        agent(model=m)("hello")
    (row,) = usage_rows(kit)
    assert (row["input_tokens"], row["output_tokens"], row["total_tokens"], row["model_calls"]) == (100, 20, 120, 1)
    assert row["cache_read_tokens"] is None and row["session_id"] == "s1" and row["status"] == "ok"
    # fake-strong: (100*3 + 20*15)/1e6 = 0.0006
    assert row["cost_usd"] == pytest.approx(0.0006)
    assert len(kit.store.query("SELECT * FROM model_call_events")) == 1


def test_nested_agents_parent_child(kit):
    @tool
    def research_tool(q: str) -> str:
        """Worker."""
        return str(agent("research", FakeModel("fake-fast"))(q))

    orch = agent(model=FakeModel(plan=[("tool", "research_tool", {"q": "x"})]), tools=[research_tool])
    with tk.session("nest"):
        orch("go")
    rows = usage_rows(kit)
    assert len(rows) == 2
    parent = next(r for r in rows if r["agent_name"] == "orchestrator")
    child = next(r for r in rows if r["agent_name"] == "research")
    assert child["parent_invocation_id"] == parent["invocation_id"] and child["depth"] == 1 and parent["depth"] == 0
    assert child["turn_id"] == parent["turn_id"] == parent["invocation_id"]
    assert child["session_id"] == "nest" and parent["tool_calls"] == 1 and parent["model_calls"] == 2


def test_session_fallback_order(kit):
    a = agent()
    a.state.set("tokenomics_session_id", "from-state")
    a("x")
    a2 = agent()
    a2("x")
    with tk.session("from-ctx"):
        a("y")
    sessions = [r["session_id"] for r in usage_rows(kit)]
    assert sessions == ["from-state", "default", "from-ctx"]


def test_tool_result_cap_toggle(kit):
    @tool
    def big() -> str:
        """Big output."""
        return "x" * 10000

    def run():
        agent(model=FakeModel(plan=[("tool", "big", {})]), tools=[big])("go")
        return kinds(kit, "tool_truncate")

    assert run() == []
    tk.flags.set("tool_result_cap", True)
    (ev,) = run()
    assert ev["detail"]["original_chars"] == 10000 and ev["detail"]["cap_chars"] == 4000
    assert ev["detail"]["removed_chars"] == 6000 and ev["detail"]["est_tokens_removed"] == 1500
    tk.flags.set("tool_result_cap", False)
    assert len(run()) == 1  # no new event


def test_output_caps_set_and_restore(kit):
    m = FakeModel(max_tokens=9999)
    a = agent("writer", m)
    a("x")
    assert m.config["max_tokens"] == 9999
    tk.flags.set("output_caps", True)
    a("x")
    assert m.config["max_tokens"] == 3000
    tk.flags.set("output_caps", False)
    a("x")
    assert m.config["max_tokens"] == 9999


def test_routing_change_and_restore(kit):
    m = FakeModel("fake-strong")
    a = agent("research", m)
    tk.flags.set("model_routing", True)
    a("x")
    assert m.config["model_id"] == "fake-fast"
    tk.flags.set("model_routing", False)
    a("x")
    assert m.config["model_id"] == "fake-strong"
    assert [e["detail"]["reason"] for e in kinds(kit, "routing_override")] == ["flag_on", "flag_off_restore"]


def test_budget_blocks(kit):
    tk.flags.set("budget_enforcement", True)
    tk.flags.set("session_usd_cap", 0.0001)
    m = FakeModel(usage={"inputTokens": 100, "outputTokens": 20, "totalTokens": 120})
    a = agent(model=m)
    with tk.session("b"):
        a("first")
        with pytest.raises(tk.BudgetExceeded) as err:
            a("second")
    assert err.value.kind == "session_usd" and err.value.session_id == "b"
    assert kit.store.query("SELECT COUNT(*) AS n FROM usage_events WHERE status = 'blocked'")[0]["n"] == 1
    (ev,) = kinds(kit, "budget_block")
    assert {"kind", "limit", "observed", "session_id", "agent", "mode", "soft_overshoot_note"} <= set(ev["detail"])


def test_loop_breaker(kit):
    @tool
    def spin() -> str:
        """Spin."""
        return "again"

    tk.flags.set("loop_breaker", True)
    tk.flags.set("turn_model_call_cap", 3)
    a = agent(model=FakeModel(plan=[("tool", "spin", {})] * 20), tools=[spin])
    with pytest.raises(tk.LoopBreak):
        a("go")
    (ev,) = kinds(kit, "loop_break")
    assert {"turn_id", "model_calls", "cap", "agents_involved"} <= set(ev["detail"]) and ev["detail"][
        "model_calls"
    ] == 4


def test_context_window_trims(kit):
    tk.flags.set("context_window", True)
    tk.flags.set("window_messages", 4)
    a = agent()
    for i in range(5):
        a(f"turn {i}")
    evs = kinds(kit, "window_applied")
    assert evs and {"agent", "window_size", "messages_before", "messages_after", "dropped"} <= set(evs[0]["detail"])
    assert len(a.messages) <= 4 + 1
    tk.flags.set("context_window", False)


def test_caching_evidence_and_ledger(kit):
    sysmsg = "s" * 4000  # ~1000 est tokens
    usage = [
        {"inputTokens": 50, "outputTokens": 10, "cacheWriteInputTokens": 1000, "totalTokens": 1060},
        {"inputTokens": 50, "outputTokens": 10, "cacheReadInputTokens": 1000, "totalTokens": 1060},
    ]
    m = FakeModel("fake-strong", usage=usage)
    tk.flags.set("prompt_caching", True)
    a = agent(model=m, system_prompt=sysmsg)
    a("one")
    a("two")
    (ev,) = kinds(kit, "cache_enabled")
    assert {
        "agent",
        "model_id",
        "mechanism",
        "system_prompt_tokens_est",
        "tools_tokens_est",
        "min_prefix_tokens",
        "below_min",
    } <= set(ev["detail"])
    fi = kit.store.query("SELECT * FROM v_feature_impact WHERE feature = 'prompt_caching'")[0]
    # read saving 1000*(3-0.3)=2700 ; write premium 1000*(3.75-3)=750 (per 1e6) -> net 1950/1e6
    assert fi["gross_read_saving_usd"] == pytest.approx(2700e-6) and fi["write_premium_usd"] == pytest.approx(750e-6)
    assert fi["net_saving_usd"] == pytest.approx(1950e-6)
    led = kit.store.query("SELECT * FROM v_savings_ledger WHERE feature = 'prompt_caching'")[0]
    assert led["basis"] == "measured" and led["usd_saved"] == pytest.approx(1950e-6)


def test_routing_counterfactual_estimated(kit):
    tk.flags.set("model_routing", True)
    m = FakeModel("fake-strong", usage={"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100})
    agent("research", m)("x")
    led = kit.store.query("SELECT * FROM v_savings_ledger WHERE feature = 'model_routing'")[0]
    # strong: (1000*3+100*15)/1e6 = 0.0045 ; fast: (1000*0.3+100*1.5)/1e6 = 0.00045 -> 0.00405
    assert led["basis"] == "estimated" and led["usd_saved"] == pytest.approx(0.00405)
    totals = tk.report()["savings_totals"]
    assert totals["estimated_usd"] == pytest.approx(0.00405) and totals["measured_usd"] is None


def test_output_cap_hits_and_flag_off_has_no_events(kit):
    m = FakeModel("fake-fast", stop_reason="max_tokens")
    tk.flags.set("output_caps", True)
    with pytest.raises(MaxTokensReachedException):  # Strands raises when the model stops at max_tokens
        agent("research", m)("x")
    fi = kit.store.query("SELECT * FROM v_feature_impact WHERE feature = 'output_caps'")[0]
    assert fi["cap_applications"] == 1 and fi["cap_hits"] == 1
    for kind in ("tool_truncate", "window_applied", "budget_block", "loop_break", "cache_enabled"):
        assert kinds(kit, kind) == []


def test_failure_isolation(kit, monkeypatch):
    monkeypatch.setattr(kit.store, "insert_usage", lambda row: (_ for _ in ()).throw(RuntimeError("db down")))
    assert "done" in str(agent()("hi"))
    assert kinds(kit, "meter_error")[0]["detail"]["hook"] == "meter.after_invocation"


def test_start_idempotent_and_stop_restores(tmp_path):
    original = Agent.__init__
    first = tk.start("a", prices_path=str(tmp_path / "p.yaml"), prices_refresh="never")
    assert tk.start("b") is first and Agent.__init__ is not original
    tk.stop()
    assert Agent.__init__ is original


def test_start_offline_uses_seed_quickly(tmp_path):
    def boom(*a, **k):
        raise OSError("offline")

    import tokenomics_kit.pricing_refresh as pr

    orig = pr.fetch
    pr.fetch = boom
    try:
        t0 = time.perf_counter()
        tk.start("x", prices_path=str(tmp_path / "p.yaml"))
        assert time.perf_counter() - t0 < 6
        assert tk.snapshot()["price_status"]["status"] == "seed"
    finally:
        pr.fetch = orig
        tk.stop()
