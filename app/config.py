"""App configuration from environment variables, with friendly validation (never prints secret values)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Suggested defaults - verify the ids in your console / `aws bedrock list-inference-profiles --region <r>`.
DEFAULT_MODELS = {
    "anthropic": ("claude-sonnet-5-5", "claude-haiku-5-5"),
    "bedrock": ("global.anthropic.claude-sonnet-5-5", "global.anthropic.claude-haiku-5-5"),
    "fake": ("fake-strong", "fake-fast"),
}


class ConfigError(RuntimeError):
    """Raised at startup with a message naming the missing variable (not its value)."""


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class AppConfig:
    """Settings for the app (see .env.example)."""

    llm_provider: str = "anthropic"
    anthropic_api_key: str = field(default="", repr=False)
    aws_region: str = "us-east-1"
    aws_profile: str = ""
    aws_bearer_token: str = field(default="", repr=False)
    orchestrator_model: str = ""
    worker_model: str = ""
    search_max_results: int = 6
    output_dir: str = "./outputs"
    wipe_outputs_on_exit: bool = False
    fake_llm: bool = False

    @property
    def provider_label(self) -> str:
        """Provider name for display."""
        return "fake" if self.fake_llm else self.llm_provider


def load(env_file: str | None = None) -> AppConfig:
    """Read ``.env`` (without overriding real env vars) and build a validated AppConfig."""
    load_dotenv(env_file, override=False)
    provider = os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()
    if provider not in ("anthropic", "bedrock"):
        raise ConfigError("LLM_PROVIDER must be 'anthropic' or 'bedrock'")
    fake = _flag("FAKE_LLM")
    key = "fake" if fake else provider
    strong, fast = DEFAULT_MODELS[key]
    cfg = AppConfig(
        llm_provider=provider,
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        aws_region=os.environ.get("AWS_REGION", "us-east-1"),
        aws_profile=os.environ.get("AWS_PROFILE", ""),
        aws_bearer_token=os.environ.get("AWS_BEARER_TOKEN_BEDROCK", ""),
        orchestrator_model=strong if fake else (os.environ.get("ORCHESTRATOR_MODEL") or strong),
        worker_model=fast if fake else (os.environ.get("WORKER_MODEL") or fast),
        search_max_results=int(os.environ.get("SEARCH_MAX_RESULTS", "6")),
        output_dir=os.environ.get("OUTPUT_DIR", "./outputs"),
        wipe_outputs_on_exit=_flag("WIPE_OUTPUTS_ON_EXIT"),
        fake_llm=fake,
    )
    if fake:
        return cfg
    if provider == "anthropic" and not cfg.anthropic_api_key:
        raise ConfigError("ANTHROPIC_API_KEY is not set (add it to .env, or set FAKE_LLM=true for a keyless demo)")
    if provider == "bedrock" and not (cfg.aws_bearer_token or _aws_credentials(cfg.aws_profile)):
        raise ConfigError("no AWS credentials: set AWS_BEARER_TOKEN_BEDROCK, AWS_PROFILE or AWS_ACCESS_KEY_ID in .env")
    return cfg


def _aws_credentials(profile: str) -> bool:
    """True if boto3's default chain (env keys, profile, container/instance role) can find credentials."""
    import boto3

    try:
        return boto3.Session(profile_name=profile or None).get_credentials() is not None
    except Exception:
        return False


_cfg: AppConfig | None = None


def get() -> AppConfig:
    """Process-wide config (loaded once)."""
    global _cfg
    if _cfg is None:
        _cfg = load()
    return _cfg


def reset() -> None:
    """Forget the cached config (used by tests)."""
    global _cfg
    _cfg = None
