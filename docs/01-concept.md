# 01 Concept

A deliberately **naive** multi-agent product-research app (orchestrator + research / analyst / writer agents) becomes cost-aware by adding **one line**: `tk.start(...)`.

The library (`tokenomics_kit`) has zero imports from the app. It patches `strands.Agent` and injects hooks that provide:

| Layer | What it does |
|---|---|
| Metering | tokens, cache read/write, cost per invocation and per model call → DuckDB |
| Savings flags (8) | cache, tool-result cap, window, routing, output cap, budget, loop breaker, feature events |
| Governance | `BudgetExceeded`, `LoopBreak` (the only exceptions allowed to escape) |
| UI | Gradio "Tokenomics" tab, honest numbers (`n/a` when a provider reports nothing) |

Honesty rules: prices come only from `pricing.py`; savings are estimates labelled as such; synthetic (FAKE_LLM) data is bannered.
