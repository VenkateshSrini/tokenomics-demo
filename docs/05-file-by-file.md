# 05 File by file

## Library `libs/tokenomics_kit/src/tokenomics_kit/`
| File | Purpose |
|---|---|
| `__init__.py` | public API: start, stop, session, flags, report, snapshot, last_turn, turn_detail, ab_compare, refresh_prices, BudgetExceeded, LoopBreak |
| `config.py` | frozen `Config`, env parsing, `.env` loading |
| `flags.py` | 8 bool flags, 5 numeric params, `FlagSet`, presets |
| `context.py` | contextvars: session, invocation stack, turn |
| `pricing.py` | `PriceTable`, cost maths (only place prices are multiplied) |
| `pricing_refresh.py` | fetch/parse/validate/cache the pricing page |
| `prices.seed.yaml` | seed prices with provenance |
| `store_sql.py` | DDL for tables and views |
| `store.py` | DuckDB `Store` (thread-safe) |
| `runtime.py` | `Tokenomics` handle, start/stop/get |
| `meter.py` | usage normalisation and priced rows |
| `governance.py` | budget + loop breaker hook |
| `patterns.py` | cache, tool cap, window, routing, output cap hook |
| `injector.py` | patches `Agent`, unwraps `EventLoopException` |
| `report.py` | report/snapshot/hints |
| `benchmark.py` | A/B compare |
| `ui/theme.py`, `ui/components.py` | CSS, HTML components |
| `ui/views_overview.py`, `views_features.py`, `views_controls.py` | tab pages |
| `ui/gradio_tab.py` | `render_tokenomics_tab` |
| `ui/__init__.py` | UI exports |

## App `app/`
`config.py` (env validation) · `models.py` (provider factory) · `fake_llm.py` (offline scripted model) · `prompts.py` · `tools/search.py`, `tools/files.py` · `agents/specs.py`, `factory.py`, `orchestrator.py` · `service.py` · `ui.py` · `main_local.py` · `agentcore_entry.py`.

## Other
`examples/minimal_app.py` (portability proof) · `deploy/Dockerfile`, `publish.sh`, `publish.ps1`, `iam/*.json` · `tests/` and `libs/tokenomics_kit/tests/` · `pyproject.toml`, `.env.example`, `.gitignore`, `.dockerignore`.
