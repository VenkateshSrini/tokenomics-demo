"""Agent specifications (data only). Naive on purpose: every agent uses the strong tier and a large max_tokens."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import prompts
from ..tools.files import write_md_file
from ..tools.search import ddg_search


@dataclass(frozen=True)
class AgentSpec:
    """Everything that distinguishes one agent from another."""

    name: str
    system_prompt: str
    tools: list[Any] = field(default_factory=list)
    tier: str = "strong"
    max_tokens: int = 4096
    tool_name: str = ""
    tool_description: str = ""


RESEARCH = AgentSpec(
    "research",
    prompts.RESEARCH_PROMPT,
    [ddg_search],
    tool_name="research_product",
    tool_description=(
        "Search the web for a product and return raw notes with source URLs. "
        "Input: one task sentence naming the product."
    ),
)
ANALYST = AgentSpec(
    "analyst",
    prompts.ANALYST_PROMPT,
    tool_name="analyze_findings",
    tool_description=(
        "Turn raw research notes into a structured brief. Input: the complete raw notes plus what to produce."
    ),
)
WRITER = AgentSpec(
    "writer",
    prompts.WRITER_PROMPT,
    [write_md_file],
    max_tokens=8192,
    tool_name="write_markdown_report",
    tool_description=(
        "Save markdown content to a .md file. Only for explicit save/export requests. Input: the content to save."
    ),
)
ORCHESTRATOR = AgentSpec("orchestrator", prompts.ORCHESTRATOR_PROMPT)
WORKERS = [RESEARCH, ANALYST, WRITER]
