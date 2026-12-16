"""``render_tokenomics_tab``: the Tokenomics tab, rendered into the current Gradio context."""

from __future__ import annotations

import atexit
import json
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import gradio as gr
import pandas as pd

from .. import flags as flags_api
from .. import refresh_prices, runtime, snapshot
from ..benchmark import ab_compare
from ..flags import FLAGS, PARAMS
from .components import banner, style_block, wrap
from .views_controls import activity_html, bench_html, prices_html
from .views_features import feature_pages
from .views_overview import (
    agents_models_html,
    context_growth_fig,
    cost_by_agent_fig,
    cost_timeline_fig,
    efficiency_html,
    ledger_html,
    overview_html,
    session_turns_html,
    sessions_rows,
    turn_choices,
)

_tmp_dir: Path | None = None
SESSION_COLS = ["session", "turns", "tokens", "cost $", "cache hit", "output/$"]


def _csv(name: str, rows: list[dict[str, Any]]) -> str | None:
    """Write rows to a temp CSV (Gradio's DownloadButton needs a path). Removed at exit; see API_VERIFICATION.md."""
    global _tmp_dir
    if _tmp_dir is None:
        _tmp_dir = Path(tempfile.mkdtemp(prefix="tokenomics_csv_"))
        atexit.register(shutil.rmtree, _tmp_dir, ignore_errors=True)
    path = _tmp_dir / f"{name}.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


def _df(rows: list[dict[str, Any]], limit: int = 500) -> pd.DataFrame:
    return pd.DataFrame(rows[:limit])


def render_tokenomics_tab(
    refresh_seconds: float = 3.0,
    run: Callable[[str, str], None] | None = None,
    example_prompts: list[str] | None = None,
) -> None:
    """Render the Tokenomics sub-tabs into the current Blocks/Tab; ``run`` enables the A/B Benchmark sub-tab."""
    tk = runtime.get()
    if tk is None:
        gr.HTML(wrap(banner("tokenomics_kit is not started: call tk.start(...) before building the UI.", "bad")))
        return
    gr.HTML(style_block())
    sel_session, sel_turn = gr.State(None), gr.State(None)
    boolean_flags = [d for d in FLAGS]
    with gr.Tabs():
        with gr.Tab("Overview"):
            overview = gr.HTML()
            with gr.Row():
                timeline, by_agent = gr.Plot(), gr.Plot()
            ledger = gr.HTML()
            turn_dd = gr.Dropdown(label="Turn for context-growth chart", choices=[], interactive=True)
            growth = gr.Plot()
        with gr.Tab("Sessions"):
            sessions_df = gr.Dataframe(headers=SESSION_COLS, interactive=False, label="Select a row for its turns")
            session_detail = gr.HTML()
        with gr.Tab("Agents & Models"):
            agents_models = gr.HTML()
        with gr.Tab("Efficiency"):
            efficiency = gr.HTML()
        with gr.Tab("Feature Impact"):
            fi_blocks = [gr.HTML() for _ in range(4)]
        with gr.Tab("Controls"):
            gr.Markdown("Flag changes apply to the **next** turn.")
            with gr.Row():
                baseline, optimized = gr.Button("Baseline"), gr.Button("Optimized", variant="primary")
            boxes: dict[str, gr.Checkbox] = {}
            for pillar in ("Observe", "Optimize", "Govern"):
                gr.Markdown(f"**{pillar}**")
                for d in (x for x in boolean_flags if x.pillar == pillar):
                    boxes[d.name] = gr.Checkbox(label=f"{d.name} — {d.description}", value=bool(flags_api.get(d.name)))
            gr.Markdown("**Caps and sizes**")
            with gr.Row():
                nums = {d.name: gr.Number(label=d.name, value=flags_api.get(d.name)) for d in PARAMS}
            activity = gr.HTML()
            prices = gr.HTML()
            price_msg = gr.State("")
            refresh_btn = gr.Button("Refresh prices now")
        if run is not None:
            with gr.Tab("A/B Benchmark"):
                gr.Markdown("**Warning:** this makes real LLM calls and costs real money (unless the fake LLM is on).")
                prompts_box = gr.Textbox(
                    label="Prompts (one per line, 1–3)", lines=4, value="\n".join(example_prompts or [])
                )
                with gr.Row():
                    a_preset = gr.Dropdown(["baseline", "optimized"], value="baseline", label="A")
                    b_preset = gr.Dropdown(["baseline", "optimized"], value="optimized", label="B")
                run_btn = gr.Button("Run benchmark", variant="primary")
                bench_out = gr.HTML()
        with gr.Tab("Raw events"):
            usage_df, usage_dl = (
                gr.Dataframe(label="usage_events", interactive=False),
                gr.DownloadButton("Download usage_events CSV"),
            )
            control_df, control_dl = (
                gr.Dataframe(label="control_events", interactive=False),
                gr.DownloadButton("Download control_events CSV"),
            )
    timer = gr.Timer(refresh_seconds)

    def refresh(session_id: str | None, turn_id: str | None, msg: str) -> list[Any]:
        snap = snapshot()
        choices = turn_choices(snap)
        turn_id = turn_id or (choices[0][1] if choices else None)
        fi = feature_pages(snap)
        return [
            overview_html(snap),
            cost_timeline_fig(snap),
            cost_by_agent_fig(snap),
            ledger_html(snap),
            gr.update(choices=choices, value=turn_id),
            context_growth_fig(snap, turn_id),
            pd.DataFrame(sessions_rows(snap), columns=SESSION_COLS),
            session_turns_html(snap, session_id),
            agents_models_html(snap),
            efficiency_html(snap),
            *fi,
            activity_html(snap),
            prices_html(snap, msg),
            _df(snap["usage_events"]),
            _csv("usage_events", snap["usage_events"]),
            _df(snap["control_events"]),
            _csv("control_events", snap["control_events"]),
            *[gr.update(value=bool(snap["flags"][n])) for n in boxes],
        ]

    outputs = [
        overview,
        timeline,
        by_agent,
        ledger,
        turn_dd,
        growth,
        sessions_df,
        session_detail,
        agents_models,
        efficiency,
        *fi_blocks,
        activity,
        prices,
        usage_df,
        usage_dl,
        control_df,
        control_dl,
        *boxes.values(),
    ]
    timer.tick(refresh, inputs=[sel_session, sel_turn, price_msg], outputs=outputs)

    def pick_session(evt: gr.SelectData) -> tuple[str, str]:
        sid = evt.row_value[0]
        return sid, session_turns_html(snapshot(), sid)

    sessions_df.select(pick_session, outputs=[sel_session, session_detail])
    turn_dd.input(lambda t: (t, context_growth_fig(snapshot(), t)), inputs=turn_dd, outputs=[sel_turn, growth])

    for name, box in boxes.items():
        box.input(lambda v, n=name: flags_api.set(n, bool(v)), inputs=box, outputs=None)
    for name, box in nums.items():
        box.change(lambda v, n=name: flags_api.set(n, v) if v is not None else None, inputs=box, outputs=None)

    def preset(name: str) -> list[Any]:
        flags_api.preset(name)
        return [gr.update(value=bool(flags_api.get(n))) for n in boxes]

    baseline.click(lambda: preset("baseline"), outputs=list(boxes.values()))
    optimized.click(lambda: preset("optimized"), outputs=list(boxes.values()))

    def do_refresh() -> str:
        status = refresh_prices()
        events = snapshot()["control_events"]
        latest = next((e for e in events if e["kind"] in ("prices_refreshed", "prices_refresh_failed")), None)
        if latest and latest["kind"] == "prices_refresh_failed":
            return f"Refresh failed: {json.loads(latest['detail_json']).get('reason', 'unknown')}"
        return f"Price refresh finished (status: {status['status']})."

    refresh_btn.click(do_refresh, outputs=price_msg)

    if run is not None:

        def bench(prompts: str, a: str, b: str) -> str:
            lines = [p.strip() for p in prompts.splitlines() if p.strip()][:3]
            if not lines:
                return wrap(banner("Enter at least one prompt.", "warn"))
            return bench_html(ab_compare(run, label="ui-benchmark", a={"preset": a}, b={"preset": b}, prompts=lines))

        run_btn.click(bench, inputs=[prompts_box, a_preset, b_preset], outputs=bench_out)
