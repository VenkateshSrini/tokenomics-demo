"""Visual language: palette tokens and the single CSS string (scoped under .tkx)."""

PALETTE = {
    "bg": "#0f1419",
    "surface": "#171e26",
    "border": "#263241",
    "text": "#e6edf3",
    "muted": "#8b9bb0",
    "cyan": "#22d3ee",
    "green": "#34d399",
    "amber": "#fbbf24",
    "red": "#f87171",
    "violet": "#a78bfa",
}
TONES = {"neutral": "text", "tokens": "cyan", "good": "green", "warn": "amber", "bad": "red", "cache": "violet"}

CSS = (
    ":root{"
    + "".join(f"--tk-{k}:{v};" for k, v in PALETTE.items())
    + "}"
    + """
.tkx{color:var(--tk-text);font-size:14px}
.tkx *{box-sizing:border-box}
.tkx .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px;margin:8px 0 14px}
.tkx .kpi{background:var(--tk-surface);border:1px solid var(--tk-border);border-radius:10px;padding:12px 14px}
.tkx .kpi .l{color:var(--tk-muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.tkx .kpi .v{font-size:24px;font-weight:650;margin-top:4px}
.tkx .kpi .s{color:var(--tk-muted);font-size:12px;margin-top:2px}
.tkx .tone-tokens .v{color:var(--tk-cyan)} .tkx .tone-good .v{color:var(--tk-green)}
.tkx .tone-warn .v{color:var(--tk-amber)} .tkx .tone-bad .v{color:var(--tk-red)} .tkx .tone-cache .v{color:var(--tk-violet)}
.tkx .na{color:var(--tk-muted)}
.tkx table{border-collapse:collapse;width:100%;background:var(--tk-surface);border:1px solid var(--tk-border);border-radius:8px;overflow:hidden}
.tkx th{color:var(--tk-muted);text-align:left;font-weight:500;font-size:12px;padding:6px 10px;border-bottom:1px solid var(--tk-border)}
.tkx td{padding:6px 10px;border-bottom:1px solid var(--tk-border);vertical-align:top}
.tkx tr:last-child td{border-bottom:none}
.tkx .tag{font-size:10px;border-radius:4px;padding:1px 5px;margin-left:4px;border:1px solid var(--tk-border);color:var(--tk-muted);white-space:nowrap}
.tkx .tag.measured{color:var(--tk-green);border-color:var(--tk-green)} .tkx .tag.estimated{color:var(--tk-amber);border-color:var(--tk-amber)}
.tkx .tag.not_quantified{color:var(--tk-muted)}
.tkx .pill{display:inline-block;border-radius:999px;padding:2px 10px;font-size:12px;font-weight:600;border:1px solid}
.tkx .pill.on,.tkx .pill.good{color:var(--tk-green);border-color:var(--tk-green)} .tkx .pill.off,.tkx .pill.neutral{color:var(--tk-muted);border-color:var(--tk-border)}
.tkx .pill.warn{color:var(--tk-amber);border-color:var(--tk-amber)} .tkx .pill.bad{color:var(--tk-red);border-color:var(--tk-red)}
.tkx .pill.cache{color:var(--tk-violet);border-color:var(--tk-violet)}
.tkx .banner{border-radius:8px;padding:8px 12px;margin:6px 0;border:1px solid}
.tkx .banner.warn{color:var(--tk-amber);border-color:var(--tk-amber)} .tkx .banner.cache{color:var(--tk-violet);border-color:var(--tk-violet)}
.tkx .banner.bad{color:var(--tk-red);border-color:var(--tk-red)}
.tkx .card{background:var(--tk-surface);border:1px solid var(--tk-border);border-radius:10px;padding:12px 14px;margin:8px 0}
.tkx .card h4{margin:0 0 6px;font-size:15px} .tkx .card .desc{color:var(--tk-muted);font-size:12px;margin-bottom:8px}
.tkx .sec{color:var(--tk-muted);font-size:11px;text-transform:uppercase;letter-spacing:.05em;margin:10px 0 4px}
.tkx .chip{display:inline-block;margin:2px 4px 2px 0;border-radius:6px;padding:2px 8px;font-size:12px;border:1px solid var(--tk-border);background:var(--tk-bg)}
.tkx .chip.warn{color:var(--tk-amber);border-color:var(--tk-amber)} .tkx .chip.bad{color:var(--tk-red);border-color:var(--tk-red)}
.tkx .chip.good{color:var(--tk-green);border-color:var(--tk-green)}
.tkx .bar{height:10px;border-radius:5px;background:var(--tk-bg);border:1px solid var(--tk-border);overflow:hidden;display:flex}
.tkx .bar>span{display:block;height:100%}
.tkx .legend span{margin-right:12px;font-size:12px;color:var(--tk-muted)} .tkx .legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}
.tkx details{margin-top:8px} .tkx summary{cursor:pointer;color:var(--tk-muted);font-size:12px}
.tkx pre{background:var(--tk-bg);border:1px solid var(--tk-border);border-radius:6px;padding:8px;overflow:auto;font-size:12px;margin:4px 0}
.tkx .head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.tkx .pillar{font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;margin:16px 0 2px}
.tkx .badge{color:var(--tk-muted);font-size:12px;border-top:1px dashed var(--tk-border);margin-top:6px;padding-top:4px}
"""
)
