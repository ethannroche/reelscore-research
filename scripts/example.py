"""Write a deterministic corpus of fictional posts for the offline walkthrough."""

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reelscore.collect import FIELDS


def posts():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    snapshot = start + timedelta(days=130)
    for index in range(32):
        for studio in range(1, 7):
            # Vary audience size and inject two outliers per studio.
            base = 1200 * studio
            factor = 3 if index in (10, 25) else 1
            views = base * factor + ((17 * index + 31 * studio) % 13) * 40
            yield {
                "platform": "synthetic",
                "niche": "studio",
                "account": f"studio-{studio}",
                "post_id": f"clip-{studio}-{index:02d}",
                "posted_at": (start + timedelta(days=index * 3, hours=studio)).isoformat(),
                "collected_at": snapshot.isoformat(),
                "duration_s": 14 + index % 5,
                "caption": f"Studio lighting exercise {index + 1}",
                "views": views,
                "source": "synthetic",
            }


def write(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(posts())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/example.csv"))
    args = parser.parse_args()
    try:
        write(args.out)
    except OSError as exc:
        parser.error(str(exc))
