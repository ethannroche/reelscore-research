"""Write the public results table. Every market, good or bad, with the numbers behind the label."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from . import backtest as bt

STALE_DAYS = 45


def table(results: dict, run_on: date) -> str:
    lines = [f"# reelscore results (backtest run {run_on.isoformat()})", "",
             "The model trains on earlier posts. The metadata replay leaves a seven-day gap before each "
             "prediction batch. A market label applies only to the pooled sample and expires "
             f"{STALE_DAYS} days after the run.", "",
             "| Market | Posts | Predictions | Spearman | 90% interval | Top third vs bottom | Within channel (n) | Market status |",
             "|---|---|---|---|---|---|---|---|"]
    for market, r in sorted(results.items()):
        ci = r.get("rank_corr_90ci")
        within = r.get("within_channel", {})
        channel = f"{within['median_rank_corr']} ({within['channels']})" if within.get("channels") else "n/a"
        lift = r.get("top_third_vs_bottom_third")
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            market, r.get("posts", 0), r.get("predictions", 0), r.get("rank_corr", "n/a"),
            f"{ci[0]} to {ci[1]}" if ci else "n/a", lift if lift is not None else "n/a",
            channel, r.get("status", "unproven")))
    for market, result in sorted(results.items()):
        if result.get("target"):
            lines += ["", f"Graded outcome for {market} is `{result['target']}`."]
    lines += ["", "The metadata model ranks views relative to the account's earlier median. "
              "Within channel reports the median correlation across accounts with at least 20 predictions. "
              "File-grade experiments can instead use sends plus half of saves per reach.", "",
              "The pooled gate requires at least 30 predictions, a rank correlation of 0.30 or higher, "
              "a positive lower bound on a 90% post-level bootstrap interval and a top-to-bottom ratio "
              "of at least 1.5. Posts from one account can be correlated, so these intervals may be narrow.", "",
              "These retrospective snapshots include counts observed at collection time. They do not establish "
              "prospective accuracy, performance for a particular creator or any sales impact."]
    return "\n".join(lines) + "\n"


def write(corpus: Path, out: Path, run_on: date | None = None) -> str:
    text = table(bt.run(corpus), run_on or date.today())
    out.write_text(text)
    return text


def is_stale(run_on: date, today: date) -> bool:
    return (today - run_on).days > STALE_DAYS
