# 03 Sequences

**a. Start-up**
```mermaid
sequenceDiagram
  participant M as main_local
  participant T as tk.start
  participant P as pricing_refresh
  M->>T: start(app_name, tiers)
  T->>P: ensure_fresh (seed → cache → fetch if stale)
  T->>T: install injector (patch Agent.__init__/__call__/invoke_async)
  T-->>M: handle (store, flags)
```
**b. A chat turn**
```mermaid
sequenceDiagram
  participant U as UI
  participant S as Service
  participant A as Agent (hooked)
  participant G as Governance
  participant Mt as Meter
  U->>S: chat(prompt)
  S->>A: orchestrator(prompt) in tk.session()
  A->>G: BeforeModelCall (budget, loop)
  A->>A: model call (routing, output cap, cache applied)
  A->>A: tool call → AfterToolCall (cap result)
  A->>Mt: AfterInvocation (usage → priced rows)
  A-->>S: result
  S-->>U: reply + turn badge
```
**c. Budget exceeded** – governance raises `BudgetExceeded` in `BeforeModelCall`; Strands may wrap it in `EventLoopException`; the injector unwraps it; the service shows a friendly error; a blocked usage row is stored.
**d. Loop break** – same path with `LoopBreak` when model calls in a turn exceed `turn_model_call_cap` or identical tool calls repeat.
**e. Flag toggle** – `tk.flags.set(...)` → `FlagSet` recorder → `flag_state` + control event.
**f. A/B benchmark** – `ab_compare` runs the same prompts with flags off/on, restores flags in `finally`, returns the `v_bench_compare` row with verdict and honesty note.
**g. Price refresh** – `ensure_fresh`: needs_refresh (earlier of file `expires_at` and `fetched_at+TTL`) → fetch pricing `.md` → `parse` (header-mapped) → `validate` → `write_atomic`; on failure keep cache/seed and record a control event.
**h. AgentCore invoke** – POST `/invocations` → `handle(payload)` with `chat`/`tokenomics`/`reset`; GET `/ping`.
**i. Shutdown** – atexit/signal → `tk.stop()` closes the store.
