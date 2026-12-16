"""Pricing: resolution and arithmetic with made-up test prices."""

import pytest
from tokenomics_kit import pricing
from tokenomics_kit.pricing import PriceTable

# Made-up prices, defined here only.
TABLE = PriceTable(
    models=[
        {
            "match": "m-big",
            "providers": ["any"],
            "input": 10.0,
            "output": 50.0,
            "cache_write_5m": 12.5,
            "cache_write_1h": 20.0,
            "cache_read": 1.0,
        },
        {
            "match": "m-big-mini",
            "providers": ["anthropic"],
            "input": 1.0,
            "output": 5.0,
            "cache_write_5m": 1.25,
            "cache_write_1h": 2.0,
            "cache_read": 0.1,
        },
        {
            "match": "m-tiered",
            "providers": ["any"],
            "input": 1.0,
            "output": 2.0,
            "cache_write_5m": 1.5,
            "cache_write_1h": 2.0,
            "cache_read": 0.1,
            "long_prompt": {
                "over_tokens": 100000,
                "input": 5.0,
                "output": 10.0,
                "cache_write_5m": 7.5,
                "cache_write_1h": 10.0,
                "cache_read": 0.5,
            },
        },
    ],
    bedrock={"global_multiplier": 1.0, "regional_multiplier": 1.1},
)


@pytest.fixture(autouse=True)
def table():
    pricing.set_table(TABLE)
    yield
    pricing.set_table(PriceTable())


def test_longest_match_and_provider():
    assert pricing.resolve("x-m-big-mini-1", "anthropic")["match"] == "m-big-mini"
    assert pricing.resolve("x-m-big-mini-1", "bedrock")["match"] == "m-big"  # mini not listed for bedrock
    assert pricing.resolve("unknown", "anthropic") is None


def test_unpriced_returns_none():
    assert pricing.cost(None, 1, 1, None, None) == (None, None, False)


def test_arithmetic_by_hand():
    price = pricing.resolve("m-big", "anthropic")
    # 1000*10 + 500*50 + 2000*1 + 300*12.5 = 10000+25000+2000+3750 = 40750 -> $0.04075
    c, nc, approx = pricing.cost(price, 1000, 500, 2000, 300)
    assert c == pytest.approx(0.04075)
    # no cache: (1000+2000+300)*10 + 500*50 = 33000+25000 = 58000 -> $0.058
    assert nc == pytest.approx(0.058)
    assert approx is False


def test_cache_breakdown_net_equals_difference():
    price = pricing.resolve("m-big", "anthropic")
    gross, prem = pricing.cache_breakdown(price, 1000, 2000, 300)
    assert gross == pytest.approx(2000 * 9 / 1e6) and prem == pytest.approx(300 * 2.5 / 1e6)
    c, nc, _ = pricing.cost(price, 1000, 500, 2000, 300)
    assert nc - c == pytest.approx(gross - prem)


def test_regional_multiplier():
    pricing.set_table(TABLE, regional=True)
    price = pricing.resolve("m-big", "bedrock")
    assert pricing.cost(price, 1_000_000, 0, None, None, provider="bedrock")[0] == pytest.approx(11.0)
    assert pricing.cost(price, 1_000_000, 0, None, None, provider="anthropic")[0] == pytest.approx(10.0)


def test_tier_selection_and_approx():
    price = pricing.resolve("m-tiered", "anthropic")
    base, _, approx_a = pricing.cost(price, 50_000, 0, None, None, model_calls=1)
    assert base == pytest.approx(0.05) and approx_a is False
    long, _, approx_b = pricing.cost(price, 150_000, 0, None, None, model_calls=1)
    assert long == pytest.approx(0.75) and approx_b is False
    _, _, approx_c = pricing.cost(price, 300_000, 0, None, None, model_calls=4)  # avg 75k: ambiguous
    assert approx_c is True
