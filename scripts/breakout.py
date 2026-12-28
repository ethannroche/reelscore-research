"""Out-of-time replay of whether changing daily gains help forecast tripling."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from math import floor, log10
from statistics import mean

from scripts.momentum import RAW, read_rows

CUT = date(2024, 11, 1)
END = date(2024, 12, 4) - timedelta(days=19)


def examples(rows):
    counts = Counter(r["video_id"] for r in rows)
    for r in rows:
        duration = float(r["duration"] or 0)
        if not (1 <= duration <= 60 and counts[r["video_id"]] == 1 and r["channel_id"]):
            continue
        if not all(r[k] for k in ("day0", "day1", "day2")):
            continue
        a, b, c = (int(r[k]) for k in ("day0", "day1", "day2"))
        if not (0 <= a <= b <= c and c >= 100):
            continue
        yield dict(start=date.fromisoformat(r["date"]), channel=r["channel_id"],
                   size=(floor(log10(c)), (duration-1)//15),
                   rising=c-b > b-a, early=c,
                   final=int(r["day19"]) if r["day19"] else None)


def rates(group, factor=3):
    out = {}
    for label, sign in [("accelerating", True), ("other", False)]:
        selected = [x for x in group if x["rising"] == sign]
        valid = [x for x in selected if x["final"] is not None]
        n, k = len(selected), len(valid)
        hits = sum(x["final"] >= factor*x["early"] for x in valid)
        out[label] = dict(planned=n, missing=n-k, scored=k, hits=hits,
                          observed_pct=round(100*hits/k, 4) if k else None,
                          possible_pct=[round(100*i/n, 4) for i in (hits, hits+n-k)] if n else None)
    return out


def fit(training, factor=3):
    """Shrink sparse counts towards a common training frequency, using 20 pseudo-observations."""
    counts = defaultdict(Counter)
    known = [r for r in training if r["final"] is not None]
    if not known:
        raise ValueError("no training outcomes")
    for row in known:
        y = int(row["final"] >= factor*row["early"])
        for key in ((), row["size"], (*row["size"], row["rising"])):
            counts[key][y] += 1
    base = counts[()][1] / len(known)
    return {k: (c[1]+20*base)/(sum(c.values())+20) for k, c in counts.items()}


def evaluate(training, group, factor=3):
    table = fit(training, factor)
    scored = [r for r in group if r["final"] is not None]
    if not scored:
        return None

    def predictions(x):
        simple = table.get(x["size"], table[()])
        return table[()], simple, table.get((*x["size"], x["rising"]), simple)

    forecasts = [predictions(r) for r in scored]
    truth = [int(r["final"] >= factor*r["early"]) for r in scored]
    result = dict(planned=len(group), scored=len(scored), hits=sum(truth),
                  names=len({r["channel"] for r in scored}), scores={})
    for i, label in enumerate(("constant", "size_length", "size_length_acceleration")):
        preds = [p[i] for p in forecasts]
        squared = [(v-y)**2 for v, y in zip(preds, truth)]
        by_name = defaultdict(list)
        for row, err in zip(scored, squared):
            by_name[row["channel"]].append(err)
        result["scores"][label] = dict(
            forecast_pct=round(mean(preds)*100, 6),
            brier=round(mean(squared), 8),
            equal_name_brier=round(mean(mean(g) for g in by_name.values()), 8),
        )
    return result


def study(rows):
    data = list(examples(rows))
    train = [r for r in data if r["start"]+timedelta(days=19) < CUT]
    seen = {r["channel"] for r in train}
    window = [r for r in data if CUT <= r["start"] <= END]
    late = [r for r in data if r["start"] > END]
    novel = [r for r in window if r["channel"] not in seen]
    return dict(archive=RAW, source_rows=len(rows), eligible=len(data),
                embargoed=len(data)-len(train)-len(window)-len(late),
                train=rates(train), test=rates(window), later=rates(late),
                forecast=evaluate(train, window), unseen_names=evaluate(train, novel),
                alternative_targets={str(k):evaluate(train, window, k) for k in [2, 5]},
                later_complete=evaluate(train, late))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    print(json.dumps(study(read_rows(parser.parse_args().archive)), indent=2, allow_nan=False))
