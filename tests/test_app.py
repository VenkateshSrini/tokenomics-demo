"""App behaviour with the fake LLM (no network, no keys)."""

from pathlib import Path

from app import config
from app.service import ResearchService
from app.tools.files import write_md_file


def tool_order(service: ResearchService, sid: str) -> list[str]:
    agent, _ = service._get(sid)
    return [b["toolUse"]["name"] for m in agent.messages for b in m["content"] if "toolUse" in b]


def test_delegation_order_and_writer_not_called(kit):
    svc = ResearchService()
    result = svc.chat("s1", "Research the Sony WH-1000XM5 headphones")
    assert result["error"] is None and "Product brief" in result["answer"]
    assert tool_order(svc, "s1") == ["research_product", "analyze_findings"]
    agents = [r["agent_name"] for r in kit.store.query("SELECT agent_name FROM usage_events ORDER BY ts")]
    assert "writer" not in agents and {"orchestrator", "research", "analyst"} <= set(agents)
    assert result["turn"]["model_calls"] >= 6


def test_writer_called_when_asked_to_save(kit, tmp_path):
    svc = ResearchService()
    svc.chat("s1", "Research a standing desk and save it to a markdown file")
    assert tool_order(svc, "s1")[-1] == "write_markdown_report"
    assert list((tmp_path / "outputs").glob("*.md"))


def test_write_md_file_blocks_traversal(tmp_path):
    out = write_md_file("../../etc/passwd", "x")
    outdir = Path(config.get().output_dir).resolve()
    assert Path(out).resolve().parent == outdir and Path(out).suffix == ".md"
    assert not Path("/etc/passwd.md").exists()
    second = write_md_file("../../etc/passwd", "y")
    assert second != out  # never overwrites


def test_session_isolation(kit):
    svc = ResearchService()
    svc.chat("a", "Research a robot vacuum")
    svc.chat("b", "Hello")
    a, _ = svc._get("a")
    b, _ = svc._get("b")
    assert a is not b
    assert a.messages[0]["content"][0]["text"] == "Research a robot vacuum"
    assert b.messages[0]["content"][0]["text"] == "Hello"
    assert "robot vacuum" not in str(b.messages)
    svc.reset("a")
    assert svc.sessions() == ["b"]


def test_works_without_tokenomics(monkeypatch):
    monkeypatch.setattr("app.service.tk", None)
    svc = ResearchService()
    result = svc.chat("s", "Research a desk")
    assert result["error"] is None and result["turn"] is None and result["answer"]
    assert svc.turn_detail("x") is None


def test_orchestrator_prompt_is_large_and_static():
    from app.prompts import ORCHESTRATOR_PROMPT

    assert 1500 <= len(ORCHESTRATOR_PROMPT) // 4 <= 2500
    assert "{" not in ORCHESTRATOR_PROMPT.replace("{{", "")  # no template placeholders / dynamic content
