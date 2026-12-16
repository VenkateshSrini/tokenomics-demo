"""Gradio UI: the Research tab plus the library's Tokenomics tab."""

from __future__ import annotations

import uuid
from typing import Any

import gradio as gr

from . import config
from .service import ResearchService

try:
    from tokenomics_kit.ui import render_tokenomics_tab, turn_badge_text, turn_details_html
except ImportError:  # pragma: no cover - library UI extra not installed
    render_tokenomics_tab = turn_badge_text = turn_details_html = None

EXAMPLES = [
    "Research the Sony WH-1000XM5 headphones",
    "Research robot vacuum cleaners for a small apartment (Roborock vs iRobot)",
    "Research electric standing desks for a home office",
]
RED = "border:1px solid #f87171;color:#f87171;padding:8px 12px;border-radius:8px"
DARK_JS = "() => { document.body.classList.add('dark'); }"


def _chip() -> str:
    cfg = config.get()
    fake = '<b style="color:#a78bfa">FAKE LLM</b> · ' if cfg.fake_llm else ""
    return (
        f'<div style="color:#8b9bb0;font-size:13px">{fake}provider: {cfg.provider_label} · orchestrator '
        f"{cfg.orchestrator_model} · workers {cfg.worker_model}</div>"
    )


def build_ui(service: ResearchService) -> gr.Blocks:
    """Build both tabs; the service is the only thing the Research tab talks to."""
    with gr.Blocks(title="Agent Tokenomics Demo") as demo:
        with gr.Tabs():
            with gr.Tab("Research"):
                sid = gr.State(lambda: f"sess-{uuid.uuid4().hex[:8]}")
                chip = gr.HTML()
                chat = gr.Chatbot(height=460, label="Product research")
                status = gr.Markdown("")
                error = gr.HTML("")
                with gr.Row():
                    box = gr.Textbox(placeholder="Research the Sony WH-1000XM5 headphones", scale=6, show_label=False)
                    send = gr.Button("Send", variant="primary", scale=1)
                    new = gr.Button("New session", scale=1)
                gr.Examples(EXAMPLES, inputs=box, label="Examples")
                with gr.Accordion("Turn details (latest turn)", open=False):
                    details = gr.HTML("")

            with gr.Tab("Tokenomics"):
                if render_tokenomics_tab is None:
                    gr.Markdown("Install the library UI extra: `uv pip install -e 'libs/tokenomics_kit[ui]'`.")
                else:
                    render_tokenomics_tab(
                        refresh_seconds=3.0, run=lambda s, p: service.chat(s, p), example_prompts=EXAMPLES
                    )

        def on_load(s: str) -> tuple[str, str]:
            return _chip() + f'<div style="color:#8b9bb0;font-size:12px">session: {s}</div>', s

        def on_send(message: str, history: list[dict[str, Any]], s: str):
            if not message.strip():
                yield history, message, "", "", gr.skip()
                return
            history = [*history, {"role": "user", "content": message}]
            yield history, "", "_Orchestrating… (research → analyst)_", "", gr.skip()
            result = service.chat(s, message)
            turn = result["turn"]
            if result["error"]:
                err = f'<div style="{RED}">{result["error"]}</div>'
                history = [*history, {"role": "assistant", "content": "_No answer for this turn._"}]
            else:
                err = ""
                badge = turn_badge_text(turn) if turn_badge_text else ""
                history = [
                    *history,
                    {"role": "assistant", "content": result["answer"] + (f"\n\n<sub>{badge}</sub>" if badge else "")},
                ]
            shown = ""
            if turn and turn_details_html:
                detail = service.turn_detail(turn["turn_id"])
                shown = turn_details_html(detail) if detail else ""
            yield history, "", "", err, shown

        def on_new(s: str):
            service.reset(s)
            fresh = f"sess-{uuid.uuid4().hex[:8]}"
            return [], fresh, "", "", "", _chip() + f'<div style="color:#8b9bb0;font-size:12px">session: {fresh}</div>'

        demo.load(on_load, inputs=sid, outputs=[chip, sid])
        for trigger in (box.submit, send.click):
            trigger(on_send, inputs=[box, chat, sid], outputs=[chat, box, status, error, details])
        new.click(on_new, inputs=sid, outputs=[chat, sid, status, error, details, chip])
    return demo
