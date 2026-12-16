"""Shared fixtures: no TOKENOMICS_* env leakage, fixture access."""

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    import os

    for key in list(os.environ):
        if key.startswith("TOKENOMICS_"):
            monkeypatch.delenv(key)


@pytest.fixture
def pricing_page() -> str:
    return (FIXTURES / "pricing_page.md").read_text(encoding="utf-8")
