"""Script-free matched opening report. Do not embed account details or transcripts."""
from html import escape as esc

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f5ee;color:#102c34;font:16px/1.55 system-ui,sans-serif;
font-variant-numeric:tabular-nums}main{max-width:815px;margin:auto;padding:32px clamp(16px,5vw,48px)}
h1,h2{font:normal 2.1rem/1.09 Georgia,serif;letter-spacing:-.035em;margin:.4em 0}
h1{font-size:clamp(2.5rem,6vw,4.3rem)}p{margin:.8em 0}header{border-top:5px solid;padding-top:15px}
header,small,footer{color:#364f52}section,footer{border-top:1px solid #9faeab;padding:20px 0;margin-top:15px}
small{font-weight:700;letter-spacing:.06em;text-transform:uppercase}a{color:#005749;text-underline-offset:3px}
table{border-collapse:collapse;table-layout:fixed;width:100%;font-size:clamp(.73rem,2.4vw,.96rem)}
td,th{padding:8px 2px;text-align:right;border-bottom:1px solid #b4c3c0}th:first-child{text-align:left;width:38%}
caption{text-align:left;margin-bottom:10px}aside{padding:16px 20px;background:#0f4145;color:#fff9e7;
border-left:4px solid #c9723b;margin:20px 0}footer{font-size:.9rem}strong{font-weight:680}
h1,p,th,td,aside{overflow-wrap:anywhere}
.bar{height:14px;background:#d5dfd8;margin:.5rem 0 1rem}.bar span{display:block;background:#07685b;height:100%}
@media print{body{background:#fff}section{break-inside:avoid}aside{background:#fff;color:#132c34}}
"""


def shell(title, body):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{esc(title)} | ReelScore</title><style>{STYLE}</style></head>
<body><main>{body}</main></body></html>
"""


def counts(source):
    return ", ".join(f"{esc(k.replace('_', ' '))} {n}" for k, n in sorted(source.items()) if n) or "none"


def render(data):
    def value(r):
        if r["typical_gap"] is None:
            return "No data"
        suffix = "" if r["supported"] else " *"
        return f"{r['typical_gap']:+,.2f}{suffix}<br><small>{r['pairs']} / {r['accounts']}</small>"

    labels = {"held3_pp": "Hold at 3 s · pp", "completion_pp": "Finish · pp",
              "nonfollower_pp": "Non-follower reach · pp", "shares_per_1000": "Shares per 1,000 reached",
              "saves_per_1000": "Saves per 1,000 reached", "views24": "Views in 24 h",
              "added_views": "Views added, day 1 to 7", "tripled_pp": "Tripled by day 7 · pp"}
    a, b = data["windows"]["early"], data["windows"]["later"]
    rows = "".join(f'<tr><th scope="row">{label}</th><td>{value(a["metrics"][k])}</td>'
                   f'<td>{value(b["metrics"][k])}</td></tr>' for k, label in labels.items())
    names = esc(data["test"])+" vs "+esc(data["control"])
    comparisons = []
    for period, window in [("Earlier", a), ("Later", b)]:
        low, high = window["net_win_bounds"]
        comparisons.append(f"""<p><strong>{period} · {window["status"]}</strong><br>
{window["test_wins"]} test wins, {window["control_wins"]} control wins,
{window["ties"]} ties and {window["unresolved"]} unresolved in {window["matched"]} pairs.
The test could finish between {low:+} and {high:+} net wins.</p>""")
    label = "Synthetic demonstration" if data.get("demo") else "Owner-supplied data"
    return shell("Matched openings", f"""<header><small>ReelScore / {label}</small>
<h1>{names}</h1><p>Same account, topic, format and platform. Pair within two seconds of length and
seven days of publication. Compare views added between hours 24 and 168.</p></header>
<aside><strong>Next test</strong><br>{esc(data["next_test"])}</aside>
<section><h2>Did growth continue?</h2>{''.join(comparisons)}
<p>Net wins are test wins minus control wins. The range gives each unresolved pair to either side.
Ties add zero. It does not include sampling uncertainty.</p></section>
<section><h2>Where did the openings differ?</h2>
<table><caption>Test minus control. Each cell shows a gap, then contributing pairs / accounts.</caption>
<thead><tr><th scope="col">Metric</th><th scope="col">Earlier</th><th scope="col">Later</th></tr></thead><tbody>{rows}</tbody></table>
<p>Each account contributes its median paired gap. We report the median across accounts.
“pp” means percentage points. * Fewer than 10 pairs or 3 accounts. These cells are descriptive only.</p>
<p>Early measures cover all first-day eligible pairs. Later numbers require matched organic follow-up.
A rate needs both denominators to reach 100. A missing measure stays unknown.</p></section>
<section><h2>Coverage</h2><p>{data["inputs"]} posts. First-day traffic · {counts(data["traffic24"])}.
Excluded before pairing or unmatched · {counts(data["excluded"])}.
Week-one traffic among matched posts · {counts(data["matched_traffic168"])}.</p>
<p>Later period starts {esc(data["split"])}. Earlier posts must reach the end of the seven-day window before this cutoff.</p></section>
<footer>Source labels come from the supplied records. The tool cannot verify ad exposure, distinguish creator effects
from distribution or establish causation. Confirm a change with new randomized comparisons.</footer>""")
