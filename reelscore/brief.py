"""Self-contained review briefs with no source footage, OCR text or remote fonts."""
from __future__ import annotations

from html import escape

_STYLE = """
:root{--navy:#162942;--ink:#1f334c;--dim:#51657b;--paper:#f4f6f8;--line:#dce3eb;
--pass:#006856;--hold:#934718;--green:#dff6ed;--amber:#fff0df}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
color:var(--ink);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main,footer,header>div{max-width:996px;margin:auto;padding:0 28px}
header{background:var(--navy);color:white;padding:28px 0 38px}
.brand{font-size:18px;letter-spacing:-.03em;color:#9fe8ce}
.tag,small{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.1em}
.tag{margin-left:14px;color:#c4d0dc}
h1{font-size:clamp(28px,5vw,44px);letter-spacing:-.04em;line-height:1.12;margin:26px 0 12px}
header p{margin:0;color:#d5deea}
section{background:white;margin:25px 0;border:1px solid var(--line);border-radius:14px;overflow:hidden}
.top,article,.method{padding:20px 24px}
.top{display:flex;justify-content:space-between;gap:18px;flex-wrap:wrap;background:#fbfcfd}
h2{font-size:24px;letter-spacing:-.025em;margin:2px 0}
h3{font-size:19px;margin:0;max-width:100%}
small,.muted,footer,.method{color:var(--dim)}
.muted,footer,.method,li{font-size:14px}
.pick{color:var(--pass)}
.hold{color:var(--hold)}
article,.method{border-top:1px solid var(--line)}
.row,.id,.scores{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
.row{justify-content:space-between}
.id{max-width:100%}
.flag{padding:4px 8px;border-radius:5px;color:var(--pass);background:var(--green);font-size:11px;font-weight:750;letter-spacing:.08em}
.flag.warn{background:var(--amber);color:var(--hold)}
.total{font-weight:700;font-size:21px}
.scores{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));margin:14px 0}
.scores div{font-size:12px;color:var(--dim)}
.scores b{color:var(--ink);font-size:14px;margin-left:5px}
.track,.bar{height:5px;border-radius:4px}
.track{background:#eaedf2;margin:5px 0;position:relative}
.bar{background:#377595}
.problem{margin-top:16px;font-size:14px}
.problem b{color:var(--hold)}
.problem .track{height:9px}
i{position:absolute;top:0;bottom:0;background:#c96728;border-radius:3px}
summary{cursor:pointer;font-size:14px;font-weight:600}
details{margin-top:12px}
.method details{margin-top:0}
ul{padding-left:20px}
footer{padding-bottom:40px}
@media(max-width:570px){main,footer,header>div{padding-left:14px;padding-right:14px}
.top,article,.method{padding:16px}.scores{grid-template-columns:repeat(3,minmax(0,1fr))}.tag{font-size:10px}}
@media print{body{background:white}article,.top{break-inside:avoid}section{overflow:visible}
header,.bar,i,.flag{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""

_LABELS = {"sound_off": "Sound off", "first_sound_s": "first sound", "still_s": "still picture",
           "silence_s": "silence", "duration_s": "duration", "caption_coverage": "caption coverage",
           "aspect": "width / height"}


def _label(key):
    return _LABELS.get(key, key.replace("_", " ")).capitalize()


def _rule(key, value):
    kind, field = key.split("_", 1)
    unit = " s" if field.endswith("_s") else " px" if field in {"width", "height"} else ""
    return f"{_label(field)} {'≥' if kind == 'min' else '≤'} {value:g}{unit}"


def _violation(v, duration):
    value = v["actual"]
    observed = "unknown" if value is None else f"{value:g}"
    body = f'<b>{_rule(v["rule"], v["limit"])}</b> · observed {observed}'
    if v.get("spans"):
        bars = []
        times = []
        for span in v["spans"]:
            start = 100 * span["start_s"] / duration
            width = 100 * span["duration_s"] / duration
            bars.append(f'<i style="left:{start:.4f}%;width:{width:.4f}%"></i>')
            times.append(f'{span["start_s"]:.2f} to {span["end_s"]:.2f} s')
        body += f'<div class="track" aria-hidden="true">{"".join(bars)}</div>{" · ".join(times)}'
    return f'<div class="problem">{body}</div>'


def _edit(row, measurement):
    duration = measurement["duration"]
    delta = f' · {row["delta"]["total"]:+d} pts' if "delta" in row else ""
    flag = '<span class="flag">PASS</span>' if row["passes"] else '<span class="flag warn">HOLD</span>'
    scores = "".join(f'<div>{_label(k)}<b>{n}</b><div class="track"><div class="bar" style="width:{n}%">'
                     f'</div></div></div>' for k, n in row["scores"].items())
    issues = "".join(_violation(v, duration) for v in row["violations"])
    notes = "".join(f'<li>{escape(n)}</li>' for n in row["notes"])
    ocr = measurement["caption_coverage"]
    captions = f"Text in {ocr:.0%} of samples" if ocr is not None else "Text not checked"
    return f"""<article><div class="row"><div class="id">{flag}<h3>{escape(row["id"])}</h3></div>
    <div><span class="total">{row["total"]}</span><span class="muted"> / 100{delta}</span></div></div>
    <div class="muted">{measurement["width"]} × {measurement["height"]} · {duration:.2f} s · {captions}</div>
    <div class="scores">{scores}</div>{issues}
    <details><summary>Editorial notes</summary><ul>{notes or '<li>No suggestions.</li>'}</ul></details></article>"""


def _profile(name, p, measurements):
    count = sum(r["passes"] for r in p["ranking"])
    recommendation = (f'<strong class="pick">{escape(p["pick"])}</strong>' if count
                      else '<strong class="hold">No edit passes</strong>')
    edits = "".join(_edit(r, measurements[r["id"]]) for r in p["ranking"])
    rules = " · ".join(_rule(k, v) for k, v in p["rules"].items()) or "No required checks"
    total = sum(p["weights"].values())
    weights = " · ".join(f"{_label(k)} {v/total:.1%}" for k, v in p["weights"].items())
    return f"""<section><div class="top"><div><small>Delivery profile</small><h2>{escape(name)}</h2>
    <div class="muted">{count} of {len(p["ranking"])} pass</div></div>
    <div><small>Recommended edit</small><h2>{recommendation}</h2></div></div>{edits}
    <div class="method"><details><summary>Requirements and weights</summary>
    <p>{rules}</p><p>{weights} ({p["weights_basis"]})</p></details></div></section>"""


def html(report: dict) -> str:
    sections = "".join(_profile(n, p, report["measurements"]) for n, p in report["profiles"].items())
    baseline = f' Point changes are relative to <b>{escape(report["baseline"])}</b>.' if report["baseline"] else ""
    title = escape(report["project"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>{title} | reelscore</title><style>{_STYLE}</style></head><body>
    <header><div><b class="brand">reelscore</b><span class="tag">Edit review</span><h1>{title}</h1>
    <p>Each profile recommends the highest scoring edit that passes its requirements.{baseline}</p></div></header>
    <main>{sections}</main><footer>Scores summarize editorial checks. They cannot predict views or guarantee
    platform approval. Orange intervals mark sections to inspect, including intentional pauses or stills.
    Sound off defaults to 50 when text is unchecked. Required caption checks then fail.</footer></body></html>"""
