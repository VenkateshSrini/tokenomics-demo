"""App test fixtures: fake LLM, isolated outputs and price cache, tokenomics started per test."""

import pytest
import tokenomics_kit as tk

from app import config


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    for key in ("ANTHROPIC_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "AWS_PROFILE", "ORCHESTRATOR_MODEL", "WORKER_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FAKE_LLM", "true")
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setattr("app.config.load_dotenv", lambda *a, **k: False)
    config.reset()
    yield
    config.reset()


@pytest.fixture
def kit(tmp_path):
    from app import models

    handle = tk.start("test", prices_path=str(tmp_path / "prices.yaml"), prices_refresh="never", tiers=models.tiers())
    yield handle
    tk.stop()
