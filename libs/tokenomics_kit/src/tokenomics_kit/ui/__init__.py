"""Optional Gradio UI for tokenomics_kit (install the ``ui`` extra)."""

from .components import kpi_card, turn_badge, turn_badge_text, turn_details_html
from .gradio_tab import render_tokenomics_tab
from .theme import CSS

__all__ = ["CSS", "kpi_card", "render_tokenomics_tab", "turn_badge", "turn_badge_text", "turn_details_html"]
