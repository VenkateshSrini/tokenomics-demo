"""One agent builder and one agent-as-tool wrapper factory (workers are data, not copies of code)."""

from __future__ import annotations

from collections.abc import Callable

from strands import Agent, tool

from ..models import make_model, tiers
from .specs import AgentSpec


def build_agent(spec: AgentSpec) -> Agent:
    """Create a Strands agent from its spec."""
    model = make_model(tiers()[spec.tier], spec.max_tokens)
    return Agent(model=model, system_prompt=spec.system_prompt, tools=spec.tools, name=spec.name, callback_handler=None)


def agent_tool(spec: AgentSpec) -> Callable[..., str]:
    """Expose ``spec`` as a tool; every call runs a fresh, stateless agent."""

    @tool(name=spec.tool_name, description=spec.tool_description)
    def run_worker(task: str) -> str:
        return str(build_agent(spec)(task))

    return run_worker
