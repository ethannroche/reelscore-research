"""Map one video’s observed retention changes to adjacent, optional SRT cues."""
from __future__ import annotations

import csv
import re
from decimal import Decimal
from html import escape
from pathlib import Path

ELAPSED = "elapsedVideoTimeRatio"
WATCHED = "audienceWatchRatio"
LIMITS = ("A change compares neighboring segments. Replays can raise the ratio above 100%. "
          "The data cannot identify who left or why.")


def _number(value: str, name: str, *, positive=False) -> Decimal:
    # Plain decimal fractions keep a change exactly on the chosen threshold.
    if not re.fullmatch(r"(?:[0-9]{1,9}(?:[.][0-9]{1,12})?|[.][0-9]{1,12})", value.strip()):
        raise ValueError(f"Expected a nonnegative decimal for {name}")
    n = Decimal(value)
    if positive and n == 0:
        raise ValueError(f"{name} must be positive")
    return n


def read_curve(path: Path) -> dict[int, Decimal]:
    """Preserve missing intervals and zero observations as different states."""
    values = {}
    previous = 0
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.reader(file, strict=True)
        headers = next(rows, [])
        if len(headers) != 2 or set(headers) != {ELAPSED, WATCHED}:
            raise ValueError(f"Use two columns for a single video, {ELAPSED} and {WATCHED}")
        for line, row in enumerate(rows, 2):
            if len(row) != 2:
                raise ValueError(f"Expected two fields on row {line}")
            elapsed = _number(row[headers.index(ELAPSED)], ELAPSED) * 100
            if elapsed != int(elapsed) or not previous < elapsed <= 100:
                raise ValueError(f"Expected increasing hundredths from 0.01 to 1.00 on row {line}")
            previous = int(elapsed)
            ratio = row[headers.index(WATCHED)].strip()
            if ratio:
                values[previous] = _number(ratio, WATCHED)
    if not values:
        raise ValueError("No observed retention values")
    return values


def _seconds(stamp: str) -> Decimal:
    match = re.fullmatch(r"([0-9]{2,6}):([0-5][0-9]):([0-5][0-9])[,.]([0-9]{3})", stamp)
    if not match:
        raise ValueError("Expected SRT time HH:MM:SS,mmm")
    h, m, s, ms = map(int, match.groups())
    return Decimal(h * 3600 + m * 60 + s) + Decimal(ms) / 1000


def read_srt(path: Path, duration: Decimal) -> list[tuple[Decimal, Decimal, str]]:
    cues = []
    text = path.read_text(encoding="utf-8-sig").strip()
    for block in re.split(r"\n[ \t]*\n+", text):
        lines = block.splitlines()
        if lines and lines[0].strip().isdigit():
            lines.pop(0)
        if len(lines) < 2 or block.count("-->") != 1 or "-->" not in lines[0]:
            raise ValueError("Expected complete, blank-line-separated SRT cues")
        start, end = (_seconds(t.strip()) for t in lines[0].split("-->"))
        caption = " ".join(" ".join(lines[1:]).split())
        if not caption or not (cues[-1][1] if cues else 0) <= start < end <= duration:
            raise ValueError("Expected ordered, non-overlapping captions within the video")
        cues.append((start, end, caption))
    return cues


def _demo():
    # Four unknown segments separate two stretches. The drop across them is unscored.
    values = {}
    for bucket in range(1, 101):
        if 51 <= bucket <= 54:
            continue
        if bucket <= 30:
            pct = 120 - bucket
        elif bucket <= 50:
            pct = 66 - (bucket - 31) // 3
        elif bucket <= 70:
            pct = 40 - (bucket - 55) // 3
        else:
            pct = 47 - (bucket - 71) // 2
        values[bucket] = Decimal(pct) / 100
    cues = [(0, 6, "Why did cash fall when sales increased?"),
            (6, 10, "Inventory absorbed most of the cash."),
            (11, 14, "Compare the two balance sheets."),
            (14, 20, "Watch the inventory line increase.")]
    return Decimal(20), values, cues


def run(args) -> dict:
    threshold = _number(args.min_change_pp, "--min-change-pp", positive=True)
    if args.demo:
        if args.duration is not None or args.srt:
            raise ValueError("The demo supplies its own duration and captions")
        duration, values, cues = _demo()
    else:
        if args.duration is None:
            raise ValueError("Supply the exact video length in seconds with --duration")
        duration = _number(args.duration, "--duration", positive=True)
        values = read_curve(args.curve)
        cues = read_srt(args.srt, duration) if args.srt else []

    def lines(a, b):
        return [text for start, end, text in cues if start < b and end > a]

    events = []
    comparisons = 0
    for i in range(1, 100):
        if i not in values or i + 1 not in values:
            continue
        comparisons += 1
        before, after = values[i], values[i + 1]
        change = 100 * (after - before)
        if abs(change) < threshold:
            continue
        # The API labels each segment by its *exclusive end*. Both segments
        # contribute to the change, so show both windows, not an invented exit time.
        a, edge, b = (duration * k / 100 for k in (i - 1, i, i + 1))
        events.append(dict(start_s=float(a), boundary_s=float(edge), end_s=float(b),
                           before=float(before), after=float(after), change_pp=float(change),
                           before_text=lines(a, edge), after_text=lines(edge, b)))
    events.sort(key=lambda e: (-abs(e["change_pp"]), e["boundary_s"]))
    status = "complete" if comparisons == 99 else "partial" if comparisons else "insufficient"
    return dict(synthetic=args.demo, status=status, observed=len(values), comparisons=comparisons,
                duration_s=float(duration), min_change_pp=float(threshold), has_captions=bool(cues),
                values=[float(values[i]) if i in values else None for i in range(1, 101)],
                events=events, limits=LIMITS)


def _heading(report):
    label = "Synthetic example" if report["synthetic"] else "Local retention"
    return (f"{label} · {report['status']} · {report['observed']}/100 segments · "
            f"{report['comparisons']}/99 adjacent comparisons")


def _change(event):
    return (f"{event['change_pp']:+g} pp near {event['boundary_s']:g} s "
            f"({event['start_s']:g} to {event['end_s']:g} s)")


def _no_events(report):
    return ("No neighboring observations to compare." if not report["comparisons"] else
            f"No observed transition reached {report['min_change_pp']:g} pp.")


def render(report):
    lines = [_heading(report)]
    for event in report["events"]:
        lines.append(_change(event))
        if report["has_captions"]:
            for key in ("before", "after"):
                context = " ".join(event[key + "_text"]) or "No overlapping cue"
                lines.append(f"  {key.capitalize()} · {context}")
    if not report["events"]:
        lines.append(_no_events(report))
    return "\n".join(lines + [LIMITS])


def _chart(report):
    series = report["values"]
    ceiling = max(1, max(value for value in series if value is not None))
    def y(value):
        return 210 - value * 180 / ceiling

    pieces = ['<svg viewBox="-42 0 856 266" role="img" aria-label="Watch ratio by elapsed time. '
              'Gray intervals are unobserved. Changes are listed below.">']
    for i, value in enumerate(series):
        x = 60 + i * 7
        if value is None:
            pieces.append(f'<rect x="{x}" y="30" width="7" height="180" fill="#e4e8ec"/>')
    for level in (0, ceiling / 2, ceiling):
        pieces.append(f'<path d="M60 {y(level)} h700" stroke="#ced8e0"/>'
                      f'<text x="54" y="{y(level) + 5}" text-anchor="end">{level:.0%}</text>')
    for i in range(0, 101, 25):
        density = ' class="quarter"' if i % 50 else ''
        pieces.append(f'<text{density} x="{60 + 7 * i}" y="245" text-anchor="middle">'
                      f'{report["duration_s"] * i / 100:g} s</text>')
    # No interpolation through a missing segment or extrapolation from the first one.
    path = []
    for i, value in enumerate(series):
        if value is None:
            continue
        move = 'L' if i and series[i-1] is not None else 'M'
        path.append(f'{move}{60 + 7*i} {y(value):.3f} h7')
    pieces.append(f'<path d="{" ".join(path)}" fill="none" stroke="#17647b" stroke-width="3"/>')
    for event in report["events"]:
        x = 60 + 700 * event["boundary_s"] / report["duration_s"]
        color = "#aa4324" if event["change_pp"] < 0 else "#00755e"
        pieces.append(f'<circle cx="{x}" cy="{y(event["after"])}" r="5" fill="{color}">'
                      f'<title>{_change(event)}</title></circle>')
    return "".join(pieces) + "</svg>"


def html(report):
    rows = []
    for event in report["events"]:
        color = "drop" if event["change_pp"] < 0 else "rise"
        rows.append(f'<article><h3 class="{color}">{_change(event)}</h3><div class="pair">')
        for side in ("before", "after"):
            context = " ".join(event[side + "_text"]) or "No overlapping cue"
            rows.append(f'<div><strong>{side.capitalize()} · {event[side]:.2%}</strong>')
            if report["has_captions"]:
                rows.append(f"<p>{escape(context)}</p>")
            rows.append("</div>")
        rows.append("</div></article>")
    if not rows:
        rows.append(f"<p>{_no_events(report)}</p>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>ReelScore | Retention review</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:880px;background:#f2f5f7;color:#142b3e;
font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere;padding:24px 16px;font-variant-numeric:tabular-nums}}
h1{{font-size:clamp(27px,5vw,38px);letter-spacing:-.04em;margin:4px 0}}p{{margin:6px 0}}
b,.rise{{color:#00624c}}.drop{{color:#a13e20}}article,figure{{background:white;border:1px solid #d3dce3;
border-radius:12px;margin:14px 0;padding:18px 20px;break-inside:avoid}}
svg{{width:100%;font-size:16px;fill:#364e63}}h3{{margin:0 0 12px}}.pair{{display:grid;
grid-template-columns:1fr 1fr;gap:12px}}figcaption,footer{{color:#475968;font-size:14px}}
@media(max-width:700px){{svg{{font-size:22px}}.quarter{{display:none}}}}
@media(max-width:530px){{figure{{padding:9px}}.pair{{grid-template-columns:1fr}}svg{{font-size:27px}}}}
</style>
<body><b>ReelScore · {_heading(report)}</b><h1>Where did viewing change?</h1>
<p>{LIMITS}</p><figure>{_chart(report)}
<figcaption>Watch ratio over {report['duration_s']:g} seconds. Gray bands indicate missing data.
Dots mark changes of at least {report['min_change_pp']:g} percentage points.</figcaption></figure>
<h2>Moments to review</h2>{"".join(rows)}
<footer>Compare the two adjacent segments in the original edit. Times indicate where the
intervals meet. The threshold is an editorial choice. A gap hides changes. Do not attribute drops to a line without a separate test.</footer></body></html>"""
