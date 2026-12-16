"""Portability proof: a plain Strands agent plus ONE tokenomics line. Runs offline with a stub model."""

import os
from collections.abc import AsyncIterator

import tokenomics_kit as tk
from strands import Agent
from strands.models import Model


class StubModel(Model):
    """Offline stand-in for a real model (set ANTHROPIC_API_KEY to use the real one instead)."""

    def __init__(self) -> None:
        self.config = {"model_id": "fake-strong", "max_tokens": 200}

    def update_config(self, **kw) -> None:
        self.config.update(kw)

    def get_config(self) -> dict:
        return self.config

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kw) -> AsyncIterator[dict]:
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockStart": {"start": {}}}
        yield {"contentBlockDelta": {"delta": {"text": "Hello from the stub."}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "end_turn"}}
        yield {
            "metadata": {
                "usage": {"inputTokens": 120, "outputTokens": 8, "totalTokens": 128},
                "metrics": {"latencyMs": 1},
            }
        }

    async def structured_output(self, *a, **k):
        if False:
            yield


tk.start("demo")  # <- the one line

model = StubModel()
if os.getenv("ANTHROPIC_API_KEY"):
    from strands.models.anthropic import AnthropicModel

    model = AnthropicModel(
        client_args={"api_key": os.environ["ANTHROPIC_API_KEY"]}, model_id="claude-haiku-5-5", max_tokens=200
    )

agent = Agent(model=model, name="demo-agent", callback_handler=None)
print(agent("Say hello."))
print(tk.report()["summary"])
