# PROMPT PACK — Agent Tokenomics Demo (multi-agent app + plug-and-play tokenomics library)

> **How to use this file**
> 1. Give the model **Part A (Global Rules)** and **Part B (Shared Contract)** every time. They are the "memory" that keeps phases consistent.
> 2. Then paste **one phase** from Part C at a time (Phase 1 → Phase 8). Do not skip order. Do not paste two phases together to a cheap model.
> 3. After each phase, run that phase's **Acceptance checks** before starting the next.
> 4. If the model drifts, paste Part A's "Hard rules" again and the failing acceptance check.
>
> Everything below is written as instructions **to the code-generating model** ("you").

---

# PART A — GLOBAL RULES (always include)

## A1. Mission

Build a demo that **showcases agent tokenomics** (the discipline of *observing*, *optimizing* and *governing* the token cost of multi-agent AI apps), inspired by the AWS reference framework `awslabs/agent-tokenomics-framework` (three pillars: Optimization, Governance, Observability; dollarized analytics; feature flags; A/B benchmarks; limits enforced inside the agent loop via hooks, before the model call) and by the UI ideas of `splunk/token-meter` (live cost, output per dollar, context load, cache hit ratio, honest estimates, "missing evidence is unavailable, never zero").

The **domain** (product research) is deliberately boring and secondary. **Tokenomics is the star.** When you must choose where to spend effort, spend it on the tokenomics library, the Tokenomics tab and the docs.

## A2. The demo narrative (design everything to make this story work)

> "Here is a deliberately **naive** multi-agent app: every agent uses the strong model, nothing is cached, tool output is dumped into context raw, there is no budget. I add **one line** — `tokenomics_kit.start(...)` — to the entry point. Without touching any agent code, the library meters every agent, prices every call in dollars, and (when I flip switches in the UI) injects prompt caching, tool-result capping, context windowing, model routing, output caps, a per-session budget and a loop breaker. I then run an A/B benchmark and show the dollars saved."

Therefore:
- The **application code must stay naive and clean** (no tokenomics imports anywhere except the entry points and one optional `with tk.session(...)` line).
- The **library must do the injection itself**.

## A3. Fixed decisions (do NOT re-open or "improve")

| Topic | Decision |
|---|---|
| Language | Python 3.12 |
| Agent framework | **Strands Agents SDK** (`strands-agents`), agents-as-tools pattern for orchestration |
| LLM providers | `anthropic` (direct API key) **or** `bedrock` (AWS Bedrock). Switch by env var `LLM_PROVIDER`. One model factory only |
| Search | DuckDuckGo via the `ddgs` package (`from ddgs import DDGS`). No API key |
| UI | **Gradio** (≥5), two top-level tabs: **Research** and **Tokenomics** |
| Metrics store | **DuckDB, in-memory only** (`duckdb.connect(":memory:")`). Never a file on disk |
| Chat sessions | In-memory dict. Nothing persisted |
| Lifetime | When the process exits, **everything is wiped** (chat, DuckDB, flags). No `.duckdb`, `.db`, `.json` or `.sqlite` file may ever be created by the app or the library. **One deliberate exception:** the *price cache file* (see B6) — it holds public price data only, no session data, and is intentionally **not** wiped on exit (otherwise its 2-day expiry would be meaningless) |
| Output files | The Writer agent writes `.md` files to `./outputs/` only when the user asks. These are deliverables and are **kept** unless env `WIPE_OUTPUTS_ON_EXIT=true` |
| Principles | **KISS** and **DRY** (see A5) |
| Deployment target | Amazon Bedrock **AgentCore Runtime** (container, ARM64), via `publish.sh` and `publish.ps1` |
| Library | Separate installable package **`tokenomics-kit`**, import name **`tokenomics_kit`**, lives in `libs/tokenomics_kit/`. The app depends on it; **the library must not import anything from the app** |

## A4. Hard rules

1. **Never invent APIs.** Before using any Strands / Gradio / DuckDB / AgentCore API, verify it against the *installed* version (`pip show`, `python -c "import x; help(x)"`, `inspect.signature`). If something in this prompt differs from the installed reality, **follow reality** and record the difference in `docs/API_VERIFICATION.md` (table: *assumed*, *actual*, *how verified*).
2. **Never invent prices.** Real prices come only from the packaged seed (verified snapshot, B6) or from the refresher parsing the official pricing page. Unknown/unparseable values stay `null`; a missing price yields `cost_usd = NULL` and the UI shows `—` plus a visible banner "some models are unpriced". Never show `$0.00` for unknown. The only invented numbers allowed are the `synthetic: true` entries for `fake-*` model ids.
3. **Never use zero for unknown.** If a provider does not report a usage field (e.g. cache tokens), store `NULL`, not `0`. UI shows "n/a".
4. **No secrets in code, logs, docs or UI.** Read keys from env only. Never print them. Provide `.env.example`.
5. **No extra features.** If it is not in this file, do not build it. No auth, no user management, no database other than in-memory DuckDB, no async frameworks beyond what Gradio/AgentCore need, no ORM, no plugin registries, no abstract base class hierarchies deeper than one level.
6. **Small files.** Target ≤ 200 lines per file, ≤ 40 lines per function. Split instead of growing.
7. **Type hints + short docstrings** on every public function. A one-line module docstring on every file stating its single responsibility.
8. **Thread-safety:** Gradio runs handlers in a thread pool. DuckDB access goes through one lock-protected store class.
9. **Every behaviour toggled by a flag must read the flag at call time** (not at import/start time), so a toggle in the UI takes effect on the next agent invocation without restart.
10. **Fail soft in the library.** A bug in metering must never break the host app: wrap hook bodies in try/except, log once at WARNING, continue. The **only** exception the library may raise into the app is `BudgetExceeded` (and `LoopBreak`, a subclass of it).
11. Run `ruff format` + `ruff check` and `pytest` before declaring a phase done. Report the real output, not a summary.

## A5. KISS / DRY — what they mean concretely here

DRY (single source of truth for each):
- **One model factory** (`app/models.py`) used by all agents and the benchmark.
- **One agent builder** (`app/agents/factory.py`: `build_agent(spec)`) driven by an `AgentSpec` dataclass (`name`, `system_prompt`, `tools`, `tier`, `max_tokens`). The three worker agents are *data*, not three copies of code.
- **One agent-as-tool wrapper factory** (`agent_tool(spec)`) that produces the `@tool` function for each worker. No hand-written per-agent wrapper.
- **One prompts file** (`app/prompts.py`).
- **One config module** per package (`app/config.py`, `tokenomics_kit/config.py`).
- **One service layer** (`app/service.py`: `ResearchService.chat(session_id, message)`) used by Gradio **and** by AgentCore. UI and AgentCore entry are thin shells.
- **One SQL definition** of each metric (as DuckDB views in `store.py`). UI code never recomputes cost or ratios; it only selects from views.
- **One pricing function** (`pricing.cost(...)`). Nothing else multiplies tokens by prices.
- **One feature-flag registry** (`flags.py`) — adding a flag = one entry in a table.

KISS:
- Rule-based model routing (agent name → tier), **not** an LLM judge.
- Sub-agents are **stateless** per call (fresh message list) — also a tokenomics pattern worth documenting.
- No streaming of tokens; Gradio shows a "working…" status then the final answer.
- Plain dataclasses, plain `os.environ`, plain SQL.

## A6. Deliverables (the complete list)

```
tokenomics-demo/
├── README.md
├── .env.example
├── .gitignore                      # must include .tokenomics/ and .env
├── .dockerignore
├── pyproject.toml                  # app package + dev tooling (ruff, pytest)
├── libs/
│   └── tokenomics_kit/             # SEPARATE installable library
│       ├── pyproject.toml          # extras: [ui] -> gradio, plotly/pandas as needed
│       ├── README.md               # integration guide for ANY Strands app (5-minute quickstart)
│       ├── src/tokenomics_kit/
│       │   ├── __init__.py         # public API only
│       │   ├── config.py
│       │   ├── flags.py
│       │   ├── context.py          # contextvars: session, turn, invocation stack
│       │   ├── pricing.py          # resolve + cost math (the ONLY place prices are multiplied)
│       │   ├── pricing_refresh.py  # fetch/parse/validate/cache the price table (stdlib only)
│       │   ├── prices.seed.yaml    # packaged verified snapshot (read-only)
│       │   ├── store.py            # DuckDB in-memory, schema, views, lock
│       │   ├── meter.py            # Strands HookProvider: the metering hook
│       │   ├── patterns.py         # optimization patterns (caching, tool cap, window, routing, output caps)
│       │   ├── governance.py       # budget + loop breaker + BudgetExceeded
│       │   ├── injector.py         # auto-attaches everything to strands.Agent
│       │   ├── benchmark.py        # A/B runner
│       │   ├── report.py           # report()/snapshot() -> dicts
│       │   └── ui/
│       │       ├── __init__.py
│       │       └── gradio_tab.py   # render_tokenomics_tab() — plug into any gr.Blocks
│       └── tests/
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── models.py
│   ├── prompts.py
│   ├── service.py
│   ├── agents/{__init__,factory,orchestrator,specs}.py
│   ├── tools/{__init__,search,files}.py
│   ├── main_local.py               # Gradio entry (local demo)
│   └── agentcore_entry.py          # AgentCore Runtime entry
├── examples/
│   └── minimal_app.py              # ~20-line portability proof (created in Phase 3)
├── deploy/
│   ├── Dockerfile
│   ├── publish.sh
│   ├── publish.ps1
│   └── iam/{trust-policy.json,permissions-policy.json}
├── docs/
│   ├── 01-concept.md
│   ├── 02-architecture.md          # colour layer diagrams
│   ├── 03-sequences.md             # colour sequence diagrams
│   ├── 04-data-model.md            # DuckDB schema, views, metric definitions
│   ├── 05-file-by-file.md          # clean write-up per file
│   ├── 06-tokenomics-patterns.md   # each pattern: problem, mechanism, flag, how to see the saving
│   ├── 07-deployment.md
│   ├── 08-demo-playbook.md         # talk track + click path
│   ├── API_VERIFICATION.md
│   └── CHECKLIST.md                # Phase 8: hard-rule checklist with evidence
└── tests/                          # app-level tests (fake model, no network)
```

---

# PART B — SHARED CONTRACT (always include)

This is the interface every phase must respect. If you need to change it, change it **here first** (in `docs/04-data-model.md` / `libs/tokenomics_kit/README.md`) and everywhere it is used.

## B1. Library public API (`tokenomics_kit/__init__.py`)

```python
import tokenomics_kit as tk

tk.start(app_name: str, *, config_path: str | None = None, **overrides) -> "Tokenomics"
    # Idempotent. THE ONE CALL a host app makes. Installs the injector, creates the in-memory
    # store, loads prices, registers atexit wipe. Overrides map to config keys (see B3).

tk.session(session_id: str, *, user_id: str | None = None, label: str | None = None)
    # Context manager (sync). OPTIONAL. Binds the session for all agent invocations inside it.
    # If not used, session id falls back to: agent.state["tokenomics_session_id"] if present,
    # else the top-level agent's agent_id.

tk.flags                                  # live FlagSet
tk.flags.get(name) -> bool | int | float | str
tk.flags.set(name, value) -> None         # records a control_event(kind="flag_change")
tk.flags.as_dict() -> dict
tk.flags.preset("baseline" | "optimized") # baseline = all optimization flags off, governance off

tk.report(session_id: str | None = None) -> dict     # KPI summary; None = all sessions
tk.snapshot() -> dict[str, list[dict]]               # every table/view as list of dicts (for UI/API)
tk.last_turn(session_id: str) -> dict | None         # cost/tokens/cache-hit of the latest top-level turn
tk.turn_detail(turn_id: str) -> dict                    # full per-turn evidence (agent tree, model calls, control events, flags, composition)
tk.ab_compare(run, *, label: str, a: dict, b: dict, prompts: list[str]) -> dict
    # run(session_id: str, prompt: str) -> None  (host app supplies; calls its own agents)
    # a, b: flag dicts (e.g. {"preset":"baseline"} vs {"preset":"optimized"})
tk.refresh_prices() -> dict                          # force a price refresh now (ignores TTL); returns table status
tk.stop() -> None                                    # uninstall injector, close DB (also atexit)

tk.BudgetExceeded(Exception)  # attrs: kind ("session_usd","session_tokens","turn_model_calls"),
                              #        limit, observed, session_id, agent_name
tk.LoopBreak(BudgetExceeded)

# Optional UI (extra [ui]):
from tokenomics_kit.ui import render_tokenomics_tab
render_tokenomics_tab(refresh_seconds: float = 3.0,
                      run: Callable[[str, str], None] | None = None) -> None
    # Call inside `with gr.Blocks():` / `with gr.Tab():`. `run(session_id, prompt)` is the host's
    # callable used by the A/B Benchmark sub-tab (same contract as tk.ab_compare's `run`).
    # If `run` is None the A/B Benchmark sub-tab is hidden; everything else still works.
```

## B2. Host-app integration contract (the "plug and play" promise)

A host Strands app integrates with **exactly** this, and nothing else:

```python
# entry point only
import tokenomics_kit as tk
tk.start(app_name="my-app")                  # <- the one line

# optional, per request
with tk.session(session_id):
    result = orchestrator(user_message)
```

The injector must make the following happen **without the host passing hooks, wrappers or model options**:
1. Every `strands.Agent` created **after** `tk.start()` gets the metering hook, governance hook, pattern hook and (if not provided by host) a conversation manager.
2. Agents created **before** `tk.start()` are not retrofitted (document this limitation).
3. Works for `strands.models.BedrockModel` and `strands.models.anthropic.AnthropicModel`.
4. Works for agents nested as tools inside other agents (attribution by `agent.name`, parent/child link by context stack).

## B3. Library configuration (env var → key; every key has a default)

| Env var | Key | Default | Meaning |
|---|---|---|---|
| `TOKENOMICS_ENABLED` | enabled | `true` | master switch |
| `TOKENOMICS_PRICES_PATH` | prices_path | `./.tokenomics/prices.yaml` | where the price cache file is written/read (use `/tmp/...` in containers) |
| `TOKENOMICS_PRICES_TTL_DAYS` | prices_ttl_days | `2` | cache expiry in days (float allowed, e.g. `0.5`); **read from `.env`**; `0` = refresh on every start |
| `TOKENOMICS_PRICES_REFRESH` | prices_refresh | `auto` | `auto` = refresh when missing/expired; `never` = use cache or seed only (offline demos) |
| `TOKENOMICS_PRICES_URL` | prices_url | `https://platform.claude.com/docs/en/about-claude/pricing.md` | source page to parse (fall back to the HTML URL without `.md` if needed — decide in Phase 1 from what actually parses) |
| `TOKENOMICS_BEDROCK_ENDPOINT` | bedrock_endpoint | `global` | `global` (list price) or `regional` (+10% premium, applied via `bedrock.regional_multiplier`) |
| `TOKENOMICS_LOG_EVENTS` | log_events | `false` | emit each usage event as one JSON line on stdout (for CloudWatch) |
| `TOKENOMICS_SESSION_USD_CAP` | session_usd_cap | `0.50` | per-session dollar budget |
| `TOKENOMICS_SESSION_TOKEN_CAP` | session_token_cap | `400000` | per-session token budget |
| `TOKENOMICS_TURN_MODEL_CALL_CAP` | turn_model_call_cap | `25` | loop breaker: max model calls in one top-level turn (all agents) |
| `TOKENOMICS_TOOL_RESULT_CHARS` | tool_result_chars | `4000` | tool output cap |
| `TOKENOMICS_WINDOW_MESSAGES` | window_messages | `12` | sliding window size |
| `TOKENOMICS_WINDOW_AGENTS` | window_agents | `orchestrator` | comma list of agent names that get the sliding window |
| `TOKENOMICS_OUTPUT_CAPS` | output_caps | `orchestrator=1500,research=1200,analyst=2500,writer=3000` | per-agent `max_tokens` when flag on |
| `TOKENOMICS_ROUTING` | routing | `orchestrator=strong,research=fast,analyst=fast,writer=fast` | agent→tier |
| `TOKENOMICS_TIERS` | tiers | `strong=<ORCHESTRATOR model id>,fast=<WORKER model id>` | tier→model id; if unset, the app registers tiers via `tk.start(tiers={...})` |

## B4. Feature flags (single registry; defaults shown)

| Flag | Type | Default | Pillar | What it does |
|---|---|---|---|---|
| `metering` | bool | true | Observe | always-on recommended; off disables recording |
| `prompt_caching` | bool | false | Optimize | enable provider prompt caching for system prompt + tool definitions |
| `tool_result_cap` | bool | false | Optimize | truncate each tool result to `tool_result_chars` (keeps head + tail, adds a marker) |
| `context_window` | bool | false | Optimize | sliding-window conversation manager of `window_messages` |
| `model_routing` | bool | false | Optimize | route agents to tiers per `routing`; off = every agent uses tier `strong` |
| `output_caps` | bool | false | Optimize | apply per-agent `max_tokens` |
| `budget_enforcement` | bool | false | Govern | enforce `session_usd_cap` / `session_token_cap` before each model call |
| `loop_breaker` | bool | false | Govern | enforce `turn_model_call_cap` |

Presets: `baseline` = all Optimize + Govern flags **off**. `optimized` = all Optimize flags **on**, `budget_enforcement` on, `loop_breaker` on. The **app starts in `baseline`** so the demo can show the "before".

## B4a. Feature observability contract — "maximum detail" rule

**Principle:** every feature in **B4** must be *provable from the UI*. Turning a flag on is not enough; the demo must show **that it ran, what it did, what it changed, and what it risks**. For each B4 feature the library records the evidence below and the UI renders it (Phase 5, "Feature Impact"). Every number is labelled **Measured** (read from provider usage), **Estimated** (derived, e.g. chars/4 or a counterfactual price) or **Not quantified** (shown as a counter only). Never present an estimate as measured, and never add measured and estimated savings into one silent total.

| Flag | Control event `kind` | Required `detail_json` keys | Impact shown (label) | Risk signal shown |
|---|---|---|---|---|
| `metering` | `meter_error` (only on failure) | `hook`, `exc_type`, `msg_short` | coverage = metered invocations ÷ agent invocations seen (**Measured**); rows recorded; hook failures | any `meter_error` > 0 |
| `prompt_caching` | `cache_enabled` / `cache_unsupported` | `agent`, `model_id`, `mechanism` (`bedrock.cache_prompt` \| `anthropic.cache_control` \| `wrapper` \| `none`), `system_prompt_tokens_est`, `tools_tokens_est`, `min_prefix_tokens` (if known), `below_min` (bool) | cache-read tokens, cache-write tokens, hit ratio, **gross read saving**, **write premium paid**, **net saving** = `cost_no_cache − cost` (**Measured**) | `below_min` true; cache writes never followed by reads (wasted premium); `cache_unsupported` |
| `tool_result_cap` | `tool_truncate` | `agent`, `tool`, `original_chars`, `kept_chars`, `removed_chars`, `est_tokens_removed` (= removed_chars ÷ 4), `cap_chars` | truncations, total chars removed, est. tokens removed, est. $ = tokens × that agent's input price (**Estimated**, single-send lower bound) + "largest tool outputs" top-10 table | `removed_chars > 50%` of original (possible information loss) |
| `context_window` | `window_applied` | `agent`, `window_size`, `messages_before`, `messages_after`, `dropped` | messages dropped, avg input tokens per call with vs without the window (compare by flag state, **Measured**), context-growth chart | `dropped > 0`; **Not quantified** in $ |
| `model_routing` | `routing_override` | `agent`, `tier`, `from_model`, `to_model`, `reason` (`flag_on` \| `flag_off_restore`) | invocations & cost per tier/model; **counterfactual saving** = Σ(`cost_if_strong_usd − cost_usd`) (**Estimated**: same token counts priced at the strong tier; real token counts may differ by model) | share of calls on the fast tier; `max_tokens`/error stop reasons on the fast tier |
| `output_caps` | `output_cap_applied` | `agent`, `cap`, `original_max_tokens`, `reason` | per agent: avg output tokens, **cap utilisation** = output ÷ cap, **cap hits** = invocations with `stop_reason` in (`max_tokens`,`length`) (**Measured**); **Not quantified** in $ | any cap hit (truncated answers) |
| `budget_enforcement` | `budget_block` | `kind`, `limit`, `observed`, `session_id`, `agent`, `mode` (`usd` \| `tokens`), `soft_overshoot_note` | live **gauge** per session: $ and tokens used vs caps (**Measured**), blocks count, last block detail | blocks > 0; USD cap unusable because a model is unpriced (falls back to tokens — say so) |
| `loop_breaker` | `loop_break` | `turn_id`, `model_calls`, `cap`, `agents_involved` | model calls per turn: avg / max vs cap (**Measured**), breaks count | breaks > 0 |

**Additional Observe-pillar detail recorded for every invocation (always on when `metering` is on):**
- `ctx_messages_start` / `ctx_messages_end`: `len(agent.messages)` at invocation start/end.
- `input_breakdown_json`: **estimated** composition of the prompt at the first model call of the invocation: `{"system_tokens_est","tools_tokens_est","history_tokens_est","tool_results_tokens_est","user_tokens_est","estimator":"chars/4"}` — powers the "Where do the tokens go?" stacked bar. Implement `estimate_composition(agent)` once in `meter.py`.
- `cost_if_strong_usd`: the invocation priced as if its agent had used the `strong` tier model (needed for the routing counterfactual); `NULL` when either model is unpriced.
- **Per-model-call rows** in `model_call_events` (B5) **if** Phase 0 proves per-call usage is reachable from the Strands events (e.g. `AfterModelCallEvent` or the stream metadata). If it is not reachable, skip the table, say so in `API_VERIFICATION.md`, and let `v_context_growth` fall back to per-invocation averages.
- Window evidence needs the window trim to be observable: when attaching the sliding-window manager, wrap its `apply_management(agent)` once so the library can record `messages_before/after` and emit `window_applied` only when something was dropped. Document this wrapper in the library README under "What it mutates".

**Savings ledger (`v_savings_ledger`)** — one row per feature: `feature`, `basis` (`measured`|`estimated`|`not_quantified`), `tokens_saved` (or NULL), `usd_saved` (or NULL), `evidence_count`, `note`. Rules: prompt_caching → measured (net); model_routing → estimated (counterfactual); tool_result_cap → estimated; context_window, output_caps, budget_enforcement, loop_breaker → `not_quantified` with their evidence counters; metering → coverage only. The UI shows **two separate totals** (measured, estimated) and never one combined figure.

**Per-turn detail:** `tk.turn_detail(turn_id) -> dict` returns the agent tree (usage rows ordered by time, indented by depth), model calls (if recorded), the control events that fired inside that turn, the flags snapshot, and the input composition per invocation. It feeds the Research tab's "Turn details" accordion and the Sessions sub-tab.

## B5. DuckDB schema (in-memory). Types are authoritative.

```sql
CREATE TABLE sessions(
  session_id VARCHAR PRIMARY KEY, user_id VARCHAR, label VARCHAR, app_name VARCHAR,
  started_at TIMESTAMP, last_seen_at TIMESTAMP, run_tag VARCHAR      -- run_tag e.g. 'bench:<id>:A'
);

CREATE TABLE usage_events(                  -- ONE ROW PER AGENT INVOCATION (delta of that agent's metrics)
  event_id VARCHAR PRIMARY KEY, ts TIMESTAMP,
  session_id VARCHAR, turn_id VARCHAR,       -- turn_id = invocation_id of the top-level agent call
  invocation_id VARCHAR, parent_invocation_id VARCHAR, depth INTEGER,
  agent_name VARCHAR, provider VARCHAR, model_id VARCHAR, tier VARCHAR,
  input_tokens BIGINT, output_tokens BIGINT,
  cache_read_tokens BIGINT, cache_write_tokens BIGINT,   -- NULL when provider did not report
  total_tokens BIGINT,
  model_calls INTEGER, tool_calls INTEGER, latency_ms BIGINT,
  ctx_messages_start INTEGER, ctx_messages_end INTEGER,
  input_breakdown_json VARCHAR, cost_if_strong_usd DOUBLE,   -- see B4a
  cost_usd DOUBLE, cost_no_cache_usd DOUBLE, cost_approx BOOLEAN,             -- NULL when model unpriced
  priced BOOLEAN, status VARCHAR,                        -- 'ok' | 'error' | 'blocked'
  stop_reason VARCHAR, flags_json VARCHAR                -- flags snapshot at invocation start
);

CREATE TABLE control_events(
  event_id VARCHAR PRIMARY KEY, ts TIMESTAMP, session_id VARCHAR, agent_name VARCHAR,
  kind VARCHAR,   -- flag_change | budget_block | loop_break | tool_truncate | routing_override
                  -- | cache_enabled | cache_unsupported | window_applied | output_cap_applied
                  -- | prices_refreshed | prices_refresh_failed | meter_error
  detail_json VARCHAR
);

CREATE TABLE benchmarks(
  bench_id VARCHAR, ts TIMESTAMP, label VARCHAR, variant VARCHAR,  -- 'A' | 'B'
  session_id VARCHAR, flags_json VARCHAR, prompt_count INTEGER
);

CREATE TABLE model_call_events(   -- OPTIONAL but preferred: create only if Phase 0 proves per-call usage is reachable (B4a)
  call_id VARCHAR PRIMARY KEY, ts TIMESTAMP, session_id VARCHAR, turn_id VARCHAR, invocation_id VARCHAR,
  agent_name VARCHAR, model_id VARCHAR, cycle_index INTEGER,
  input_tokens BIGINT, output_tokens BIGINT, cache_read_tokens BIGINT, cache_write_tokens BIGINT,
  latency_ms BIGINT, stop_reason VARCHAR, tools_requested VARCHAR     -- comma-separated tool names
);
```

Views (single definition of every metric; the UI only selects from these):

| View | Grain | Must include |
|---|---|---|
| `v_turns` | one row per top-level turn | tokens (in/out/cache r/w), model_calls, tool_calls, cost, cost_no_cache, latency, agents involved |
| `v_session_summary` | per session | turns, tokens, cost, **cache_hit_ratio**, **output_per_usd**, **context_load**, avg cost/turn, first/last ts |
| `v_agent_summary` | per agent_name per session scope | invocations, tokens, cost, share of session cost, avg model_calls per invocation |
| `v_model_summary` | per model_id | invocations, tokens, cost, share of total |
| `v_cost_timeline` | per minute bucket | cost, tokens |
| `v_cache_savings` | per session | `cost_no_cache - cost` (dollars saved by caching) |
| `v_control_summary` | per kind | counts (e.g. truncations, blocks) |
| `v_bench_compare` | per bench_id | A vs B: tokens, cost, model_calls, cost per turn, % saving |
| `v_feature_impact` | one row per B4 flag | `status`, `since`, `events` count, and every impact/risk metric listed in B4a for that flag (columns may be NULL when not applicable) |
| `v_savings_ledger` | one row per B4 flag | `feature`, `basis`, `tokens_saved`, `usd_saved`, `evidence_count`, `note` (rules in B4a) |
| `v_context_growth` | per turn × agent × cycle | `input_side_tokens` by `cycle_index` (from `model_call_events`; falls back to per-invocation averages) — shows how context grows through the agent loop |
| `v_input_composition` | per session × agent | average estimated split of prompt tokens (system / tools / history / tool results / user) |
| `v_turn_detail` | per turn | agent tree with depth, plus counts of control events by kind inside the turn |

Metric definitions (put verbatim in `docs/04-data-model.md`):
- `input_side_tokens = input_tokens + COALESCE(cache_read_tokens,0) + COALESCE(cache_write_tokens,0)`
- `cache_hit_ratio = cache_read_tokens / input_side_tokens` (NULL if cache fields NULL for all rows)
- `output_per_usd = output_tokens / cost_usd` (NULL if cost NULL or 0)
- `context_load = input_side_tokens / output_tokens`
- `cost_usd = in*p_in + out*p_out + cache_read*p_cache_read + cache_write*p_cache_write` (prices per 1M tokens)
- `cost_no_cache_usd = (input_side_tokens)*p_in + out*p_out` (what it would have cost without caching)
- Note: both Anthropic and Bedrock Converse report `input_tokens` **excluding** cache read/write tokens — verify against installed SDK and record in API_VERIFICATION.md.

## B6. Price table — verified seed, auto-refreshed cache file

**Files and roles**

| File | Role | Written by |
|---|---|---|
| `tokenomics_kit/prices.seed.yaml` | packaged, read-only, **verified snapshot** (content below) | humans (re-verify and bump `fetched_at` when you release) |
| `TOKENOMICS_PRICES_PATH` (default `./.tokenomics/prices.yaml`) | **price cache file** — the *only* file the library ever writes. Public price data only. Not deleted on exit. Git-ignored | `pricing_refresh.py` |

**Cache-file schema** (identical to the seed; the refresher adds `origin: refreshed`, `fetched_at`, `expires_at`):

```yaml
schema: 1
currency: USD
unit: per_million_tokens
origin: seed                      # seed | refreshed
fetched_at: "2026-12-16T00:00:00Z"
expires_at: null                  # refreshed files: fetched_at + prices_ttl_days
source_url: "https://platform.claude.com/docs/en/about-claude/pricing"
notes: >
  Anthropic API list prices. Amazon Bedrock *global* endpoints charge the same list price;
  *regional* endpoints add a 10% premium (see bedrock block). AWS remains the billing authority
  for Bedrock: re-check https://aws.amazon.com/bedrock/pricing/ before quoting numbers externally.
bedrock:
  global_multiplier: 1.0
  regional_multiplier: 1.10
models:
  - match: "claude-opus-5-5"          # substring of model_id; longest match wins
    providers: [anthropic, bedrock]   # Bedrock ids look like "anthropic.claude-opus-5-5"
    input: 4.00
    output: 20.00
    cache_write_5m: 5.00
    cache_write_1h: 8.00
    cache_read: 0.20
  - match: "claude-sonnet-5-5"
    providers: [anthropic, bedrock]
    input: 2.00
    output: 10.00
    cache_write_5m: 2.50
    cache_write_1h: 4.00
    cache_read: 0.10
  - match: "claude-haiku-5-5"
    providers: [anthropic, bedrock]
    input: 0.10                       # prompts up to 100,000 tokens
    output: 0.50
    cache_write_5m: 0.125
    cache_write_1h: 0.20
    cache_read: 0.01
    long_prompt:                      # a request whose prompt (input + cache read + cache write tokens) exceeds this
      over_tokens: 100000
      input: 0.50
      output: 2.50
      cache_write_5m: 0.625
      cache_write_1h: 1.00
      cache_read: 0.05
  - match: "fake-strong"              # synthetic: FAKE_LLM only. NOT real prices.
    providers: [any]
    synthetic: true
    input: 3.00
    output: 15.00
    cache_write_5m: 3.75
    cache_write_1h: 6.00
    cache_read: 0.30
  - match: "fake-fast"
    providers: [any]
    synthetic: true
    input: 0.30
    output: 1.50
    cache_write_5m: 0.375
    cache_write_1h: 0.60
    cache_read: 0.03
```

*Provenance of the seed (record in the file header and in `docs/04-data-model.md`):* Anthropic prices read from `https://platform.claude.com/docs/en/about-claude/pricing` on **2026-12-16** (per-million-token list prices; Sonnet 5.5 and Opus 5.5 cache hits are 0.05x input; Haiku 5.5 is priced by prompt length with a 100,000-token threshold). Bedrock global = same list price and regional +10% per Anthropic's cloud-platform pricing note and secondary price trackers; the AWS pricing page itself could not be fetched when the seed was compiled, so Bedrock values are **derived, not read from AWS**. Models not in the table (e.g. Fable/Mythos) are simply unpriced → `—`.

**Refresh algorithm (`pricing_refresh.ensure_fresh(cfg, now=None, fetcher=None) -> PriceTable`)** — called once, synchronously, inside `tk.start()`; **must never raise and must never block longer than the 5-second fetch timeout**:

1. Read `.env`/env: `prices_ttl_days` (default 2), `prices_refresh` (`auto|never`), `prices_path`, `prices_url`. (The library calls `dotenv.load_dotenv(override=False)` best-effort if `python-dotenv` is installed, so a host app that only calls `tk.start()` still honours `.env`.)
2. Load the cache file if present and valid. Otherwise load the seed (`origin: seed`).
3. **Expired?** `expired = cache missing OR now >= expires_at` (if `expires_at` missing, use `fetched_at + ttl`). Use the file's own timestamps, **not** file mtime. If `prices_refresh == never` → skip to step 7.
4. If expired: `fetch(prices_url, timeout=5)` with stdlib `urllib` and a descriptive User-Agent.
5. `parse(markdown)` → list of model prices (rules below). `validate(new, previous)`: reject the whole refresh (keep previous) if any of: fewer than 3 models parsed; a model the previous table had (among the `claude-*-5-5` ids) is missing; any rate ≤ 0; `output < input`; `cache_read >= input`; `cache_write_5m < input`. A rate that moved by more than 3x versus the previous table is accepted but logged at WARNING and recorded in the control event.
6. On success write the cache file **atomically** (`tempfile` in the same directory + `os.replace`), with `origin: refreshed`, `fetched_at: now`, `expires_at: now + ttl`, merged with static parts (`bedrock` block, `fake-*` synthetic entries, `notes`). Record `control_events(kind="prices_refreshed")` with the list of changed models (old → new). On any failure record `prices_refresh_failed` with a one-line reason (no stack, no URL query secrets) and keep using the previous table.
7. Return `PriceTable(models, status, fetched_at, expires_at, origin, error)`, where `status` is one of: `fresh` (refreshed this start or cache not expired), `expired_stale` (expired and refresh failed/disabled — still used), `seed` (no cache ever written and refresh failed/disabled), `synthetic_only` (only fake models in use).
8. `tk.refresh_prices() -> PriceTable` re-runs steps 3–7 **ignoring the TTL** (used by the "Refresh prices now" button).

**Parser rules (`parse`)**: target the "Model pricing" markdown table of the Anthropic pricing page: columns *Name | Input | Output | 5m writes | 1h writes | Hits and refreshes*; values like `$2 / MTok`, `$0.10 / MTokfor prompts up to 100,000 tokens`. Derive `match` from the model name (`Claude Sonnet 5.5` → `claude-sonnet-5-5`: lowercase, spaces→`-`, dots→`-`). A row with an empty name directly under a model row whose cell mentions "over 100,000 tokens" is that model's `long_prompt` tier. Ignore every section after "Cloud platform pricing" (batch, fast mode, etc.). Keep every row of the "Additional models" block **only if** its id is in the allow-list `ALWAYS_TRACK = ["claude-opus-5-5","claude-sonnet-5-5","claude-haiku-5-5"]` or in the model ids the host registered via `tk.start(tiers=...)` (so newly released models appear automatically if their row parses). **In Phase 1, save a real copy of the fetched page as `tests/fixtures/pricing_page.md` and write the parser against that fixture;** if the live format differs from this description, follow the fixture and note it in `API_VERIFICATION.md`.

**Price math (single function `pricing.cost`)**: `cost = (input*p_in + output*p_out + cache_read*p_cr + cache_write*p_cw5) / 1e6`, times `bedrock.regional_multiplier` when provider is bedrock and `bedrock_endpoint=regional`. Cache writes are priced at the **5-minute** rate unless the provider reports a 5m/1h split (then price each). **Haiku 5.5 tiering is per request, but the library records per agent invocation**; so the tier is chosen from the *average* prompt size per model call (`input_side_tokens / model_calls`) and `cost_approx = TRUE` whenever the model has a `long_prompt` tier, `model_calls > 1` and the average is above 50% of the threshold. The UI marks such costs "est.~".

## B7. Application contract

- `ResearchService.chat(session_id: str, message: str) -> ChatResult` where `ChatResult = {answer: str, turn: dict | None, error: str | None}`; `turn` comes from `tk.last_turn(session_id)` (the **only** place the app touches tokenomics data, and only for display).
- `ResearchService.reset(session_id)`; `ResearchService.sessions() -> list[str]`.
- Orchestrator agent name: `orchestrator`. Worker names: `research`, `analyst`, `writer`. **These names are the keys used by routing/caps tables.**

---

# PART C — PHASE PROMPTS

---

## PHASE 0 — Environment & API verification (do this first)

**Goal:** prove the real APIs before writing code.

**Do:**
1. Create `tokenomics-demo/` and a virtualenv. Install: `strands-agents`, `strands-agents-tools` (only if needed), `anthropic`, `boto3`, `duckdb`, `gradio>=5`, `ddgs`, `pyyaml`, `bedrock-agentcore`, `pytest`, `ruff`, `pandas`, `plotly`.
2. Write `docs/API_VERIFICATION.md` by **actually introspecting** and recording versions + findings for each question below. Use `python -c` snippets and `inspect`. If a question cannot be answered offline, say so and describe the fallback you chose.
   1. Strands hook system: names of event classes available (`BeforeInvocationEvent`, `AfterInvocationEvent`, `BeforeModelCallEvent`, `AfterModelCallEvent`, `BeforeToolCallEvent`, `AfterToolCallEvent`, …), `HookProvider` interface, how to register (`agent.hooks.add_hook(...)` vs `Agent(hooks=[...])`), which event fields are mutable (e.g. can an `AfterToolCallEvent` result be replaced? can a before-event cancel?).
   2. Where per-agent cumulative usage lives (`agent.event_loop_metrics.accumulated_usage`, keys `inputTokens`, `outputTokens`, `totalTokens`, `cacheReadInputTokens`, `cacheWriteInputTokens`?), cycle count, latency fields. **Strategy fixed:** usage per invocation = metrics *after* minus metrics *before* on the same Agent object.
   3. `Agent.__init__` signature (name, model, system_prompt, tools, hooks, conversation_manager, callback_handler, state, agent_id …).
   4. `BedrockModel`: config keys for prompt caching (e.g. `cache_prompt`, `cache_tools`), `update_config`, how `max_tokens` is set, how `model_id` is changed at runtime.
   5. `AnthropicModel`: constructor args (`client_args`, `max_tokens`, `model_id`, `params`), whether cache-control is supported natively, whether cache usage tokens are surfaced. If **not** natively supported, determine the smallest safe way to add `cache_control` to the system prompt / last tool definition (e.g. wrapping the model's request-formatting method). If impossible, the pattern must emit `control_event(kind="cache_unsupported")` and do nothing else.
   6. Conversation managers: `SlidingWindowConversationManager` constructor args.
   7. How an exception raised inside a hook propagates out of `agent(...)`.
   8. AgentCore: `from bedrock_agentcore.runtime import BedrockAgentCoreApp`, entrypoint decorator signature, how to read the runtime session id from the context, which port and routes (`/invocations`, `/ping`, port 8080).
   9. Gradio: `gr.Timer`, `gr.Chatbot(type="messages")`, `gr.HTML`, `gr.Dataframe`, `gr.Plot`, `gr.Tabs` — verify they exist in the installed version.
   10. **Which Bedrock API surface serves the models we use.** Anthropic documents two: **`bedrock-mantle`** (Messages API at `https://bedrock-mantle.<region>.api.aws/anthropic/v1/messages`, SDK class `anthropic.AnthropicBedrockMantle`, model ids like `anthropic.claude-sonnet-5-5`, IAM action `bedrock-mantle:CreateInference`, bearer token via `AWS_BEARER_TOKEN_BEDROCK` or SigV4) and **`bedrock-runtime`** (InvokeModel/Converse, which is what Strands `BedrockModel` uses; IAM `bedrock:InvokeModel*`). Using AWS's "Endpoint availability by models" page and a real test call, determine whether Claude Sonnet 5.5 and Haiku 5.5 are served on `bedrock-runtime`. Then choose and **record the decision**: (a) Strands `BedrockModel` on runtime if both models are available there; else (b) Strands `AnthropicModel` given an `AnthropicBedrockMantle` client if Strands accepts a client object; else (c) a small custom Strands `Model` subclass wrapping the mantle client. The decision changes (i) `app/models.py`, (ii) the cache-enabling mechanism in the library, (iii) the IAM permissions in `deploy/iam/permissions-policy.json`, and (iv) how usage fields are named — verify each. Also record the exact Bedrock model-id strings that work (mantle ids carry an `anthropic.` prefix; runtime ids and inference profiles may differ).
   11. Bedrock endpoint types: *global* (no premium) vs *regional* (+10%); note which one the chosen model id / inference profile resolves to and set the `TOKENOMICS_BEDROCK_ENDPOINT` default accordingly in `.env.example`.
3. Create a skeleton git repo, `.gitignore` (include `.env`, `outputs/`, `__pycache__`, `.venv`, `*.duckdb`), `.env.example` (see Phase 6).

**Acceptance checks:** `docs/API_VERIFICATION.md` exists with a filled table (no "TBD"); each row says how it was verified.

---

## PHASE 1 — The tokenomics library (core): config, flags, context, pricing, store

**Goal:** the foundations of `libs/tokenomics_kit`, with zero dependency on the app.

**Build (file by file):**

1. `libs/tokenomics_kit/pyproject.toml`: name `tokenomics-kit`, `src` layout, deps `duckdb`, `pyyaml`, `strands-agents`; optional extra `ui = ["gradio>=5","pandas","plotly"]`; include package data `prices.seed.yaml`; add `python-dotenv` as an optional dependency (used best-effort).
2. `config.py`: a frozen dataclass `Config` with every key in **B3**, a `load(overrides)` that merges defaults < env < overrides. Include small parsers for `k=v,k=v` strings.
3. `flags.py`: a table-driven registry from **B4** (name, default, type, pillar, description). Class `FlagSet` with `get/set/as_dict/preset`. `set` validates the name/type and records a `control_events(kind="flag_change")` row via the store (inject the store; no globals inside `FlagSet`). Thread-safe.
4. `context.py`: `contextvars` for `session_id`, `user_id`, `turn_id`, and an **invocation stack** (list of `(invocation_id, agent_name)`), plus the `session()` context manager. Functions: `current_session(agent)` (applies the 3-step fallback from **B1**), `push_invocation(agent_name) -> (invocation_id, parent_id, depth)`, `pop_invocation()`. Must work when a sub-agent runs inside a tool call of a parent agent **in the same thread**. Also document in the file what happens if a host runs tools in other threads (copy the context with `contextvars.copy_context()` — only if verified necessary in Phase 0).
5. `pricing.py`: holds the active `PriceTable` (set by `start()`); `resolve(model_id, provider) -> Price | None` (longest-substring match on `match`; the entry must list the provider or `any`); `cost(price, input, output, cache_read, cache_write, model_calls) -> (cost, cost_no_cache, approx)` implementing exactly the "Price math" paragraph of **B6** (Haiku tiering, regional multiplier, 5-minute cache-write rate). Return `(None, None, False)` when the model is unpriced. **Single place for price math.**
6. `pricing_refresh.py` (stdlib only): `ensure_fresh`, `needs_refresh`, `fetch`, `parse`, `validate`, `write_atomic`, `load_cache`, `load_seed` — exactly the **B6** refresh algorithm. Never raises. `fetcher` and `now` are injectable for tests. The cache directory is created on demand (`mkdir(parents=True, exist_ok=True)`); if it is not writable, log once at WARNING, keep the refreshed table **in memory only** and continue.
7. `prices.seed.yaml`: copy the YAML block from **B6** verbatim (do not alter numbers), with a header comment stating the provenance and retrieval date.
8. `store.py`: class `Store` with: `duckdb.connect(":memory:")`, a `threading.RLock`, `init_schema()` (tables **B5** + all views in **B5** written as `CREATE OR REPLACE VIEW` SQL strings kept in one dict), methods `upsert_session`, `insert_usage`, `insert_control`, `session_totals(session_id)` (fast aggregate used by governance), `query(sql, params) -> list[dict]`, `close()`. Never writes to disk. `close()` drops everything.
9. `__init__.py`: only the public API names of **B1** (stubs raising `NotImplementedError` for the pieces implemented in later phases are fine in this phase, but remove them by Phase 3).

**Acceptance checks (write pytest tests for all):**
- Flags: defaults match B4; `preset("optimized")` / `("baseline")` give the exact states described; changing a flag writes one `control_events` row.
- Pricing: longest-match wins; unpriced → `(None, None)`; arithmetic correct for a hand-computed example (put the numbers in the test, **using made-up test prices defined inside the test file only**).
- Store: all views create without error on an empty DB; insert 3 synthetic `usage_events` rows (one parent, two children) and assert `v_turns`, `v_session_summary`, `v_agent_summary` return hand-computed values, including `cache_hit_ratio = NULL` when cache fields are NULL.
- A test asserting no file is created in the CWD or temp dir after `Store().close()` (the price cache file is the only permitted exception and is tested separately).
- **Price refresh tests (injected clock + fake fetcher, no network):** (1) no cache file → fetch happens, file written atomically with `origin: refreshed` and `expires_at = now + ttl`; (2) cache younger than TTL → **no fetch**; (3) cache older than TTL → fetch; (4) TTL is read from env `TOKENOMICS_PRICES_TTL_DAYS` loaded from a temp `.env` (default 2 when unset; `0.5` honoured; `0` refreshes every start); (5) fetch raises/times out → previous cache (or seed) kept, status `expired_stale`/`seed`, a `prices_refresh_failed` event recorded, `start()` still succeeds; (6) garbage HTML/markdown → `validate` rejects, previous table kept; (7) `prices_refresh=never` → zero fetch attempts; (8) the parser reproduces the seed numbers for Sonnet 5.5, Opus 5.5 and Haiku 5.5 (both tiers) from `tests/fixtures/pricing_page.md`; (9) unwritable cache dir → in-memory table used, no exception; (10) Haiku tier selection: avg prompt 50k → base rates, 150k → long-prompt rates, `cost_approx` true only in the ambiguous case.

---

## PHASE 2 — The tokenomics library (engine): meter, patterns, governance, injector

**Goal:** the auto-injecting engine.

**Build:**

1. `meter.py` — class `MeterHook(HookProvider)` (use the verified Strands API):
   - On **BeforeInvocation**: `push_invocation(agent.name)`; snapshot `agent.event_loop_metrics` accumulated usage, cycle count and `time.perf_counter()`; snapshot flags JSON; stash on a per-invocation record keyed by `id(agent)` + `invocation_id` (a list/stack, because the same agent can be re-entered).
   - On **AfterInvocation**: compute deltas; resolve model id/provider from the agent's model config; compute price via `pricing`; insert one `usage_events` row (`status='ok'`, or `'error'` if the result indicates failure); `pop_invocation()`; update `sessions.last_seen_at`. If `log_events` is true, print one JSON line prefixed `TOKENOMICS_EVENT ` to stdout.
   - Tool call count per invocation: count via Before/AfterToolCall events.
   - Must also record a `status='blocked'` row if governance blocked the invocation (see 3).
   - **Maximum-detail recording (B4a):** also fill `ctx_messages_start/end`, `input_breakdown_json` (via one `estimate_composition(agent)` helper) and `cost_if_strong_usd` (price the same tokens with the `strong` tier model); if Phase 0 proved per-model-call usage is reachable, insert one `model_call_events` row per model call (cycle index, tokens, latency, stop reason, tool names requested) and create that table, otherwise skip it and document why. Metering failures emit `meter_error` with the keys in B4a.
   - Wrap everything in try/except per Hard Rule 10.
2. `patterns.py` — class `PatternHook(HookProvider)`; **each pattern is one small function** guarded by its flag, read at call time:
   - `prompt_caching`: before invocation, ensure caching is on for this agent's model using the verified mechanism (Bedrock: enable cache for system prompt and tools; Anthropic: native or minimal wrapper, else `cache_unsupported` control event once per agent). Emit `cache_enabled` once per agent per flag-on period. When the flag is off, turn it back **off** (so A/B baselines are honest).
   - `tool_result_cap`: after each tool call, if the textual result exceeds `tool_result_chars`, replace it with `head + "\n…[truncated N chars by tokenomics]…\n" + tail` (verify the result object is mutable; if not, use the verified alternative). Emit `tool_truncate` with original/new lengths.
   - `context_window`: ensure a sliding-window conversation manager of `window_messages` is installed **only on agents whose name is listed in `window_agents`** (default: `orchestrator`; workers are stateless so they are never windowed). When the flag is off restore the original manager object (remember it on first attach).
   - `model_routing`: before invocation, look up `routing[agent.name]` (default tier `strong` if absent), map tier→model id via `tiers`, and apply to the model config. When the flag is off use tier `strong` for everyone. Emit `routing_override` only when the model id actually changes.
   - `output_caps`: set `max_tokens` from `output_caps[agent.name]` when on; restore the original value when off.
   - **Every pattern and both governance hooks must emit their control event with exactly the `detail_json` keys listed in B4a** — the UI renders those keys verbatim, so a missing key is a bug. Emit events on **every** application of a pattern that changes something (each truncation, each window trim, each routing change, each cap application), not once per session; the UI shows counts.
   - Remember originals on first sight in a small per-agent dict stored on the agent object as `agent._tk_originals` (document this one attribute; it is the only mutation of the host's object besides hooks).
3. `governance.py`:
   - `BudgetExceeded`, `LoopBreak`.
   - `GovernanceHook(HookProvider)` on **BeforeModelCall**: if `budget_enforcement`: read `store.session_totals(session_id)`; if cost ≥ `session_usd_cap` **or** tokens ≥ `session_token_cap` → insert `control_events(budget_block)`, insert a `usage_events` row with `status='blocked'` and zero tokens, raise `BudgetExceeded`. If unpriced models make cost NULL, fall back to the token cap only and say so in the exception message. If `loop_breaker`: count model calls in the current turn (maintain a counter in `context.py` keyed by `turn_id`, incremented in BeforeModelCall); if it exceeds `turn_model_call_cap` → `loop_break` event + raise `LoopBreak`.
   - Note: in-flight spend of the call currently executing is only known afterwards, so the cap is "soft by at most one model call". State this in the docs.
4. `injector.py`:
   - `install(tokenomics)`: wraps `strands.Agent.__init__` once (guard with a module-level sentinel). After the original `__init__` runs, call `agent.hooks.add_hook(h)` for `MeterHook`, `GovernanceHook`, `PatternHook` (order: Meter outermost so it still records blocked calls). Never attach twice to the same agent. Never raise from the wrapper.
   - `uninstall()`: restore the original `__init__`.
   - Do not retrofit existing agents.
5. `report.py`: implement `report`, `snapshot`, `last_turn` using the views only.
6. `__init__.py`: wire `start()` (build config → store → pricing → flags → `injector.install` → `atexit.register(stop)` → return a `Tokenomics` handle holding these), `stop()`, `session`, `flags`, `report`, `snapshot`, `last_turn`.

**Acceptance checks (pytest, no network):**
- Build a **fake Strands model** (subclass or stub of the Strands model interface that returns canned responses and canned usage) and a trivial agent with one tool. With `tk.start()` active: one invocation produces exactly one `usage_events` row with the right deltas.
- Nested agents: orchestrator tool that calls a worker agent → 2 rows; worker row has `parent_invocation_id == orchestrator invocation_id`, `depth == 1`, same `turn_id`, same `session_id`.
- Session fallback order works (context manager > agent.state > agent_id).
- Flag toggles take effect on the next invocation without restart: `tool_result_cap` truncates only when on; `output_caps` sets and then restores `max_tokens`; `model_routing` changes and then restores the model id.
- Governance: with `budget_enforcement` on and a tiny cap, the second invocation raises `BudgetExceeded`, a `blocked` row and a `budget_block` control event exist. `loop_breaker` triggers `LoopBreak` for a looping fake agent.
- **Feature evidence tests (one per B4 flag):** with the fake model, turn the flag on, run a scenario that triggers it, and assert (a) the control event exists with **every** required `detail_json` key from B4a, (b) the matching `v_feature_impact` row has non-NULL values for its Measured/Estimated metrics, (c) `v_savings_ledger` shows the correct `basis` and a hand-computed value (caching net saving; routing counterfactual; tool-cap estimated tokens), and (d) with the flag off no such events are produced.
- `v_savings_ledger` never merges measured and estimated into one total (test the two totals are separate).
- Failure isolation: monkeypatch the store to raise; the host agent call still returns normally.
- `tk.start()` twice is a no-op; `tk.stop()` restores `Agent.__init__`; `tk.start()` with no network and no cache file completes within ~6 s and uses the seed.

---

## PHASE 3 — Library: benchmark, UI tab, README

**Build:**

1. `benchmark.py` — `ab_compare(run, label, a, b, prompts)`:
   - Generates `bench_id`. For variant in (A, B): apply flags (`preset` or explicit dict) → create a fresh session id `bench-<id>-<A|B>` with `run_tag` → for each prompt call `run(session_id, prompt)` inside `tk.session(...)` → catch `BudgetExceeded` per prompt and continue → record into `benchmarks`.
   - Restores the previous flags afterwards (even on exception).
   - Returns the `v_bench_compare` row(s) as a dict including `% saving` and a plain-English `verdict` string.
   - **Honesty note** in the returned dict: "LLM output varies; run ≥3 prompts and treat savings as indicative."
2. `ui/gradio_tab.py` — `render_tokenomics_tab(refresh_seconds=3.0)`: renders into the **current** Gradio context. It must not create its own `Blocks`. Spec in **Phase 5** (UI spec). It depends only on `tokenomics_kit` public functions and `snapshot()`.
3. `libs/tokenomics_kit/README.md`: quickstart (install, one-line start, optional session, optional UI tab), a table of flags/config, **"How injection works"**, **"What it mutates on your Agent objects"** (the hook registrations + `_tk_originals`), limitations (agents created before `start()`; Strands only; per-process in-memory store; soft budget), and **"Moving it to another app: checklist"** (5 steps).

**Acceptance checks:**
- `pip install -e libs/tokenomics_kit` and `pip install -e "libs/tokenomics_kit[ui]"` both work in a clean venv.
- `ab_compare` test with a fake `run` that makes fake agents consume deterministic token counts: B (optimized) shows lower cost; `% saving` equals the hand-computed value.
- **Portability test (mandatory):** create `examples/minimal_app.py` (≈20 lines, outside `app/`) with a single Strands agent using a fake model; add only `tk.start("demo")`; run; assert a `usage_events` row exists. This proves the library works in "any other app".

---

## PHASE 4 — The application (domain)

**Goal:** a clean, naive multi-agent app. Remember: **no tokenomics imports** except in entry points (Phase 5/6) and `service.py` (the single `with tk.session(...)` and `tk.last_turn(...)`).

**Build:**

1. `app/config.py`: dataclass `AppConfig` from env: `LLM_PROVIDER` (`anthropic`|`bedrock`, default `anthropic`), `ANTHROPIC_API_KEY`, `AWS_REGION`, `AWS_PROFILE` (optional), `ORCHESTRATOR_MODEL`, `WORKER_MODEL`, `SEARCH_MAX_RESULTS` (default 6), `OUTPUT_DIR` (default `./outputs`), `WIPE_OUTPUTS_ON_EXIT`, `FAKE_LLM` (default `false`). Validate at startup with a friendly error naming the missing variable (never print its value).
   - Suggested defaults — **comment them as "verify in your console"**: Anthropic: `claude-sonnet-5-5` / `claude-haiku-5-5`. Bedrock (mantle ids per the official docs): `anthropic.claude-sonnet-5-5` / `anthropic.claude-haiku-5-5`; runtime ids and inference profiles may differ — verify with `aws bedrock list-foundation-models` / `list-inference-profiles --region <r>` as decided in Phase 0 item 10, and never hard-code an unverified id.
2. `app/models.py`: `make_model(model_id: str, max_tokens: int) -> strands Model` — the **single** factory: provider switch → `AnthropicModel(client_args={"api_key": ...}, model_id=..., max_tokens=...)` or `BedrockModel(model_id=..., region_name=..., max_tokens=...)`. Also `tiers() -> {"strong": ..., "fast": ...}` for registration with tokenomics.
   - **`FAKE_LLM=true` (defined here, used by tests and keyless demos):** `make_model` returns a deterministic stub Strands model that follows a scripted plan (orchestrator calls research → analyst, and writer only if the message asks to save) and reports synthetic usage (including cache tokens when caching is enabled on it). Model ids are `fake-strong` / `fake-fast`. the price table already carries two clearly marked **synthetic** entries for these ids (`synthetic: true`, see B6; "demo only, not real prices"); when any synthetic price is used the Tokenomics tab shows a violet "SYNTHETIC DATA" banner and the Research tab chip reads "FAKE LLM". This is the only place real-looking numbers may be invented, and they must never be mistaken for real ones.
3. `app/prompts.py`: one constant per agent.
   - **Orchestrator prompt must be genuinely large and stable (≈1,500–2,500 tokens)** — role, tool-use policy (when to call research/analyst/writer; only call writer if the user explicitly asks to save/export), output format spec for the product brief (sections, table schema), quality rules (never invent prices; cite vendor names only if present in research results; state "not found" otherwise), tone, and clarifying-question policy. **Reason:** prompt caching only engages above the provider's minimum prefix size (minimums differ per model and generation — third-party reports range from 512 to 4,096 tokens — so verify in the Anthropic prompt-caching docs for each model you use and record it in `API_VERIFICATION.md`; if the worker model's minimum is larger than the worker prompts, caching legitimately does nothing for workers and the UI will show exactly that), so a tiny prompt would make the caching demo show nothing. The content must be genuinely useful, not filler. **Put nothing dynamic (dates, ids) in system prompts** — dynamic content breaks the cache prefix.
   - Research agent: formulate 2–4 queries per product (overview, features, manufacturers/brands, price/vendors), call `ddg_search`, return raw notes with source URLs. No analysis.
   - Analyst agent: turn raw notes into a structured brief: **Good features**, **Manufacturers**, **Price range (starting / ending)**, **Vendors table** (vendor, price quote, features/notes, source URL). Missing data → `not found`. No invention.
   - Writer agent: write the given markdown content to a file when asked, via `write_md_file`.
4. `app/tools/search.py`: `@tool ddg_search(query: str, max_results: int = 6) -> str` using `ddgs`. Returns compact text (title, url, snippet) — **deliberately not pre-trimmed beyond the snippet** (the tokenomics cap pattern is supposed to do that job). Handle rate-limit/empty results with a short message string, no exceptions.
5. `app/tools/files.py`: `@tool write_md_file(filename: str, content: str) -> str`. Sandbox: sanitize to `[a-zA-Z0-9._-]`, force `.md`, resolve inside `OUTPUT_DIR`, refuse path traversal, refuse overwrite unless suffixed with a counter. Return the relative path.
6. `app/agents/specs.py`: `AgentSpec` dataclass + the four specs (data only).
7. `app/agents/factory.py`: `build_agent(spec) -> Agent` and `agent_tool(spec) -> callable` (DRY wrapper factory). **Sub-agent tools create a fresh stateless `Agent` per call** (`callback_handler=None`), pass the task string, return `str(result)`. The wrapper function's `__name__` and docstring come from the spec so the orchestrator's tool list reads naturally (`research_product`, `analyze_findings`, `write_markdown_report`).
8. `app/agents/orchestrator.py`: `build_orchestrator() -> Agent` (one per chat session; keeps conversation history in memory).
9. `app/service.py`: `ResearchService` holding `dict[session_id, Agent]` (lock-protected). `chat()` does: get/create orchestrator → `with tk.session(session_id): answer = str(orch(message))` → catch `BudgetExceeded` and return a friendly `error` string naming the limit that tripped → return `ChatResult` with `turn=tk.last_turn(session_id)`. Catch other exceptions into `error` (log with traceback, no secrets).
   - **Import tokenomics guardedly:** `try: import tokenomics_kit as tk except ImportError: tk = None` so the app also runs without the library (demonstrates plug-and-play both ways). With `tk is None`, `session` is a no-op and `turn=None`.

**Acceptance checks:**
- `pytest tests/` with a **fake model** (no network) verifies: orchestrator delegates to workers in the right order for "research X"; Writer is **not** called unless the message asks to save; `write_md_file` blocks `../../etc/passwd`; session isolation (two sessions never share history); app works with `tk=None`.
- Manual smoke (with a real key, documented in README): ask "Research the Sony WH-1000XM5 headphones" → structured brief with the four sections.

---

## PHASE 5 — Gradio UI (two tabs), Splunk-token-meter-inspired

**Entry:** `app/main_local.py`. Responsibilities: load `.env`, **call `tk.start(app_name="product-research", tiers=models.tiers())` before building any agent**, create `ResearchService`, build `gr.Blocks`, launch on `127.0.0.1:7860`. Register `atexit` + `SIGINT/SIGTERM` handlers that call `tk.stop()`, close Gradio, and (if configured) wipe `outputs/`. Default flag preset at startup: `baseline`.

### Visual language (apply to the whole UI)
- Dark theme by default, tokens defined once as CSS variables in one `CSS` string (bg `#0f1419`, surface `#171e26`, border `#263241`, text `#e6edf3`, muted `#8b9bb0`; accents: **cyan `#22d3ee`** = tokens, **green `#34d399`** = savings/good, **amber `#fbbf24`** = warning/unpriced, **red `#f87171`** = blocked/over budget, **violet `#a78bfa`** = cache).
- KPI cards rendered through **one** helper `kpi_card(label, value, sub=None, tone="neutral")` returning HTML (DRY).
- "Honest numbers": every estimate has a small "est." tag; unknown shows `—` with a tooltip "not reported / unpriced". Never `0` for unknown.

### Tab 1 — Research
- `gr.Chatbot(type="messages")`, textbox, **Send**, **New session** button, a read-only chip showing `session_id` and current provider + model names.
- Three example prompts (clickable): a headphone, a robot vacuum, a standing desk.
- While working show a status line "Orchestrating… (research → analyst)".
- **Under every answer**, a one-line **turn badge** from `ChatResult.turn`: `this turn · 14.2k tokens (in 11.8k / out 2.4k) · cache hit 61% · 5 model calls · $0.0123 est.`; unpriced → `$ —`. This is the bridge between the chat and the Tokenomics tab. Next to the badge add a **"Turn details"** accordion (from `tk.turn_detail`): (1) the agent tree table — agent, model, tier, tokens in/out/cache r/w, model calls, tool calls, latency, cost — indented by depth; (2) **"Where do the tokens go?"** stacked bar from `input_breakdown_json` (labelled *estimated*); (3) the **control events that fired in this turn** as chips (e.g. `tool_truncate ×3 · 18.4k chars removed (est. 4.6k tokens)`, `routing_override research→fast`, `cache_enabled orchestrator`), each expandable to its `detail_json`; (4) the flag state used for this turn.
- Errors (including `BudgetExceeded`) render as a red notice naming the limit, e.g. "Stopped by tokenomics: session budget $0.50 reached ($0.51 spent)".

### Tab 2 — Tokenomics (rendered by the **library**: `render_tokenomics_tab()`)
Auto-refresh with `gr.Timer(refresh_seconds)`. Use inner sub-tabs; every number comes from `snapshot()`/views.

1. **Overview** — KPI cards: *Spend (est.)*, *Tokens*, *Output per $*, *Cache hit ratio*, *Context load*, *Cache savings $*, *Turns*, *Blocked calls*. **Price status chip** next to the title: `prices: fresh · fetched <date> · expires <date>` (green), `expired — using cached prices` (amber), `seed prices (offline)` (amber), `SYNTHETIC DATA` (violet) — from `tk.snapshot()['price_status']`. Banner if any model used in this process is unpriced (amber). Below: cost-over-time line and a "cost by agent" bar (all one colour per pillar; keep it simple), then the **Savings ledger** table from `v_savings_ledger` (two separate totals: *measured* and *estimated*; `not_quantified` rows show their evidence counters) and the **Context growth per cycle** line chart from `v_context_growth` (one line per agent for the selected turn).
2. **Sessions** — table from `v_session_summary` (session, turns, tokens, cost, cache hit, output/$), row select shows that session's per-turn table (`v_turns`) with expandable per-agent rows (`usage_events`) — shows the orchestrator → worker tree with indentation by `depth`.
3. **Agents & Models** — `v_agent_summary` and `v_model_summary`: spend share bars, invocations, avg model calls per invocation. Highlight the "who is expensive" agent.
4. **Efficiency** — the four signals as a mini-table with direction hints (Output/$ ↑ better, Reasoning ratio n/a unless reported, Context load ↓ better, Cache hit ↑ better) per session, plus a "what would help" hint list generated by **simple rules** (e.g., `cache_hit_ratio` NULL or < 0.1 and flag off → "enable prompt caching"; one agent > 60% of cost → "consider routing/capping that agent"; avg tool results > N chars → "enable tool_result_cap"). Rules live in one list in `report.py`.
4b. **Feature Impact** (the "prove it" page) — **one card per B4 flag, all eight always visible**, grouped under *Observe / Optimize / Govern* headers. Each card, from `v_feature_impact`, shows in this order: (1) header with the flag name, one-line description, a **status pill** ON/OFF and "since hh:mm:ss"; (2) **What it did** — the counters from the B4a row (e.g. truncations, chars removed, window trims and messages dropped, routing overrides, cap applications, blocks, loop breaks, cache writes/reads); (3) **Effect** — tokens and dollars with a **Measured / Estimated / Not quantified** tag on every figure (no figure without a tag); (4) **Risk signals** — amber/red chips for the B4a risk column, with plain-English text ("3 answers hit the output cap", "tool output cut by more than 50% 2 times"); (5) **Evidence** — table of the latest 20 control events for that flag with `detail_json` expanded into columns; (6) a small "How this is computed" disclosure quoting the metric definition. Budget card includes the live $/token **gauge** per session; caching card includes the gross-saving / write-premium / net-saving breakdown; routing card shows cost per tier plus the counterfactual; tool-cap card shows the top-10 largest tool outputs; output-cap card shows utilisation per agent. If a flag is OFF the card still renders with "OFF — no evidence recorded" plus the last known counters, never an empty box. Also show a **Pillar scorecard** strip at the top (Observe / Optimize / Govern, each = number of features ON of total, and the net measured + estimated savings).
5. **Controls** — checkboxes for each boolean flag (grouped by pillar: Observe / Optimize / Govern, with the one-line description from the registry), number inputs for caps (`session_usd_cap`, `session_token_cap`, `turn_model_call_cap`, `tool_result_chars`, `window_messages`), preset buttons **Baseline** / **Optimized**, and an **Activity log** table (`control_events`, newest first). Flag changes apply to the **next** turn (show that text). Add a **Prices** card: status, origin, fetched/expires timestamps, TTL (read-only, from `.env`), the active rate table, and a **Refresh prices now** button calling `tk.refresh_prices()` (shows success or the failure reason).
6. **A/B Benchmark** — textbox of 1–3 prompts (default: the three examples), two preset dropdowns (A = baseline, B = optimized), **Run benchmark** button (shows a cost warning "this makes real LLM calls"), result card: A vs B tokens, model calls, cost, cost per turn, **% saving**, verdict text, and the honesty note. The host passes its `run` callable to `render_tokenomics_tab(run=service_run)`; if no `run` is passed the tab hides this sub-tab (so the library works in apps that do not wire it).
7. **Raw events** — `usage_events` and `control_events` tables with a "Download CSV" button (generate in memory with `gr.DownloadButton` from a temp string — if Gradio requires a file path, create it with `tempfile` and delete it on next refresh; document the exception to the "no files" rule in API_VERIFICATION.md).

**Acceptance checks:**
- `python -m app.main_local` starts, both tabs render, no console errors.
- With a fake model env flag `FAKE_LLM=true` (defined in Phase 4, `app/models.py`), a full chat turn updates the Tokenomics tab within `refresh_seconds`.
- Toggling a flag in Controls writes an Activity-log row and changes behaviour on the next turn.
- After a `FAKE_LLM` run with the **optimized** preset, **all eight** Feature Impact cards show status, counters, a tagged effect value, and at least one evidence row (use a scripted fake scenario that triggers every feature: a large tool output, enough turns to trim the window, a routed worker, a cap hit, a low budget, and a looping agent). With the **baseline** preset all cards render as OFF with no errors.
- No number in the UI lacks a Measured / Estimated / Not-quantified tag where B4a requires one.
- Ctrl+C leaves no `*.duckdb` and no new files except `outputs/` deliverables and the price cache file.

---

## PHASE 6 — AgentCore entry, Dockerfile, publish scripts

### 6.1 `app/agentcore_entry.py`
- `tk.start(...)` (same call), build the same `ResearchService`.
- `app = BedrockAgentCoreApp()`; `@app.entrypoint def invoke(payload, context)`:
  - `payload = {"action": "chat" | "tokenomics" | "reset", "prompt": str}` (default `chat`).
  - Session id = AgentCore runtime session id from `context` (verified in Phase 0); fall back to `payload.get("session_id", "default")`.
  - `chat` → `ResearchService.chat` → return `{"answer", "turn", "error"}`.
  - `tokenomics` → `{"report": tk.report(session), "snapshot": tk.snapshot()}` (this runtime session only; see the note in docs).
  - `reset` → clear that session.
- Default flag preset at startup controlled by env `TOKENOMICS_PRESET` (`baseline`|`optimized`, default `optimized` in the container).
- Force `LLM_PROVIDER=bedrock` unless explicitly overridden; set `TOKENOMICS_LOG_EVENTS=true` in the container so usage events reach CloudWatch Logs.
- `app.run()` (port 8080, routes `/invocations`, `/ping` — verified).

### 6.2 `deploy/Dockerfile`
- Base: `python:3.12-slim`, built for **linux/arm64** (AgentCore Runtime requirement — verify in current docs). Non-root user. `PYTHONUNBUFFERED=1`.
- Copy `libs/tokenomics_kit` and `app` and `pyproject.toml`; `pip install --no-cache-dir ./libs/tokenomics_kit .` (Gradio is **not** needed in the container; the `[ui]` extra is not installed).
- `EXPOSE 8080`; `CMD ["python","-m","app.agentcore_entry"]`.
- Add `.dockerignore` (venv, .git, outputs, tests, docs, `.env`).

### 6.3 `deploy/publish.sh` (bash) and `deploy/publish.ps1` (PowerShell) — **identical behaviour, identical flags, identical output wording**
Parameters (flags in bash, parameters in PS): `--region/-Region`, `--name/-Name` (AgentCore runtime name; must match `[a-zA-Z][a-zA-Z0-9_]{0,47}` — validate and explain), `--repo/-Repo` (ECR repo, default `tokenomics-demo`), `--role-arn/-RoleArn` (optional; if absent create/reuse role `<name>-agentcore-role` from `deploy/iam/*.json`), `--tag/-Tag` (default: `git rev-parse --short HEAD` or timestamp), `--preset/-Preset` (`baseline`|`optimized`), `--local-only/-LocalOnly` (build + run container locally on port 8080 and curl `/ping`, no AWS writes), `--dry-run/-DryRun` (print every command, execute none), `--yes/-Yes`.

Steps (print a numbered progress line for each, stop on the first error with a clear hint; bash: `set -euo pipefail`; PS: `$ErrorActionPreference='Stop'` and check `$LASTEXITCODE` after every native command):
1. Check prerequisites: `aws` (v2), `docker` with `buildx`, credentials (`aws sts get-caller-identity`, print account id and region, **never** secrets).
2. Create the ECR repository if missing (scan-on-push enabled); `aws ecr get-login-password | docker login`.
3. Build and push: `docker buildx build --platform linux/arm64 -f deploy/Dockerfile -t <acct>.dkr.ecr.<region>.amazonaws.com/<repo>:<tag> --push .`
4. IAM role (if not supplied): trust policy for `bedrock-agentcore.amazonaws.com` (with `aws:SourceAccount` condition); permissions: Bedrock `InvokeModel`/`InvokeModelWithResponseStream` (bedrock-runtime) **or** `bedrock-mantle:CreateInference` on the allowed model ARNs (mantle) — whichever surface Phase 0 item 10 selected, scoped to the model ARNs in use, ECR pull (`GetAuthorizationToken`, `BatchGetImage`, `GetDownloadUrlForLayer`), CloudWatch Logs write, X-Ray put, CloudWatch `PutMetricData`. Wait for IAM propagation (short sleep + retry on create).
5. Create the runtime if no runtime with that name exists, else **update** it (list → find by name → `update-agent-runtime`, which needs the artifact, role and network config re-supplied): use `aws bedrock-agentcore-control create-agent-runtime` / `update-agent-runtime` with `containerConfiguration={containerUri=...}`, `networkConfiguration={networkMode=PUBLIC}`, and `environmentVariables` (`LLM_PROVIDER=bedrock`, `AWS_REGION`, `ORCHESTRATOR_MODEL`, `WORKER_MODEL`, `TOKENOMICS_PRESET`, `TOKENOMICS_LOG_EVENTS=true`, `TOKENOMICS_PRICES_PATH=/tmp/tokenomics/prices.yaml`, `TOKENOMICS_PRICES_TTL_DAYS`). **Verify the exact subcommands/parameter names with `aws bedrock-agentcore-control <cmd> help` in Phase 0 and record them.**
6. Poll `get-agent-runtime` until `READY` (timeout 10 min, print status), or fail with the reason.
7. Print: runtime ARN, log group hint, and two ready-to-copy test commands (chat and `action: tokenomics`) using `aws bedrock-agentcore invoke-agent-runtime` (verify syntax; payload must be JSON-encoded correctly for **both** bash and PowerShell quoting — test the quoting).
- If `LLM_PROVIDER=anthropic` is requested for the deployed runtime, **refuse by default** with a message recommending Bedrock or Secrets Manager; allow only with `--allow-anthropic-key` and warn that env vars are visible to anyone who can describe the runtime.

**Acceptance checks:**
- `./deploy/publish.sh --dry-run --name demo_agent --region us-east-1` and the `.ps1` equivalent print the **same sequence** of steps and the same command lines (diff them in a test script using normalised output).
- `shellcheck deploy/publish.sh` clean (or documented exceptions). PowerShell script passes `Invoke-ScriptAnalyzer` if available.
- `--local-only` builds and `/ping` returns healthy (document if Docker is unavailable in the generation environment and state this clearly).
- Invalid runtime names are rejected before any AWS call.

---

## PHASE 7 — Documentation (heavy weight on tokenomics)

Write all docs in Markdown with **Mermaid** diagrams. **Every diagram must be coloured** using the fixed palette below. Diagrams must render on GitHub (use `classDef` + `class` or `style` for flowcharts, `rect rgb(...)` blocks and coloured `box` groupings for sequence diagrams). Add a legend under each diagram.

**Palette (use exactly):**

| Layer / role | Colour | Hex |
|---|---|---|
| Presentation (Gradio, AgentCore HTTP) | cyan | `#0891B2` (text white) |
| Application / service | blue | `#2563EB` (white) |
| Agents | violet | `#7C3AED` (white) |
| **Tokenomics library** | green | `#059669` (white) |
| Data (DuckDB, in-memory) | amber | `#D97706` (white) |
| External: LLM providers | red | `#DC2626` (white) |
| External: DuckDuckGo / tools | pink | `#DB2777` (white) |
| Build & deploy (Docker, ECR, AgentCore) | slate | `#475569` (white) |
Sequence-diagram swim-lane tints (light): blue `rgb(219,234,254)`, green `rgb(209,250,229)`, amber `rgb(254,243,199)`, red `rgb(254,226,226)`, violet `rgb(237,233,254)`.

**Files and required contents:**

1. `01-concept.md` — The problem (why agent token cost compounds: loops, delegation, growing context, retries), the **three pillars** (Observe / Optimize / Govern) and how this demo maps to the AWS framework (a table: AWS framework element → this demo's equivalent → deliberate simplification, e.g. EventBridge/DynamoDB control plane → in-memory DuckDB, usage plans → session budget, LLM judge routing → rule-based routing, benchmarks → `ab_compare`). Glossary (input/output/cache-read/cache-write tokens, context load, cache hit ratio, output per dollar, loop breaker, soft budget). The "naive app + one line" story. What the demo is **not** (not multi-tenant, not persistent, not production governance).
2. `02-architecture.md` — **Colour layer diagram** (top to bottom: Presentation → Application/Service → Agents → **Tokenomics library (the injected cross-cutting plane, drawn as a vertical band on the side crossing the layers)** → Data → External). A second diagram: library internals (Injector → Hooks {Meter, Patterns, Governance} → Store → Views → UI tab). A third: deployment topology (local vs AgentCore, with the note that deployed runtime sessions are isolated, so analytics are per runtime session). A decisions table (ADR-style, 8–10 rows: why hooks, why per-invocation deltas, why in-memory DuckDB, why rule-based routing, why stateless workers, why soft budgets, why library has zero app imports…).
3. `03-sequences.md` — coloured sequence diagrams, each followed by a numbered walk-through: (a) startup & injection (`tk.start` → patch `Agent.__init__` → agents created get hooks); (b) one chat turn with nested agents and metering (user → Gradio → Service → Orchestrator → Research(+DDG) → Analyst → [Writer] → answer, with BeforeInvocation/AfterInvocation/Model/Tool hook events and the DuckDB inserts shown); (c) prompt-caching effect across two turns (first writes cache, second reads); (d) budget breach (BeforeModelCall → store totals → raise → Service → UI notice); (e) flag toggle from the UI to next-turn effect; (f) A/B benchmark; (g) AgentCore invocation (client → runtime → entrypoint → service → library → CloudWatch JSON line); (h) publish flow (script → ECR → IAM → runtime → READY).
4. `04-data-model.md` — Mermaid `erDiagram` (coloured via `%%{init}%%` theme variables where possible), full DDL reference, every view with its purpose, every metric definition (**B5** verbatim), NULL semantics, example queries a presenter can run, and how `cost_no_cache` yields the "savings from caching" number.
5. `05-file-by-file.md` — for **every file in the repo** a block: *Purpose (one sentence)*, *Key types/functions*, *Reads/Writes*, *Called by*, *Flags/config it honours*, *Why it is small/DRY*. Library files first, in dependency order. Concise, scannable, no marketing language.
6. `06-tokenomics-patterns.md` — **the heart of the docs.** For each of the 8 flags: *The cost problem* (with the mechanism in tokens, e.g. "orchestrator re-sends a 2k-token system prompt on every loop cycle"), *What the library does* (code location), *How to see it in the UI* (which card in **Feature Impact** and which metric moves, quoting the B4a evidence keys and the Measured/Estimated/Not-quantified label), *Expected direction of change* (qualitative; **do not quote invented numbers**), *Trade-offs and risks* (e.g. truncation can drop facts; windowing can lose early context; routing can lower quality; caching has minimum prefix sizes, 5-minute TTL, and cache writes cost more than normal input), *Anti-patterns* (dynamic content in system prompt, huge tool outputs, stateful workers). Add a short **"Reading the numbers honestly"** section: Claude 4.7+ models use a newer tokenizer (~30% more tokens for the same text than older models), so token counts are not comparable across model generations; Haiku 5.5 is priced by prompt length (over 100,000 tokens per request costs more) and the library approximates the tier per invocation (`cost_approx`); cache writes are priced at the 5-minute rate unless the provider reports a split; prices come from a cached copy that refreshes on start when older than `TOKENOMICS_PRICES_TTL_DAYS` (default 2) — include a diagram of that refresh flow in `03-sequences.md` (add it to the list there as sequence (i)). End with a "Which pattern first?" decision list and a "Further patterns not implemented" list (LLM-judge routing, summarizing conversation manager, shared persistent metrics store with EventBridge+DynamoDB, per-user usage plans, throttling).
7. `07-deployment.md` — local run (both providers), container local run, publish scripts usage with an options table, IAM explanation line by line, how to invoke the runtime, how to read tokenomics from CloudWatch (`TOKENOMICS_EVENT` JSON lines; one sample Logs Insights query), cleanup commands (delete runtime, ECR repo, role), cost warning, security notes (no keys in images; Anthropic key discouraged on AgentCore).
8. `08-demo-playbook.md` — a 10-minute talk track: (1) show naive baseline run of prompt 1, (2) Tokenomics tab walk-through, (3) toggle `tool_result_cap` and `model_routing`, rerun, (4) enable `prompt_caching`, ask a follow-up in the **same session** within 5 minutes to show cache reads, (5) set a $0.05 budget and show the block, (6) run A/B benchmark, (7) the "one line" integration reveal using `examples/minimal_app.py`. Include "if something goes wrong" tips (unpriced models, cache below minimum size, rate limits from DuckDuckGo).
9. Update root `README.md` (what/why, 3-command quickstart for each provider, tab screenshots placeholders, links to docs) and `.env.example` (all variables with comments, no real values) — including `TOKENOMICS_PRICES_TTL_DAYS=2`, `TOKENOMICS_PRICES_REFRESH=auto`, `TOKENOMICS_PRICES_PATH`, `TOKENOMICS_BEDROCK_ENDPOINT=global`, and `.gitignore` entries for `.env` and `.tokenomics/`.

**Acceptance checks:**
- All Mermaid blocks parse (validate with `mmdc` from `@mermaid-js/mermaid-cli` if available, otherwise lint by eye and state it).
- Each diagram uses the palette and has a legend.
- `05-file-by-file.md` lists **every** tracked source file (verify with a script comparing `git ls-files` to the doc and print missing ones — fix until none are missing).
- No invented price/saving numbers anywhere in the docs.

---

## PHASE 8 — Final verification & hardening

Run and report **actual outputs**:
1. `ruff format --check . && ruff check .`
2. `pytest -q` (library tests + app tests). Target: all green, no network, no real keys.
3. **Wipe test:** start the app (fake LLM), chat, stop it; assert no new files beyond `outputs/` deliverables and the price cache file (script this); assert the cache file contains no session ids or prompts.
4. **Portability test:** copy `libs/tokenomics_kit` into a fresh venv together with `examples/minimal_app.py` only, install, run → usage row exists.
5. **Both providers smoke** (if keys available): `LLM_PROVIDER=anthropic` and `LLM_PROVIDER=bedrock`, one turn each; the Tokenomics tab shows tokens and (if prices filled) dollars for both. If a provider does not report cache tokens, UI must show `n/a`, not `0`.
6. Re-read **Hard rules A4** and tick each off in a `docs/CHECKLIST.md` with evidence (file/line or command output).
7. List known limitations honestly (agents created before `start()`; per-process store; AgentCore runtime sessions isolated; soft budget; unpriced models; DuckDuckGo rate limits; estimates vs invoice).

---

# PART D — Quick reference for the human (not for the model)

- **Prices** are pre-filled from the official Anthropic page (retrieved 2026-12-16) and auto-refreshed into `.tokenomics/prices.yaml` on start when older than `TOKENOMICS_PRICES_TTL_DAYS` (default 2, set it in `.env`). Bedrock values are derived (global = list price, regional +10%); confirm against the AWS pricing page before quoting externally.
- Model ids: Anthropic direct uses names like `claude-sonnet-5-5`; for Bedrock use the inference-profile ids from your console.
- Caching needs a large, stable prefix; if "cache write" stays empty, the system prompt is below the provider minimum.
- Cheaper models tend to fail on: hook API details (Phase 0 exists to stop this), PowerShell quoting of JSON (test it), and "just one more feature" (Hard rule 5).
- Suggested split across models: Phase 0–2 on the strongest model you can afford (it is the riskiest part); Phases 4–6 and 7 are well suited to cheaper models.
