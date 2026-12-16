"""Price refresh: TTL logic, failure handling, parser against the real page fixture."""

import os
from datetime import UTC, datetime, timedelta

import pytest
import yaml
from tokenomics_kit import config, pricing
from tokenomics_kit import pricing_refresh as pr

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


class Fetcher:
    def __init__(self, text="", exc=None):
        self.text, self.exc, self.calls = text, exc, 0

    def __call__(self, url, timeout):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.text


@pytest.fixture
def cfg(tmp_path):
    return config.load({"prices_path": str(tmp_path / "sub" / "prices.yaml")})


def events():
    log = []
    return log, lambda kind, detail: log.append((kind, detail))


def test_no_cache_fetches_and_writes_atomically(cfg, pricing_page):
    f, (log, rec) = Fetcher(pricing_page), events()
    table = pr.ensure_fresh(cfg, now=NOW, fetcher=f, recorder=rec)
    data = yaml.safe_load(open(cfg.prices_path, encoding="utf-8"))
    assert f.calls == 1 and table.status == "fresh" and data["origin"] == "refreshed"
    assert data["expires_at"] == "2026-12-22T12:00:00Z"
    assert [k for k, _ in log] == ["prices_refreshed"]
    assert not [p for p in os.listdir(os.path.dirname(cfg.prices_path)) if p.endswith(".tmp")]
    assert any(m["match"] == "fake-strong" for m in data["models"])  # synthetic entries preserved


def test_cache_younger_than_ttl_no_fetch(cfg, pricing_page):
    pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(pricing_page))
    f = Fetcher(pricing_page)
    table = pr.ensure_fresh(cfg, now=NOW + timedelta(days=1), fetcher=f)
    assert f.calls == 0 and table.status == "fresh"


def test_cache_older_than_ttl_fetches(cfg, pricing_page):
    pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(pricing_page))
    f = Fetcher(pricing_page)
    pr.ensure_fresh(cfg, now=NOW + timedelta(days=2, minutes=1), fetcher=f)
    assert f.calls == 1


def test_ttl_from_dotenv(tmp_path, monkeypatch, pricing_page):
    env = tmp_path / ".env"
    monkeypatch.chdir(tmp_path)
    assert config.load().prices_ttl_days == 2.0  # default
    env.write_text("TOKENOMICS_PRICES_TTL_DAYS=0.5\n")
    monkeypatch.delenv("TOKENOMICS_PRICES_TTL_DAYS", raising=False)
    assert config.load_dotenv(str(env))
    cfg = config.load({"prices_path": str(tmp_path / "p.yaml")})
    assert cfg.prices_ttl_days == 0.5
    pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(pricing_page))
    f = Fetcher(pricing_page)
    pr.ensure_fresh(cfg, now=NOW + timedelta(hours=13), fetcher=f)
    assert f.calls == 1
    monkeypatch.setenv("TOKENOMICS_PRICES_TTL_DAYS", "0")
    cfg0 = config.load({"prices_path": cfg.prices_path})
    f0 = Fetcher(pricing_page)
    pr.ensure_fresh(cfg0, now=NOW + timedelta(hours=13), fetcher=f0)
    pr.ensure_fresh(cfg0, now=NOW + timedelta(hours=13), fetcher=f0)
    assert f0.calls == 2  # ttl 0 -> refresh on every start


def test_fetch_failure_keeps_seed_then_cache(cfg, pricing_page):
    log, rec = events()
    table = pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(exc=TimeoutError("slow")), recorder=rec)
    assert table.status == "seed" and table.origin == "seed" and log[0][0] == "prices_refresh_failed"
    assert not os.path.exists(cfg.prices_path)
    pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(pricing_page))
    table = pr.ensure_fresh(cfg, now=NOW + timedelta(days=5), fetcher=Fetcher(exc=OSError("down")))
    assert table.status == "expired_stale" and table.origin == "refreshed"


def test_garbage_rejected_previous_kept(cfg):
    log, rec = events()
    table = pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher("<html>nope</html>"), recorder=rec)
    assert table.status == "seed" and log[0][0] == "prices_refresh_failed"


def test_refresh_never_makes_no_fetch(tmp_path, pricing_page):
    cfg = config.load({"prices_path": str(tmp_path / "p.yaml"), "prices_refresh": "never"})
    f = Fetcher(pricing_page)
    table = pr.ensure_fresh(cfg, now=NOW, fetcher=f)
    assert f.calls == 0 and table.status == "seed"


def test_parser_reproduces_seed(pricing_page):
    parsed = {m["match"]: m for m in pr.parse(pricing_page)}
    seed = {m["match"]: m for m in pr.load_seed()["models"]}
    for key in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"):
        for rate in ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read"):
            assert parsed[key][rate] == seed[key][rate], (key, rate)
    assert parsed["claude-haiku-5-5"]["long_prompt"] == seed["claude-haiku-5-5"]["long_prompt"]


def test_unwritable_dir_uses_memory(tmp_path, pricing_page):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    cfg = config.load({"prices_path": str(blocker / "sub" / "p.yaml")})
    table = pr.ensure_fresh(cfg, now=NOW, fetcher=Fetcher(pricing_page))
    assert table.status == "fresh" and table.origin == "refreshed"


def test_validate_rules(pricing_page):
    prev = pr.load_seed()["models"]
    good = pr.parse(pricing_page)
    assert pr.validate(good, prev)[0]
    assert not pr.validate(good[:2], prev)[0]
    bad = [dict(m) for m in good]
    bad[0]["cache_read"] = bad[0]["input"]
    assert not pr.validate(bad, prev)[0]
    moved = [dict(m) for m in good]
    moved[0]["input"], moved[0]["output"], moved[0]["cache_write_5m"] = 40.0, 200.0, 50.0
    ok, _, warnings = pr.validate(moved, prev)
    assert ok and warnings


def test_seed_loads_into_pricing():
    pricing.set_table(pr._to_table(pr.load_seed(), "seed"))
    assert pricing.resolve("global.anthropic.claude-sonnet-5-5", "bedrock")["input"] == 2.0
    pricing.set_table(pricing.PriceTable())
