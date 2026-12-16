# 10 Library guide: tokenomics-kit

```python
import tokenomics_kit as tk
tk.start(app_name="my-app", tiers={"strong": "claude-sonnet-5-5", "cheap": "claude-haiku-5-5"})
# build and use Strands agents as usual
with tk.session("user-42"):
    agent("hello")
print(tk.report())
```
* Install: `uv pip install -e libs/tokenomics_kit[ui,dotenv]`.
* Flags: `tk.flags.set("cache", True)`, `tk.flags.preset("optimized")`; params via `TOKENOMICS_*` env vars.
* Errors: catch `tk.BudgetExceeded` / `tk.LoopBreak`.
* UI: `from tokenomics_kit.ui import render_tokenomics_tab` inside a Gradio `Blocks`.
* Env: see `.env.example`. Hooks are fail-soft: metering errors never break your agent.
