"""Offline end-of-sample comparison. Counts were recorded at collection time."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from math import isfinite

import numpy as np

from . import corpus_model as cm
from .backtest import MIN_TRAIN

DRAWS = 5000


def paired_errors(accounts, actual, predicted, recent, seed=0):
    """Use the same posts for each method, then give each channel one vote."""
    errors = np.abs(np.column_stack((predicted, np.zeros(len(actual)), recent)) - actual[:, None])
    groups = defaultdict(list)
    for account, error in zip(accounts, errors, strict=True):
        groups[account].append(error)
    losses = np.array([np.mean(groups[a], axis=0) for a in sorted(groups)])
    estimates = losses.mean(axis=0)
    rng = np.random.default_rng(seed)
    baselines = {}
    for j, label in enumerate(("channel_median", "last_five_median"), start=1):
        delta = losses[:, 0] - losses[:, j]
        interval = None
        if len(delta) >= 2:
            # Sample intact pairs. Replicates condition on the fitted model and cutoff.
            draws = [rng.choice(delta, size=len(delta)).mean() for _ in range(DRAWS)]
            interval = np.percentile(draws, [2.5, 97.5]).round(4).tolist()
        baselines[label] = {
            "mean_channel_log_mae": round(float(estimates[j]), 4),
            "model_minus_baseline": round(float(delta.mean()), 4),
            "paired_channel_95ci": interval,
            "channels_model_lower_error": int((delta < 0).sum()),
        }
    return {"channels": len(groups), "predictions": len(actual),
            "model_mean_channel_log_mae": round(float(estimates[0]), 4),
            "baselines": baselines}


def evaluate(rows: list[dict], seed: int = 0) -> dict:
    """Split the whole market at one timestamp, with the last quarter held out."""
    eligible = []
    seen = set()
    for row in rows:
        views = cm._f(row.get("views"))
        if not (row.get("posted_at") and row.get("collected_at") and row.get("account")
                and isfinite(views) and views > 0):
            continue
        posted = cm._ts(row["posted_at"])
        if cm._ts(row["collected_at"]) - posted < timedelta(days=cm.MIN_AGE_DAYS):
            continue
        if row.get("post_id") and row["post_id"] in seen:
            raise ValueError("duplicate post_id in market")
        seen.add(row.get("post_id"))
        eligible.append((posted, row))
    out = {"posts": len(rows), "eligible": len(eligible), "design": "retrospective frozen holdout"}
    if not eligible:
        return {**out, "status": "no mature dated posts with account and positive views"}

    eligible.sort(key=lambda item: item[0])
    cutoff = eligible[3 * len(eligible) // 4][0]
    history_end = cutoff - timedelta(days=cm.KNOWN_AFTER_DAYS)
    train = [r for dt, r in eligible if dt <= history_end]
    test = [r for dt, r in eligible if dt >= cutoff]
    out.update(test_from=cutoff.isoformat(), history_through=history_end.isoformat(),
               embargoed=len(eligible) - len(train) - len(test), test_candidates=len(test))

    x, y, kept = cm.build(train + test, history_end=history_end)
    n = sum(cm._ts(r["posted_at"]) <= history_end for r in kept)
    out.update(training_rows=n, test_without_history=len(test) - (len(kept) - n))
    if n < MIN_TRAIN or n == len(kept):
        return {**out, "status": "insufficient training posts or no eligible test channels"}

    # Both columns describe the collection snapshot. Neither is a pre-post input.
    features = x[:, [k not in {"log_age_days", "log_followers"} for k in cm.KEYS]]
    name, predict = cm.fit_model(features[:n], y[:n])
    accounts = [r["account"] for r in kept[n:]]
    # Targets are log(views / frozen channel median), so the first baseline is zero.
    recent = x[n:, cm.KEYS.index("account_momentum")]
    metrics = paired_errors(accounts, y[n:], predict(features[n:]), recent, seed)
    return {**out, "status": "ok", "model": name, **metrics}
