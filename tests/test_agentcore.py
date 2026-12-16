"""AgentCore entry: payload dispatch (no AWS)."""

import json
import types

from app import agentcore_entry as entry
from app.service import ResearchService


def test_chat_tokenomics_reset(kit):
    svc = ResearchService()
    chat = entry.handle({"action": "chat", "prompt": "Research a desk"}, "rt-1", svc)
    assert chat["error"] is None and chat["turn"]["model_calls"] > 0
    data = entry.handle({"action": "tokenomics"}, "rt-1", svc)
    assert data["report"]["summary"]["turns"] == 1 and "v_turns" in data["snapshot"]
    json.dumps(data)  # strict JSON, no default=str: datetimes were already converted
    assert entry.handle({"action": "reset"}, "rt-1", svc)["status"] == "reset"
    assert "error" in entry.handle({"action": "nope"}, "rt-1", svc)


def test_session_from_context_then_payload(kit, monkeypatch):
    svc = ResearchService()
    monkeypatch.setattr(entry, "_service", svc)
    ctx = types.SimpleNamespace(session_id="from-context")
    out = entry.invoke({"action": "chat", "prompt": "Research a desk", "session_id": "ignored"}, ctx)
    assert out["error"] is None and svc.sessions() == ["from-context"]
    entry.invoke(
        {"action": "chat", "prompt": "Hello", "session_id": "from-payload"}, types.SimpleNamespace(session_id=None)
    )
    assert "from-payload" in svc.sessions()
