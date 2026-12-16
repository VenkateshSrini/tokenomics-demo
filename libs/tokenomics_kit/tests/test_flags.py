"""Flags: defaults, presets, change events."""

import pytest
from tokenomics_kit.flags import FLAGS, FlagSet
from tokenomics_kit.store import Store

OPT = ["prompt_caching", "tool_result_cap", "context_window", "model_routing", "output_caps"]
GOV = ["budget_enforcement", "loop_breaker"]


def test_defaults_match_registry():
    f = FlagSet()
    assert f.get("metering") is True
    assert all(f.get(n) is False for n in OPT + GOV)
    assert len(FLAGS) == 8


def test_presets():
    f = FlagSet()
    f.preset("optimized")
    assert all(f.get(n) for n in OPT + GOV) and f.get("metering")
    f.preset("baseline")
    assert not any(f.get(n) for n in OPT + GOV) and f.get("metering")
    with pytest.raises(ValueError):
        f.preset("nope")


def test_change_writes_one_control_row():
    store = Store()
    f = FlagSet(recorder=lambda kind, d: store.insert_control(None, None, kind, d))
    f.set("tool_result_cap", True)
    f.set("tool_result_cap", True)  # no change -> no event
    rows = store.query("SELECT kind, detail_json FROM control_events")
    assert len(rows) == 1 and rows[0]["kind"] == "flag_change"
    store.close()


def test_validation():
    f = FlagSet()
    with pytest.raises(KeyError):
        f.set("nope", True)
    with pytest.raises(TypeError):
        f.set("metering", "yes")
    f.set("session_usd_cap", "0.25")
    assert f.get("session_usd_cap") == 0.25
