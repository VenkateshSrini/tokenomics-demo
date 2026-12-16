# 06 Tokenomics patterns

| Flag | Mechanism | Evidence |
|---|---|---|
| cache | Strands `CacheConfig(strategy="auto")` on Anthropic/Bedrock models; skipped (`below_min`) under 512-token prefix | cache read/write columns, `cache_enabled` event |
| tool_result_cap | `AfterToolCallEvent` truncates to `tool_result_chars` (head 70% + tail) | `tool_result_capped` event |
| window | wraps `apply_management`, `window_messages` | `window_applied` |
| routing | `model.update_config(model_id=...)` to the cheap tier for workers | `model_routed` |
| output_cap | `max_tokens` lowered; `MaxTokensReachedException` handled | `v_output_cap_util` |
| budget | `session_usd_cap`, `session_token_cap` incl. in-flight spend | `BudgetExceeded` + blocked row |
| loop_breaker | `turn_model_call_cap` / repeated tool calls | `LoopBreak` |
| feature events | observability of all of the above | `control_events` |

Presets: `baseline` (all off) and `optimized` (all on). Savings numbers shown in the UI are computed from recorded usage and are estimates.
