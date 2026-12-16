# Checklist (A4 hard rules, evidence)

| Rule | Status | Evidence |
|---|---|---|
| Keys only from env/`.env`, never logged | done | `app/config.py`, `.gitignore` has `.env`, `.env.example` empty |
| Library has no app imports | done | `tests/` portability test, `examples/minimal_app.py` |
| One-line integration | done | `tk.start(...)` in `main_local.py` |
| Honest numbers (`n/a` for unreported) | done | `ui/components.py`, `v_cache_savings` filter |
| Compiles/lints | done | `ruff check .` clean |
| Tests | done | 64 passed (offline, FAKE_LLM) |
| uv used | done | README, Dockerfile |

## Known limitations (not verified)
* No live Anthropic/Bedrock call (no keys in the build environment).
* Docker image build / container `/ping` not run (daemon off).
* shellcheck and PSScriptAnalyzer not installed (`bash -n` and PowerShell parser pass).
* Bedrock Haiku 5.5 id follows the Sonnet pattern; verify in your console.
* Graceful Ctrl+C shutdown path not exercised in smoke tests.
