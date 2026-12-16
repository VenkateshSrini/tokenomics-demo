"""Sandboxed markdown file writer."""

from __future__ import annotations

import re
from pathlib import Path

from strands import tool

from .. import config


def safe_path(filename: str, out_dir: Path) -> Path:
    """Sanitise ``filename`` to [a-zA-Z0-9._-], force .md, resolve inside ``out_dir``, never overwrite."""
    stem = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename.replace("\\", "/")).name).strip("._") or "report"
    stem = stem.removesuffix(".md")
    root = out_dir.resolve()
    candidate, n = root / f"{stem}.md", 1
    while candidate.exists():
        candidate, n = root / f"{stem}-{n}.md", n + 1
    if candidate.resolve().parent != root:
        raise ValueError("path escapes the output directory")
    return candidate


@tool
def write_md_file(filename: str, content: str) -> str:
    """Write markdown content to a new .md file in the outputs folder and return its relative path.

    Args:
        filename: Desired file name (sanitised; extension forced to .md).
        content: Markdown text to write.
    """
    out_dir = Path(config.get().output_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = safe_path(filename, out_dir)
        path.write_text(content, encoding="utf-8")
    except (OSError, ValueError) as exc:
        return f"Could not write file: {exc}"
    return f"{out_dir.as_posix().rstrip('/')}/{path.name}"
