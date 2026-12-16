# 04 Data model

DuckDB, in-memory by default. Tables and views live in `store_sql.py` (single source). Tables: `sessions`, `usage_events`, `model_call_events`, `control_events`, `benchmark_runs`, plus helper `flag_state`.
Extras vs. the pack: `usage_events.cache_read_saving_usd`, `cache_write_premium_usd`; view `v_output_cap_util`.

Views: `v_session_summary`, `v_agent_summary`, `v_cache_savings` (GROUPING SETS; `'*'` = all sessions), `v_feature_impact`, `v_savings_ledger`, `v_bench_compare`.

Metric definitions follow pack B5. Key rules:
* `input_tokens_excl_cache` = `inputTokens − (cache_read + cache_write)` when the provider folds cache into input (`in+out==total`).
* Cache fields stay `NULL` when unreported → UI shows `n/a`, never 0.
* Cost is computed only by `pricing.cost`; it returns `(cost, no_cache_cost, approx)`.
* Price source: Anthropic pricing page as `.md` (parsed by header text), seed in `prices.seed.yaml`, cached at `TOKENOMICS_PRICES_PATH` (no session ids or prompts stored).
