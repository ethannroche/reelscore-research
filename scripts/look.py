"""Render the stored second-look replay as a standalone, offline HTML brief."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from .secondlook import archive
from reelscore.momentum import unique_fields


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#faf9f5;color:#172d39;font:17px/1.52 system-ui,sans-serif;
 font-variant-numeric:tabular-nums}
main{max-width:900px;margin:auto;padding:clamp(16px,5vw,54px)}
header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;
 font:600 .79rem/1.4 ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;
 border-block:4px solid #172d39;border-bottom-width:1px;padding:12px 0}
h1,h2{font:normal clamp(2.45rem,7vw,4.35rem)/1.03 Georgia,serif;letter-spacing:-.04em;
 margin:27px 0 18px;text-wrap:balance}
h2{font-size:clamp(1.7rem,4vw,2.28rem);margin-top:35px}
p{max-width:71ch;margin:10px 0}
figure{margin:18px 0;padding:15px 0;border-block:1px solid #b7c3c4}
figcaption,footer{font-size:.91rem;color:#435960}
.line{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
.line b{white-space:nowrap}
.bar{width:100%;height:23px;display:flex;background:#dce3e5;margin:6px 0 16px}
.pick{background:#154963}
.extra{background:repeating-linear-gradient(130deg,#ae4127 0 5px,#d3643f 5px 8px)}
.ranges{margin:20px 0 12px}
.range{height:22px;position:relative;background:#e0e6e6;margin:6px 0 0}
.range span,.range i{position:absolute;inset-block:0;background:#126963}
.range i{top:-5px;bottom:-5px;width:3px;left:40%;background:#172d39;outline:1px solid white}
.scale{display:flex;justify-content:space-between;font-size:.78rem;margin:5px 0 16px;color:#435960}
aside{border-left:4px solid #ac4124;padding:14px 18px;background:#f4eae2;margin:20px 0}
table{border-collapse:collapse;width:100%;font-size:.95rem}
caption{text-align:left;margin:8px 0;color:#435960}
th,td{border-bottom:1px solid #b7c3c4;padding:10px 5px;text-align:right}
tr>*:first-child{text-align:left;padding-left:0}th{font-weight:600}
footer{margin-top:32px;padding-top:12px;border-top:2px solid #172d39}
a{color:#125878;text-underline-offset:3px}
a:focus-visible{outline:3px solid #a83a22;outline-offset:3px}
@media(max-width:520px){body{font-size:16px}table{font-size:.81rem}td,th{padding:8px 2px}
 header{font-size:.72rem}.line{font-size:.89rem}}
@media print{body{background:white;font-size:12pt}main{padding:0}
 figure,table,aside{break-inside:avoid}h2{break-after:avoid}.bar,.range{print-color-adjust:exact}}
"""


def interval(label, sample):
    total = sample["all"]
    lower, upper = total["additional_hits_bounds"]
    n = total["second_checks"]
    lo, hi = 100 * lower / n, 100 * upper / n
    if hi > 50:
        raise ValueError("Review the chart scale for this data")
    return f"""<div class="line"><span>{label} · {n} checks</span><b>{lo:.2f} to {hi:.2f}</b></div>
<div class="range" aria-hidden="true"><span style="left:{2*lo:.5f}%;width:{2*(hi-lo):.5f}%"></span><i></i></div>
<div class="scale" aria-hidden="true"><span>0</span><span>10</span><span>20</span>
<span>30</span><span>40</span><span>50</span></div>"""


def report(data):
    path = Path(__file__).resolve().parents[1] / "docs" / "Second alternatives.json"
    alt = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    if alt["source_sha256"] != data["archive"]:
        raise ValueError("Raw archive identifiers disagree")
    a, b = alt["same_day"], alt["same_day_12_20"]
    samples = [("1–60 s", archive(data["same_day"])),
               ("12–20 s", archive(data["same_day_12_20"]))]
    main = samples[0][1]
    c, m, total = main["complete"], main["incomplete"], main["all"]
    n, first, extra = c["groups"], c["recent_hits"], c["total_only"]
    both, checks = c["either_hits"], c["second_checks"]
    low, high = total["additional_hits_bounds"]
    minimum = max(0, (total["second_checks"] + 4) // 5 - low)
    table, ranges = [], []
    for label, sample in samples:
        complete = sample["complete"]
        table.append(f"""<tr><th scope="row">{label}</th><td>{complete['groups']}</td>
<td>{complete['second_checks']}</td><td>{complete['total_only']}</td>
<td>{100*complete['total_only']/complete['second_checks']:.2f}</td></tr>""")
        ranges.append(interval(label, sample))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="referrer" content="no-referrer">
<title>ReelScore | What is a second review worth?</title><style>{STYLE}</style></head>
<body><main><header><span>ReelScore / Short videos</span><span>2024 historical replay</span></header>
<h1>{checks} extra checks found {extra} more leaders.</h1>
<p>Start with the clip that gained the most views from day one to day two.
If a different clip had the most total views on day two, check that clip too.</p>
<p>A hit means the shortlist included a clip with the largest <strong>subsequent
view gain from day two to day 19</strong> in its group. Ties count once.</p>
<h2>How many groups did the picks cover?</h2>
<figure aria-label="Coverage of complete groups with one or two checks">
<div class="line"><span>Recent gain alone</span><b>{first} of {n} · {100*first/n:.2f}%</b></div>
<div class="bar" aria-hidden="true"><span class="pick" style="width:{100*first/n:.5f}%"></span></div>
<div class="line"><span>Either pick</span><b>{both} of {n} · {100*both/n:.2f}%</b></div>
<div class="bar" aria-hidden="true"><span class="pick" style="width:{100*first/n:.5f}%"></span>
<span class="extra" style="width:{100*extra/n:.5f}%"></span></div>
<figcaption>Each bar represents all {n} complete groups of 1–60 second clips.
The striped section shows {extra} recoveries among the {n-first} original misses.
Neither pick found a leader in {c['neither']} groups.</figcaption></figure>
<h2>What did the extra checks return?</h2>
<table><caption>Complete groups only. The rate is extra leaders found per 100 extra checks.</caption>
<thead><tr><th scope="col">Length</th><th scope="col">Groups</th>
<th scope="col">Extra<br>checks</th><th scope="col">Extra<br>hits</th>
<th scope="col">Rate</th></tr></thead><tbody>{''.join(table)}</tbody></table>
<h2>What else could we do with the same {checks} checks?</h2>
<p>We replayed the original {alt['source_rows']:,} rows. Only the choice of the second clip changed.
Keeping the total-view leader found <strong>{a['total_hits']} extra winners</strong>.
Reviewing the runner-up by recent growth found <strong>{a['runner_hits']}</strong>.
Choosing uniformly among the other clips would average <strong>{a['expected_random_hits']:.2f}</strong> on these same slots.</p>
<p>The runner-up alone recovered {a['runner_only']}, the total-view pick alone {a['total_only']}.
They both recovered {a['both']}. In {a['unresolved_distinct']} incomplete groups the alternatives differ.
The runner-up could finish anywhere from {a['net_total_minus_runner_bounds'][1]} behind to
{-a['net_total_minus_runner_bounds'][0]} ahead. Its advantage remains unsettled.</p>
<p>In the complete groups there were {a['tied_runner_slots']} ties for the runner-up.
Varying only that tie break gave {a['runner_tie_bounds'][0]} to {a['runner_tie_bounds'][1]} recoveries.</p>
<p>The overlapping 12–20 second sample yielded {b['runner_hits']} for the runner-up,
{b['total_hits']} for total views and {b['expected_random_hits']:.2f} expected at random in {b['checks']} checks.</p>
<h2>Could missing results change the decision?</h2>
<p>Of {total['groups']} groups in the wider sample, {m['groups']} lacked complete
follow-up. Of those, {m['second_checks']} needed a second check. Counting each as
a miss or a hit gives <strong>{low} to {high} recoveries in {total['second_checks']}
extra checks</strong>.</p>
<figure class="ranges" aria-label="Lower and upper bounds on extra hits per hundred extra checks">
{''.join(ranges)}
<figcaption>Extra hits per 100 checks, on a scale of 0 to 50. The vertical mark shows
an example target of 20. The ranges reflect missing outcomes only.</figcaption></figure>
<aside>To reach one recovery per five checks, at least <strong>{minimum} of those
{m['second_checks']} unresolved checks</strong> would need to find a missed leader.
The available results cannot settle that question.</aside>
<footer><p>Source · <a href="https://zenodo.org/records/14602718">Gustav Sloth's 2024 observations</a>.
ReelScore grouped clips by exact display name and shared first observation date.
Names can conflate channels. First observation may differ from upload.
This retrospective replay measures coverage of later view gains.
It cannot establish that an edit would improve views or revenue.</p>
<p><a href="Second%20look.md">Method and limitations</a> ·
<a href="Momentum%20results.json">Archived counts</a> · <a href="Second%20alternatives.json">Same-budget results</a></p></footer></main></body></html>
"""


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "docs" / "Momentum results.json"
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    sys.stdout.buffer.write(report(data).encode("utf-8"))
