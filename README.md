# Tokenomics demo

Multi-agent product-research app + plug-and-play `tokenomics_kit` library (Strands Agents, Anthropic or Bedrock).

## Quickstart (uv)

> **Run every command from the `tokenomics-demo` folder** (the one containing `pyproject.toml` and `libs/`).
> If you're not there, navigate to it first (e.g. `cd path/to/strands-tokennomics/tokenomics-demo`).
> Otherwise you'll get `Distribution not found at: .../libs/tokenomics_kit`.

```bash
uv venv --python 3.15 && uv pip install -e "libs/tokenomics_kit[ui,dotenv]" -e .
cp .env.example .env          # fill ANTHROPIC_API_KEY, or the Bedrock variables
# LLM_PROVIDER=anthropic | bedrock ; FAKE_LLM=true runs offline with no keys
uv run python -m app.main_local   # http://127.0.0.1:7860
```
Tests: `uv run pytest -q` · Lint: `uv run ruff check .`

Docs: [docs/](docs/) — concept, architecture, sequences, data model, files, patterns, deployment, playbook, library guide, [CHECKLIST](docs/CHECKLIST.md), [API verification](docs/API_VERIFICATION.md).
