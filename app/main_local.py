"""Local Gradio entry: start tokenomics, build the UI, launch on 127.0.0.1:7860, clean up on exit."""

from __future__ import annotations

import atexit
import os
import shutil
import signal
import sys
from pathlib import Path

import gradio as gr
import tokenomics_kit as tk

from . import config, models
from .service import ResearchService
from .ui import DARK_JS, build_ui

try:
    from tokenomics_kit.ui import CSS
except ImportError:  # pragma: no cover
    CSS = ""

_done = False


def shutdown(demo: gr.Blocks | None = None) -> None:
    """Stop tokenomics (wipes the in-memory store), close Gradio, optionally wipe outputs/."""
    global _done
    if _done:
        return
    _done = True
    tk.stop()
    if demo is not None:
        demo.close()
    cfg = config.get()
    if cfg.wipe_outputs_on_exit:
        shutil.rmtree(Path(cfg.output_dir), ignore_errors=True)


def main() -> None:
    """Entry point: ``python -m app.main_local``."""
    try:
        cfg = config.get()
    except config.ConfigError as exc:
        sys.exit(f"Configuration error: {exc}")
    tk.start(app_name="product-research", tiers=models.tiers())  # <- the one tokenomics line
    tk.flags.preset(os.environ.get("TOKENOMICS_PRESET", "baseline"))
    demo = build_ui(ResearchService())
    atexit.register(shutdown, demo)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: (shutdown(demo), sys.exit(0)))
    print(f"Provider: {cfg.provider_label} · open http://127.0.0.1:7860")
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        theme=gr.themes.Base(primary_hue="cyan", neutral_hue="slate"),
        css=CSS,
        js=DARK_JS,
    )


if __name__ == "__main__":
    main()
