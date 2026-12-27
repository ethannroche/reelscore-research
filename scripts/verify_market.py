"""Explore sensitivity to the largest channels or to selected account features.

Usage: python -m scripts.verify_market data/example.csv synthetic/studio shipped
Modes are shipped, content and top5. This diagnostic uses fewer refits than
the full backtest. The content check still uses other-channel title matches.
"""
from bisect import bisect_right
from datetime import timedelta
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from reelscore import backtest as bt
from reelscore import corpus_model as cm

REFITS = 12
ACCOUNT_KEYS = ["momentum_3", "account_momentum", "momentum_10", "last_post", "momentum_ewma",
                "account_spread", "log_n_prior", "similar_own", "token_history", "log_followers", "log_gap_days",
                "rel_duration", "rel_title_len", "rel_hashtags", "rel_caption_chars"]


def blind(x, y, kept):
    dates = [cm._ts(r["posted_at"]) for r in kept]
    lag = timedelta(days=cm.KNOWN_AFTER_DAYS)
    cutoffs = [bisect_right(dates, d - lag, hi=i) for i, d in enumerate(dates)]
    start = next((i for i, n in enumerate(cutoffs) if n >= bt.MIN_TRAIN), len(y))
    if len(y) - start < 5:
        raise ValueError("too few predictions after the label lag")
    step = max(1, (len(y) - start) // REFITS)
    predictions = np.zeros(len(y) - start)
    for i in range(start, len(y), step):
        end = cutoffs[i]
        _, predict = cm.fit_model(x[:end], y[:end])
        predictions[i - start:i - start + step] = predict(x[i:i + step])
    return predictions, y[start:]


def main(path, market, check):
    rows = bt.load(Path(path))[market]
    x, y, kept = cm.build(rows)
    out = {}
    if check == "content":
        return content(x, y, kept)
    if check == "top5":
        return top5(rows)
    p, t = blind(x, y, kept)
    out["shipped"] = round(bt.spearman(p, t), 3)
    by = defaultdict(list)
    for r, pi, ti in zip(kept[-len(p):], p, t):
        by[r["account"]].append((pi, ti))
    within = [bt.spearman(np.array([a for a, _ in v]), np.array([b for _, b in v])) for v in by.values() if len(v) >= 20]
    out["within_channel_median"] = round(float(np.median(within)), 3) if within else None
    out["within_channel_n"] = len(within)
    return out


def content(x, y, kept):
    out = {}
    xc = x.copy()
    for k in ACCOUNT_KEYS:
        xc[:, cm.KEYS.index(k)] = 0.0
    pc, tc = blind(xc, y, kept)
    out["content_only"] = round(bt.spearman(pc, tc), 3)
    return out


def top5(rows):
    out = {}
    big = {a for a, _ in Counter(r["account"] for r in rows).most_common(5)}
    rest = [r for r in rows if r["account"] not in big]
    xr, yr, kept = cm.build(rest)
    pr, tr = blind(xr, yr, kept)
    out["without_top5_channels"] = round(bt.spearman(pr, tr), 3)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] not in ("shipped", "content", "top5"):
        sys.exit(__doc__)
    try:
        print(sys.argv[2], sys.argv[3], main(*sys.argv[1:]), flush=True)
    except (KeyError, ValueError, OSError) as exc:
        sys.exit(f"Cannot run market diagnostic: {exc}")
