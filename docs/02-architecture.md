# 02 Architecture

```mermaid
flowchart LR
  UI[Gradio UI<br/>app/ui.py]:::app --> SVC[ResearchService<br/>app/service.py]:::app
  AC[AgentCore entry<br/>agentcore_entry.py]:::app --> SVC
  SVC --> ORCH[Orchestrator + 3 worker agents<br/>app/agents]:::app
  ORCH --> MODEL[Anthropic / Bedrock / FakeLLM<br/>app/models.py]:::ext
  INJ[injector.py<br/>patches Agent]:::lib -.hooks.-> ORCH
  INJ --> METER[meter.py]:::lib
  INJ --> PAT[patterns.py]:::lib
  INJ --> GOV[governance.py]:::lib
  METER --> STORE[(store.py DuckDB)]:::store
  PRICE[pricing.py + pricing_refresh.py]:::lib --> METER
  STORE --> REP[report.py]:::lib --> TAB[ui/gradio_tab.py]:::lib --> UI
  classDef app fill:#dbeafe,stroke:#1d4ed8;
  classDef lib fill:#dcfce7,stroke:#15803d;
  classDef ext fill:#fef3c7,stroke:#b45309;
  classDef store fill:#ede9fe,stroke:#6d28d9;
```
Legend: blue = app, green = library, amber = external model, purple = storage.

Dependency rule: `app → tokenomics_kit` only; the library never imports `app`.
