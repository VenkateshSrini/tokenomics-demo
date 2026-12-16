"""AgentCore Runtime entry: same tokenomics start, same service; payload {"action", "prompt"}."""

from __future__ import annotations

import json
import os
from typing import Any

# Container defaults; an explicit environment value always wins.
os.environ.setdefault("LLM_PROVIDER", "bedrock")
os.environ.setdefault("TOKENOMICS_LOG_EVENTS", "true")

import tokenomics_kit as tk
from bedrock_agentcore.runtime import BedrockAgentCoreApp

from . import config, models
from .service import ResearchService

app = BedrockAgentCoreApp()
_service: ResearchService | None = None


def _ensure_started() -> ResearchService:
    """Start tokenomics and the service once (lazily, so importing this module has no side effects)."""
    global _service
    if _service is None:
        config.get()
        tk.start(app_name="product-research", tiers=models.tiers())
        tk.flags.preset(os.environ.get("TOKENOMICS_PRESET", "optimized"))
        _service = ResearchService()
    return _service


def _jsonable(data: Any) -> Any:
    """Round-trip through JSON (datetimes become strings) so the runtime returns real JSON, not a Python repr."""
    return json.loads(json.dumps(data, default=str))


def handle(payload: dict[str, Any], session_id: str, service: ResearchService) -> dict[str, Any]:
    """Dispatch one request: chat (default), tokenomics or reset."""
    action = payload.get("action", "chat")
    if action == "chat":
        return _jsonable(service.chat(session_id, str(payload.get("prompt", ""))))
    if action == "tokenomics":  # this runtime session's process only: sessions are isolated per runtime session
        return _jsonable({"report": tk.report(session_id), "snapshot": tk.snapshot()})
    if action == "reset":
        service.reset(session_id)
        return {"status": "reset", "session_id": session_id}
    return {"error": f"unknown action: {action}"}


@app.entrypoint
def invoke(payload: dict[str, Any], context: Any) -> dict[str, Any]:
    """AgentCore handler. Session id = runtime session id, falling back to payload['session_id']."""
    session_id = getattr(context, "session_id", None) or payload.get("session_id", "default")
    return handle(payload, session_id, _ensure_started())


if __name__ == "__main__":
    _ensure_started()
    app.run()  # port 8080, POST /invocations, GET /ping
