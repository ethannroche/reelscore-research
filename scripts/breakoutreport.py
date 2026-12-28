"""Write an offline explanation of archived tripling frequencies and forecast errors."""
from pathlib import Path
import json
import sys
from reelscore.hookreport import shell


def render(data):
    test, strict = data["test"], data["forecast"]
    x, y = test["accelerating"], test["other"]
    missed = x["scored"]-x["hits"]
    scores = strict["scores"]
    bars = ""
    for name, item in (("Accelerating", x), ("Flat or slowing", y)):
        bars += f"""<p><strong>{name} · {item['observed_pct']:.2f}%</strong>
&nbsp; {item['hits']:,} / {item['scored']:,} tripled</p>
<div class="bar" aria-hidden="true"><span style="width:{item['observed_pct']*5}%"></span></div>"""
    rows = ""
    for key, label in (("constant","Base rate"), ("size_length","Early views + length"),
                       ("size_length_acceleration","Add acceleration")):
        s = scores[key]
        rows += f"""<tr><th scope="row">{label}</th><td>{s['brier']:.6f}</td>
<td>{s['equal_name_brier']:.6f}</td></tr>"""
    unknown = sum(t["missing"] for t in data["later"].values())
    return shell("What a fast start misses", f"""<header><small>ReelScore / YouTube / Historical replay</small>
<h1>What a fast start misses</h1>
<p>Of {x['scored']} accelerating posts, <strong>{missed} failed to triple</strong> their day-two count by day 19.
Fast starts offered a clue. Most eventual breakouts were in the much larger group that was flat or slowing.</p></header>
<section><small>November 1–15, 2024 · first observations</small><h2>Who tripled?</h2>
<p>An accelerating post added more views in the second daily interval than in the first.</p>{bars}
<p>Bars span 0 to 20%. {y['hits']} of the {strict['hits']} posts that tripled did so without accelerating.
These counts include all observed traffic. The archive has no promotion flags, first lines or verified upload ages.</p></section>
<section><h2>Does this help a forecast?</h2>
<table><caption>Brier scores on {strict['scored']:,} later clips. Lower means smaller squared probability errors.</caption>
<thead><tr><th scope="col">Inputs</th><th scope="col">Equal clip</th><th scope="col">Equal name</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>Adding acceleration slightly improved the average per clip. Weighting each of the {strict['names']:,} display
names equally erased that advantage. Names can combine unrelated accounts.</p>
<aside>Keep the slower clips in the review queue. To evaluate an opening, compare actual first seconds
with matched organic retention, shares, saves and subsequent views.</aside>
<p><a href="Hook%20review.html">Open a fictional matched example</a></p></section>
<section><h2>What is missing?</h2>
<p>All {strict['scored']:,} posts in the test window had outcomes. The next {data['later_complete']['planned']:,} eligible posts
included {unknown:,} without day-19 counts. We leave them visible in a separate sensitivity check.</p>
<p>From {data['source_rows']:,} rows, {data['eligible']:,} unique-ID clips qualified after duration, early-count and minimum-view screens.
A separate {data['embargoed']} of those fell between the training and test dates.</p></section>
<footer>Source · <a href="https://zenodo.org/records/14602718">Gustav Sloth, YouTube Videos With View Count Time Series</a>,
<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. ReelScore selected observations, defined the threshold and fit the forecasts after examining the archive.
This retrospective replay cannot identify an organic lift or editing effect.
<p><a href="Openings.md">Method and limitations</a> · <a href="Breakout.json">Scores and sensitivity</a></p></footer>""")


if __name__ == "__main__":
    raw = Path(__file__).resolve().parents[1] / "docs" / "Breakout.json"
    sys.stdout.buffer.write(render(json.loads(raw.read_text(encoding="utf-8"))).encode())
