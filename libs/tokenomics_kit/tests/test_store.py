"""Store: views on empty DB, hand-computed aggregates, no files written."""

import os

import pytest
from tokenomics_kit.store import Store
from tokenomics_kit.store_sql import VIEWS


def row(**kw):
    base = dict(
        session_id="s1",
        turn_id="t1",
        provider="anthropic",
        priced=True,
        status="ok",
        model_calls=1,
        tool_calls=0,
        latency_ms=100,
        flags_json="{}",
        cost_no_cache_usd=None,
    )
    return {**base, **kw}


def test_views_on_empty_db():
    s = Store()
    for name in VIEWS:
        assert isinstance(s.query(f"SELECT * FROM {name}"), list)
    s.close()


@pytest.fixture
def store():
    s = Store()
    s.insert_usage(
        row(
            invocation_id="i1",
            depth=0,
            agent_name="orchestrator",
            input_tokens=100,
            output_tokens=20,
            total_tokens=120,
            model_calls=2,
            tool_calls=2,
            latency_ms=500,
            cost_usd=0.01,
            cost_no_cache_usd=0.01,
        )
    )
    s.insert_usage(
        row(
            invocation_id="i2",
            parent_invocation_id="i1",
            depth=1,
            agent_name="research",
            input_tokens=50,
            output_tokens=10,
            total_tokens=60,
            cost_usd=0.002,
            cost_no_cache_usd=0.002,
        )
    )
    s.insert_usage(
        row(
            invocation_id="i3",
            parent_invocation_id="i1",
            depth=1,
            agent_name="research",
            input_tokens=30,
            output_tokens=5,
            total_tokens=35,
            cost_usd=0.001,
            cost_no_cache_usd=0.001,
        )
    )
    yield s
    s.close()


def test_v_turns(store):
    t = store.query("SELECT * FROM v_turns")[0]
    assert (t["input_tokens"], t["output_tokens"], t["model_calls"], t["latency_ms"]) == (180, 35, 4, 500)
    assert t["cost_usd"] == pytest.approx(0.013) and t["top_agent"] == "orchestrator"
    assert t["cache_hit_ratio"] is None  # cache fields NULL -> unknown, never zero


def test_v_session_summary(store):
    s = [r for r in store.query("SELECT * FROM v_session_summary") if r["session_id"] == "s1"][0]
    assert s["turns"] == 1 and s["total_tokens"] == 215
    assert s["output_per_usd"] == pytest.approx(35 / 0.013)
    assert s["context_load"] == pytest.approx(180 / 35)
    assert s["cache_hit_ratio"] is None


def test_v_agent_summary_share(store):
    rows = {r["agent_name"]: r for r in store.query("SELECT * FROM v_agent_summary WHERE session_id = 's1'")}
    assert rows["research"]["invocations"] == 2
    assert rows["research"]["cost_share"] == pytest.approx(0.003 / 0.013)


def test_cache_hit_ratio_when_reported():
    s = Store()
    s.insert_usage(
        row(
            invocation_id="i",
            depth=0,
            agent_name="a",
            input_tokens=100,
            output_tokens=10,
            cache_read_tokens=300,
            cache_write_tokens=0,
            total_tokens=410,
            cost_usd=0.0,
            cost_no_cache_usd=0.0,
        )
    )
    assert s.query("SELECT cache_hit_ratio FROM v_session_summary WHERE session_id='s1'")[0][
        "cache_hit_ratio"
    ] == pytest.approx(0.75)
    s.close()


def test_unpriced_cost_is_null():
    s = Store()
    s.insert_usage(
        row(invocation_id="i", depth=0, agent_name="a", input_tokens=1, output_tokens=1, total_tokens=2, priced=False)
    )
    assert s.query("SELECT cost_usd, has_unpriced FROM v_turns")[0] == {"cost_usd": None, "has_unpriced": True}
    s.close()


def test_no_files_created(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = set(os.listdir(tmp_path))
    s = Store()
    s.insert_control("s", "a", "flag_change", {"x": 1})
    s.close()
    assert set(os.listdir(tmp_path)) == before
