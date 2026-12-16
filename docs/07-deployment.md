# 07 Deployment

**Local:** `uv sync`-style install, copy `.env.example` → `.env`, `uv run python -m app.main_local` → http://127.0.0.1:7860.

**AgentCore:** `deploy/publish.sh` (bash) or `deploy/publish.ps1` (PowerShell) — identical flags: `--name --region --repo --role-arn --tag --preset --provider --allow-anthropic-key --local-only --dry-run --yes`. Always try `--dry-run` first; no AWS writes happen without `--yes`/confirmation. Image: `deploy/Dockerfile` (python:3.12-slim, ARM64 for AgentCore, non-root, port 8080). IAM templates in `deploy/iam/` contain `__ACCOUNT_ID__`/`__REGION__` placeholders.

**Not verified here:** Docker build (daemon not running), live AWS calls (no credentials), shellcheck/PSScriptAnalyzer (not installable).
