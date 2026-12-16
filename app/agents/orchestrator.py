"""The orchestrator: one per chat session, keeps its conversation history in memory."""

from __future__ import annotations

from dataclasses import replace

from strands import Agent

from .factory import agent_tool, build_agent
from .specs import ORCHESTRATOR, WORKERS


def build_orchestrator() -> Agent:
    """Orchestrator agent whose tools are the three workers (agents-as-tools)."""
    return build_agent(replace(ORCHESTRATOR, tools=[agent_tool(w) for w in WORKERS]))
