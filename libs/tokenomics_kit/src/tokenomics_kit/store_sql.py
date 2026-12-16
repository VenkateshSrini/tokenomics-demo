"""DuckDB DDL and view definitions. One SQL definition per metric; the UI only selects from views."""

from __future__ import annotations

from .flags import FLAGS

TABLES = [
    """CREATE TABLE sessions(
  session_id VARCHAR PRIMARY KEY, user_id VARCHAR, label VARCHAR, app_name VARCHAR,
  started_at TIMESTAMP, last_seen_at TIMESTAMP, run_tag VARCHAR)""",
    """CREATE TABLE usage_events(
  event_id VARCHAR PRIMARY KEY, ts TIMESTAMP,
  session_id VARCHAR, turn_id VARCHAR,
  invocation_id VARCHAR, parent_invocation_id VARCHAR, depth INTEGER,
  agent_name VARCHAR, provider VARCHAR, model_id VARCHAR, tier VARCHAR,
  input_tokens BIGINT, output_tokens BIGINT,
  cache_read_tokens BIGINT, cache_write_tokens BIGINT,
  total_tokens BIGINT,
  model_calls INTEGER, tool_calls INTEGER, latency_ms BIGINT,
  ctx_messages_start INTEGER, ctx_messages_end INTEGER,
  input_breakdown_json VARCHAR, cost_if_strong_usd DOUBLE,
  cost_usd DOUBLE, cost_no_cache_usd DOUBLE, cost_approx BOOLEAN,
  priced BOOLEAN, status VARCHAR,
  stop_reason VARCHAR, flags_json VARCHAR,
  cache_read_saving_usd DOUBLE, cache_write_premium_usd DOUBLE)""",
    """CREATE TABLE control_events(
  event_id VARCHAR PRIMARY KEY, ts TIMESTAMP, session_id VARCHAR, agent_name VARCHAR,
  kind VARCHAR, detail_json VARCHAR)""",
    """CREATE TABLE benchmarks(
  bench_id VARCHAR, ts TIMESTAMP, label VARCHAR, variant VARCHAR,
  session_id VARCHAR, flags_json VARCHAR, prompt_count INTEGER)""",
    """CREATE TABLE model_call_events(
  call_id VARCHAR PRIMARY KEY, ts TIMESTAMP, session_id VARCHAR, turn_id VARCHAR, invocation_id VARCHAR,
  agent_name VARCHAR, model_id VARCHAR, cycle_index INTEGER,
  input_tokens BIGINT, output_tokens BIGINT, cache_read_tokens BIGINT, cache_write_tokens BIGINT,
  latency_ms BIGINT, stop_reason VARCHAR, tools_requested VARCHAR)""",
    "CREATE TABLE flag_state(flag VARCHAR PRIMARY KEY, value VARCHAR, since TIMESTAMP)",
]

# Cost is NULL (shown as a dash) as soon as one contributing row is unpriced.
COST = "CASE WHEN COUNT(*) FILTER (WHERE priced IS NOT TRUE) = 0 THEN SUM(cost_usd) END"
NOCACHE = "CASE WHEN COUNT(*) FILTER (WHERE priced IS NOT TRUE) = 0 THEN SUM(cost_no_cache_usd) END"
SIDE = "input_side_tokens"
HIT = (
    "CASE WHEN SUM(cache_read_tokens) IS NULL AND SUM(cache_write_tokens) IS NULL THEN NULL "
    f"ELSE COALESCE(SUM(cache_read_tokens), 0) * 1.0 / NULLIF(SUM({SIDE}), 0) END"
)
SUMS = f"""SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens,
  SUM(cache_read_tokens) AS cache_read_tokens, SUM(cache_write_tokens) AS cache_write_tokens,
  SUM({SIDE}) AS input_side_tokens, SUM(total_tokens) AS total_tokens,
  SUM(model_calls) AS model_calls, SUM(tool_calls) AS tool_calls,
  {COST} AS cost_usd, {NOCACHE} AS cost_no_cache_usd,
  COUNT(*) FILTER (WHERE priced IS NOT TRUE) > 0 AS has_unpriced,
  COALESCE(bool_or(cost_approx), FALSE) AS cost_approx"""


def _j(key: str, typ: str = "DOUBLE") -> str:
    return f"TRY_CAST(json_extract_string(detail_json, '$.{key}') AS {typ})"


def _flag_on(name: str) -> str:
    return f"json_extract_string(flags_json, '$.{name}') = 'true'"


def _ev(kind: str, expr: str = "COUNT(*)") -> str:
    return f"{expr} FILTER (WHERE kind = '{kind}')"


def _feature_impact() -> str:
    values = ", ".join(f"('{f.name}', '{f.pillar}', {i})" for i, f in enumerate(FLAGS))
    return f"""
WITH feats(feature, pillar, ord) AS (VALUES {values}),
u AS (
  SELECT COUNT(*) AS rows_recorded,
    SUM(cache_read_tokens) FILTER (WHERE cache_read_tokens IS NOT NULL OR cache_write_tokens IS NOT NULL) AS cr,
    SUM(cache_write_tokens) FILTER (WHERE cache_read_tokens IS NOT NULL OR cache_write_tokens IS NOT NULL) AS cw,
    SUM({SIDE}) FILTER (WHERE cache_read_tokens IS NOT NULL OR cache_write_tokens IS NOT NULL) AS side_c,
    SUM(cost_no_cache_usd - cost_usd) FILTER (WHERE priced AND (cache_read_tokens IS NOT NULL
        OR cache_write_tokens IS NOT NULL)) AS net,
    SUM(cache_read_saving_usd) AS gross, SUM(cache_write_premium_usd) AS prem,
    COUNT(*) FILTER (WHERE tier = 'fast') AS fast_n,
    COUNT(*) FILTER (WHERE tier IS NOT NULL) AS tier_n,
    SUM(cost_if_strong_usd - cost_usd) FILTER (WHERE tier = 'fast' AND cost_if_strong_usd IS NOT NULL
        AND cost_usd IS NOT NULL) AS cf,
    COUNT(*) FILTER (WHERE tier = 'fast' AND (stop_reason IN ('max_tokens', 'length') OR status = 'error')) AS fast_bad,
    COUNT(*) FILTER (WHERE {_flag_on("output_caps")} AND stop_reason IN ('max_tokens', 'length')) AS cap_hits,
    AVG(output_tokens) FILTER (WHERE {_flag_on("output_caps")}) AS avg_out_capped,
    AVG({SIDE} * 1.0 / NULLIF(model_calls, 0)) FILTER (WHERE {_flag_on("context_window")}) AS in_with,
    AVG({SIDE} * 1.0 / NULLIF(model_calls, 0)) FILTER (WHERE NOT {_flag_on("context_window")}) AS in_without
  FROM v_usage WHERE status <> 'blocked'),
c AS (
  SELECT {_ev("tool_truncate")} AS trunc,
    {_ev("tool_truncate", "SUM(" + _j("removed_chars") + ")")} AS chars,
    {_ev("tool_truncate", "SUM(" + _j("est_tokens_removed") + ")")} AS est_tok,
    {_ev("tool_truncate", "SUM(" + _j("est_usd_saved") + ")")} AS est_usd,
    COUNT(*) FILTER (WHERE kind = 'tool_truncate' AND {_j("removed_chars")} > 0.5 * {_j("original_chars")}) AS heavy,
    {_ev("window_applied")} AS trims, {_ev("window_applied", "SUM(" + _j("dropped") + ")")} AS dropped,
    {_ev("routing_override")} AS overrides, {_ev("output_cap_applied")} AS cap_apps,
    {_ev("budget_block")} AS blocks, {_ev("loop_break")} AS breaks, {_ev("meter_error")} AS merr,
    {_ev("cache_enabled")} AS c_on, {_ev("cache_unsupported")} AS c_unsup,
    COUNT(*) FILTER (WHERE kind = 'cache_enabled' AND {_j("below_min", "BOOLEAN")}) AS below_min,
    arg_max(detail_json, ts) FILTER (WHERE kind = 'budget_block') AS last_block
  FROM control_events),
t AS (SELECT AVG(model_calls) AS avg_calls, MAX(model_calls) AS max_calls FROM v_turns)
SELECT f.feature, f.pillar,
  CASE WHEN fs.value = 'true' THEN 'on' ELSE 'off' END AS status, fs.since,
  CASE f.feature WHEN 'metering' THEN u.rows_recorded WHEN 'prompt_caching' THEN c.c_on + c.c_unsup
    WHEN 'tool_result_cap' THEN c.trunc WHEN 'context_window' THEN c.trims WHEN 'model_routing' THEN c.overrides
    WHEN 'output_caps' THEN c.cap_apps WHEN 'budget_enforcement' THEN c.blocks ELSE c.breaks END AS events,
  CASE WHEN f.feature = 'metering' THEN u.rows_recorded END AS rows_recorded,
  CASE WHEN f.feature = 'metering' THEN c.merr END AS hook_failures,
  CASE WHEN f.feature = 'metering' THEN u.rows_recorded * 1.0 / NULLIF(u.rows_recorded + c.merr, 0) END AS coverage,
  CASE WHEN f.feature = 'prompt_caching' THEN u.cr END AS cache_read_tokens,
  CASE WHEN f.feature = 'prompt_caching' THEN u.cw END AS cache_write_tokens,
  CASE WHEN f.feature = 'prompt_caching' THEN COALESCE(u.cr, 0) * 1.0 / NULLIF(u.side_c, 0) END AS cache_hit_ratio,
  CASE WHEN f.feature = 'prompt_caching' THEN u.gross END AS gross_read_saving_usd,
  CASE WHEN f.feature = 'prompt_caching' THEN u.prem END AS write_premium_usd,
  CASE WHEN f.feature = 'prompt_caching' THEN u.net END AS net_saving_usd,
  CASE WHEN f.feature = 'prompt_caching' THEN c.below_min END AS below_min_events,
  CASE WHEN f.feature = 'prompt_caching' THEN c.c_unsup END AS unsupported_events,
  CASE WHEN f.feature = 'prompt_caching' THEN COALESCE(u.cw, 0) > 0 AND COALESCE(u.cr, 0) = 0 END AS wasted_writes,
  CASE WHEN f.feature = 'tool_result_cap' THEN c.trunc END AS truncations,
  CASE WHEN f.feature = 'tool_result_cap' THEN c.chars END AS chars_removed,
  CASE WHEN f.feature = 'tool_result_cap' THEN c.est_tok END AS est_tokens_removed,
  CASE WHEN f.feature = 'tool_result_cap' THEN c.est_usd END AS est_usd_saved,
  CASE WHEN f.feature = 'tool_result_cap' THEN c.heavy END AS heavy_truncations,
  CASE WHEN f.feature = 'context_window' THEN c.trims END AS window_trims,
  CASE WHEN f.feature = 'context_window' THEN c.dropped END AS messages_dropped,
  CASE WHEN f.feature = 'context_window' THEN u.in_with END AS avg_input_per_call_with,
  CASE WHEN f.feature = 'context_window' THEN u.in_without END AS avg_input_per_call_without,
  CASE WHEN f.feature = 'model_routing' THEN c.overrides END AS routing_overrides,
  CASE WHEN f.feature = 'model_routing' THEN u.fast_n * 1.0 / NULLIF(u.tier_n, 0) END AS fast_tier_share,
  CASE WHEN f.feature = 'model_routing' THEN u.cf END AS counterfactual_saving_usd,
  CASE WHEN f.feature = 'model_routing' THEN u.fast_bad END AS fast_tier_problem_calls,
  CASE WHEN f.feature = 'output_caps' THEN c.cap_apps END AS cap_applications,
  CASE WHEN f.feature = 'output_caps' THEN u.cap_hits END AS cap_hits,
  CASE WHEN f.feature = 'output_caps' THEN u.avg_out_capped END AS avg_output_tokens,
  CASE WHEN f.feature = 'budget_enforcement' THEN c.blocks END AS blocks,
  CASE WHEN f.feature = 'budget_enforcement' THEN c.last_block END AS last_block_detail,
  CASE WHEN f.feature = 'loop_breaker' THEN c.breaks END AS loop_breaks,
  CASE WHEN f.feature = 'loop_breaker' THEN t.avg_calls END AS avg_calls_per_turn,
  CASE WHEN f.feature = 'loop_breaker' THEN t.max_calls END AS max_calls_per_turn
FROM feats f LEFT JOIN flag_state fs ON fs.flag = f.feature CROSS JOIN u CROSS JOIN c CROSS JOIN t
ORDER BY f.ord"""


def _savings_ledger() -> str:
    return """
SELECT feature,
  CASE feature WHEN 'prompt_caching' THEN 'measured' WHEN 'model_routing' THEN 'estimated'
    WHEN 'tool_result_cap' THEN 'estimated' ELSE 'not_quantified' END AS basis,
  CASE feature WHEN 'prompt_caching' THEN cache_read_tokens WHEN 'tool_result_cap' THEN est_tokens_removed END
    AS tokens_saved,
  CASE feature WHEN 'prompt_caching' THEN net_saving_usd WHEN 'model_routing' THEN counterfactual_saving_usd
    WHEN 'tool_result_cap' THEN est_usd_saved END AS usd_saved,
  events AS evidence_count,
  CASE feature
    WHEN 'prompt_caching' THEN 'net = cost without cache - cost paid (read saving minus write premium)'
    WHEN 'model_routing' THEN 'same tokens priced at the strong tier minus actual cost'
    WHEN 'tool_result_cap' THEN 'removed chars / 4 priced at that agent input rate (single-send lower bound)'
    WHEN 'metering' THEN 'coverage only, no saving'
    ELSE 'effect not quantified in dollars; see evidence counters' END AS note
FROM v_feature_impact"""


VIEWS: dict[str, str] = {
    "v_usage": f"SELECT *, input_tokens + COALESCE(cache_read_tokens, 0) + COALESCE(cache_write_tokens, 0) AS {SIDE}"
    " FROM usage_events",
    "v_turns": f"""
SELECT turn_id, session_id, MIN(ts - to_milliseconds(latency_ms)) AS started_at, MAX(ts) AS ended_at,
  {SUMS}, {HIT} AS cache_hit_ratio,
  MAX(latency_ms) FILTER (WHERE depth = 0) AS latency_ms,
  string_agg(DISTINCT agent_name, ', ') AS agents,
  arg_min(status, depth) AS status, arg_min(agent_name, depth) AS top_agent
FROM v_usage WHERE turn_id IS NOT NULL GROUP BY turn_id, session_id""",
    "v_session_summary": f"""
SELECT COALESCE(session_id, '*') AS session_id, COUNT(DISTINCT turn_id) AS turns, {SUMS},
  {HIT} AS cache_hit_ratio,
  SUM(output_tokens) * 1.0 / NULLIF({COST}, 0) AS output_per_usd,
  SUM({SIDE}) * 1.0 / NULLIF(SUM(output_tokens), 0) AS context_load,
  {COST} / NULLIF(COUNT(DISTINCT turn_id), 0) AS avg_cost_per_turn,
  COUNT(*) FILTER (WHERE status = 'blocked') AS blocked_calls,
  MIN(ts) AS first_ts, MAX(ts) AS last_ts
FROM v_usage GROUP BY GROUPING SETS ((session_id), ())""",
    "v_agent_summary": f"""
WITH g AS (
  SELECT COALESCE(session_id, '*') AS session_id, agent_name, COUNT(*) AS invocations, {SUMS},
    {HIT} AS cache_hit_ratio
  FROM v_usage WHERE status <> 'blocked' GROUP BY GROUPING SETS ((session_id, agent_name), (agent_name)))
SELECT *, cost_usd / NULLIF(SUM(cost_usd) OVER (PARTITION BY session_id), 0) AS cost_share,
  model_calls * 1.0 / NULLIF(invocations, 0) AS avg_model_calls
FROM g""",
    "v_model_summary": f"""
WITH g AS (SELECT model_id, COUNT(*) AS invocations, {SUMS} FROM v_usage WHERE status <> 'blocked' GROUP BY model_id)
SELECT *, cost_usd / NULLIF(SUM(cost_usd) OVER (), 0) AS cost_share FROM g""",
    "v_cost_timeline": f"""
SELECT date_trunc('minute', ts) AS minute, {COST} AS cost_usd, SUM(total_tokens) AS total_tokens
FROM v_usage GROUP BY 1 ORDER BY 1""",
    "v_cache_savings": """
SELECT COALESCE(session_id, '*') AS session_id,
  SUM(cost_no_cache_usd - cost_usd) FILTER (WHERE priced AND (cache_read_tokens IS NOT NULL
    OR cache_write_tokens IS NOT NULL)) AS saved_usd,
  SUM(cache_read_saving_usd) AS gross_read_saving_usd, SUM(cache_write_premium_usd) AS write_premium_usd
FROM usage_events GROUP BY GROUPING SETS ((session_id), ())""",
    "v_control_summary": """
SELECT kind, COUNT(*) AS events, MIN(ts) AS first_ts, MAX(ts) AS last_ts FROM control_events GROUP BY kind""",
    "v_bench_compare": """
SELECT a.bench_id, a.label, a.prompt_count, sa.turns AS a_turns, sb.turns AS b_turns,
  sa.total_tokens AS a_tokens, sb.total_tokens AS b_tokens, sa.model_calls AS a_model_calls,
  sb.model_calls AS b_model_calls, sa.cost_usd AS a_cost, sb.cost_usd AS b_cost,
  sa.avg_cost_per_turn AS a_cost_per_turn, sb.avg_cost_per_turn AS b_cost_per_turn,
  (sa.cost_usd - sb.cost_usd) * 100.0 / NULLIF(sa.cost_usd, 0) AS pct_saving,
  (sa.total_tokens - sb.total_tokens) * 100.0 / NULLIF(sa.total_tokens, 0) AS token_pct_saving,
  a.flags_json AS a_flags, b.flags_json AS b_flags
FROM benchmarks a JOIN benchmarks b ON a.bench_id = b.bench_id AND a.variant = 'A' AND b.variant = 'B'
LEFT JOIN v_session_summary sa ON sa.session_id = a.session_id
LEFT JOIN v_session_summary sb ON sb.session_id = b.session_id""",
    "v_feature_impact": _feature_impact(),
    "v_savings_ledger": _savings_ledger(),
    "v_context_growth": f"""
SELECT turn_id, agent_name, cycle_index, AVG(input_tokens + COALESCE(cache_read_tokens, 0)
  + COALESCE(cache_write_tokens, 0)) AS input_side_tokens
FROM model_call_events GROUP BY turn_id, agent_name, cycle_index
UNION ALL
SELECT u.turn_id, u.agent_name, 0, AVG({SIDE} * 1.0 / NULLIF(model_calls, 0))
FROM v_usage u WHERE status <> 'blocked'
  AND NOT EXISTS (SELECT 1 FROM model_call_events m WHERE m.invocation_id = u.invocation_id)
GROUP BY u.turn_id, u.agent_name""",
    "v_input_composition": """
SELECT session_id, agent_name,
  AVG(TRY_CAST(json_extract_string(input_breakdown_json, '$.system_tokens_est') AS DOUBLE)) AS system_tokens,
  AVG(TRY_CAST(json_extract_string(input_breakdown_json, '$.tools_tokens_est') AS DOUBLE)) AS tools_tokens,
  AVG(TRY_CAST(json_extract_string(input_breakdown_json, '$.history_tokens_est') AS DOUBLE)) AS history_tokens,
  AVG(TRY_CAST(json_extract_string(input_breakdown_json, '$.tool_results_tokens_est') AS DOUBLE)) AS tool_results_tokens,
  AVG(TRY_CAST(json_extract_string(input_breakdown_json, '$.user_tokens_est') AS DOUBLE)) AS user_tokens
FROM usage_events WHERE input_breakdown_json IS NOT NULL GROUP BY session_id, agent_name""",
    "v_turn_detail": """
SELECT u.turn_id, u.session_id, u.invocation_id, u.parent_invocation_id, u.ts, u.depth, repeat('  ', u.depth) || u.agent_name AS agent_tree,
  u.agent_name, u.model_id, u.tier, u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens,
  u.model_calls, u.tool_calls, u.latency_ms, u.cost_usd, u.cost_approx, u.status, u.stop_reason,
  u.input_breakdown_json, u.flags_json,
  (SELECT COUNT(*) FROM control_events c
    WHERE json_extract_string(c.detail_json, '$.turn_id') = u.turn_id) AS control_events_in_turn
FROM v_usage u WHERE u.turn_id IS NOT NULL""",
    "v_output_cap_util": """
WITH caps AS (
  SELECT agent_name, arg_max(TRY_CAST(json_extract_string(detail_json, '$.cap') AS DOUBLE), ts) AS cap
  FROM control_events WHERE kind = 'output_cap_applied' GROUP BY agent_name)
SELECT u.agent_name, c.cap, AVG(u.output_tokens) AS avg_output_tokens,
  AVG(u.output_tokens) / NULLIF(c.cap, 0) AS utilisation,
  COUNT(*) FILTER (WHERE u.stop_reason IN ('max_tokens', 'length')) AS cap_hits, COUNT(*) AS invocations
FROM usage_events u JOIN caps c ON c.agent_name = u.agent_name
WHERE u.status <> 'blocked' AND json_extract_string(u.flags_json, '$.output_caps') = 'true'
GROUP BY u.agent_name, c.cap""",
}
