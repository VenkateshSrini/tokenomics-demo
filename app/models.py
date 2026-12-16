"""The single model factory: provider switch (Anthropic / Bedrock / fake) and tier registration."""

from __future__ import annotations

from typing import Any

from . import config


def make_model(model_id: str, max_tokens: int) -> Any:
    """Build a Strands model for ``model_id`` according to LLM_PROVIDER (or FAKE_LLM)."""
    cfg = config.get()
    if cfg.fake_llm:
        from .fake_llm import FakeLLM

        return FakeLLM(model_id, max_tokens)
    if cfg.llm_provider == "anthropic":
        from strands.models.anthropic import AnthropicModel

        return AnthropicModel(client_args={"api_key": cfg.anthropic_api_key}, model_id=model_id, max_tokens=max_tokens)
    import boto3
    from strands.models import BedrockModel

    session = boto3.Session(profile_name=cfg.aws_profile) if cfg.aws_profile else None
    extra: dict[str, Any] = {"api_key": cfg.aws_bearer_token} if cfg.aws_bearer_token else {}
    return BedrockModel(
        model_id=model_id, region_name=cfg.aws_region, boto_session=session, max_tokens=max_tokens, **extra
    )


def tiers() -> dict[str, str]:
    """Tier -> model id, registered with tokenomics at start-up."""
    cfg = config.get()
    return {"strong": cfg.orchestrator_model, "fast": cfg.worker_model}
