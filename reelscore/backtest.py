"""Retrospective replay by platform and niche.

With file grades, evaluate sends and saves relative to reach or use reach
relative to an account median. With collected metadata, evaluate log views
relative to account history. The 'proven' status is a sample threshold only.
"""
from __future__ import annotations

import csv
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np

from . import corpus_model as cm
from .calibrate import KEYS, spearman
from .score import DEFAULT_WEIGHTS

MIN_TRAIN = 20   # posts needed before the first prediction
MIN_TEST = 30    # predictions needed before a market may be called "proven"
PROVEN_CORR = 0.30
PROVEN_LIFT = 1.5


def _target(r: dict) -> float:
    reach = float(r.get("reach") or 0)
    sends, saves = float(r.get("sends") or 0), float(r.get("saves") or 0)
    if sends + saves > 0 and reach > 0:
        return (sends + 0.5 * saves) / reach
    med = float(r.get("account_median") or 0)
    return reach / med if med > 0 else 0.0


def load(path: Path) -> dict[str, list[dict]]:
    markets: dict[str, list[dict]] = defaultdict(list)
    for r in csv.DictReader(path.open()):
        markets[f"{r['platform']}/{r['niche']}"].append(r)
    for rows in markets.values():
        rows.sort(key=lambda r: r["posted_at"])
    return markets


def _fit(x: np.ndarray, y: np.ndarray, ridge: float = 1.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mu, sd = x.mean(0), x.std(0) + 1e-9
    xs, ys = (x - mu) / sd, (y - y.mean()) / (y.std() + 1e-9)
    w = np.linalg.solve(xs.T @ xs + ridge * np.eye(x.shape[1]), xs.T @ ys)
    return w, mu, sd


def walk_forward(rows: list[dict], seed: int = 0) -> dict:
    x = np.array([[float(r[k]) for k in KEYS] for r in rows])
    y = np.array([_target(r) for r in rows])
    n = len(y)
    out = {"posts": n}
    if n < MIN_TRAIN + 5:
        return {**out, "status": "unproven", "why": f"{n} posts; need {MIN_TRAIN + MIN_TEST} to judge"}
    preds, truth, prior_scores = [], [], []
    prior = np.array([DEFAULT_WEIGHTS[k] for k in KEYS])
    for i in range(MIN_TRAIN, n):
        w, mu, sd = _fit(x[:i], y[:i])
        preds.append(float(((x[i] - mu) / sd) @ w))
        prior_scores.append(float(x[i] @ prior))
        truth.append(y[i])
    p, t, q = np.array(preds), np.array(truth), np.array(prior_scores)
    k = max(1, len(p) // 3)
    order = np.argsort(p)
    top, bottom = t[order[-k:]].mean(), t[order[:k]].mean()
    lift = float(top / bottom) if bottom > 0 else float("inf")
    rng = np.random.default_rng(seed)
    boots = [spearman(p[idx], t[idx]) for idx in (rng.integers(0, len(p), len(p)) for _ in range(500))]
    lo, hi = np.percentile(boots, [5, 95])
    corr = spearman(p, t)
    proven = len(p) >= MIN_TEST and lo > 0 and corr >= PROVEN_CORR and lift >= PROVEN_LIFT
    return {**out, "predictions": len(p), "rank_corr": round(corr, 3),
            "rank_corr_90ci": [round(float(lo), 3), round(float(hi), 3)],
            "rank_corr_priors_only": round(spearman(q, t), 3),
            "top_third_vs_bottom_third": round(lift, 2),
            "status": "proven" if proven else "unproven",
            "why": "" if proven else f"needs {MIN_TEST}+ predictions, corr >= {PROVEN_CORR} with a 90% interval above 0, lift >= {PROVEN_LIFT}"}


def _send_save_rate(r: dict):
    try:
        reach = float(r["reach"])
        return (float(r.get("shares") or 0) + 0.5 * float(r.get("saves") or 0)) / reach if reach > 0 else None
    except (KeyError, TypeError, ValueError):
        return None


def walk_forward_corpus(rows: list[dict], seed: int = 0) -> dict:
    """Walk-forward on a collected corpus. Main label: views vs the account's usual.

    Second label, only for rows with owner insights (our reels, connected accounts): sends plus half
    of saves, per reach. It is reported next to the main label and never decides proven/unproven.
    """
    x, y, kept = cm.build(rows)
    n = len(y)
    out = {"posts": len(rows), "usable": n}
    if n < MIN_TRAIN + 5:
        return {**out, "model": "none", "status": "unproven",
                "why": f"{n} usable posts (each account needs {cm.MIN_HISTORY} earlier posts that are "
                       f"{cm.KNOWN_AFTER_DAYS}+ days old, and the post itself must be {cm.MIN_AGE_DAYS}+ days old); "
                       f"need {MIN_TRAIN + MIN_TEST}"}
    # Apply the same maturity lag to labels as to account-history features. Even the
    # first post of a batch must be old enough to know each training outcome.
    dates = [cm._ts(r["posted_at"]) for r in kept]
    lag = timedelta(days=cm.KNOWN_AFTER_DAYS)
    cutoff = [bisect_right(dates, d - lag, hi=i) for i, d in enumerate(dates)]
    start = next((i for i, count in enumerate(cutoff) if count >= MIN_TRAIN), n)
    out.update({"lag_days": cm.KNOWN_AFTER_DAYS, "predictions": n - start})
    if n - start < 5:
        return {**out, "model": "none", "status": "unproven", "why": "too few predictions after the label lag"}
    step = max(1, (n - start) // 40)
    p, name = np.zeros(n - start), "ridge"
    for i in range(start, n, step):
        train = cutoff[i]
        name, predict = cm.fit_model(x[:train], y[:train])
        p[i - start:i - start + step] = predict(x[i:i + step])
    t = y[start:]
    ratio = np.exp(t)  # views relative to the account's usual
    k = max(1, len(p) // 3)
    order = np.argsort(p)
    # medians, not means: a handful of viral posts would otherwise decide the lift
    lift = float(np.median(ratio[order[-k:]]) / np.median(ratio[order[:k]]))
    rng = np.random.default_rng(seed)
    boots = [spearman(p[idx], t[idx]) for idx in (rng.integers(0, len(p), len(p)) for _ in range(500))]
    lo, hi = np.percentile(boots, [5, 95])
    corr = spearman(p, t)
    proven = len(p) >= MIN_TEST and lo > 0 and corr >= PROVEN_CORR and lift >= PROVEN_LIFT
    w, *_ = cm.fit(x, y)
    top = np.argsort(-np.abs(w))[:5]
    out.update({"model": name, "predictions": len(p), "rank_corr": round(corr, 3),
                "rank_corr_90ci": [round(float(lo), 3), round(float(hi), 3)],
                "rank_corr_age_only": round(spearman(x[start:, cm.KEYS.index("log_age_days")], t), 3),
                "top_third_vs_bottom_third": round(lift, 2),
                "top_third_beat_usual": round(float((t[order[-k:]] > 0).mean()), 2),
                "bottom_third_beat_usual": round(float((t[order[:k]] > 0).mean()), 2),
                "strongest_linear_features": {cm.KEYS[i]: round(float(w[i]), 3) for i in top}})
    # A market-level result can be dominated by account momentum. Measure the
    # actual use case separately without exposing account names in the report.
    channels = defaultdict(list)
    for i, r in enumerate(kept[start:]):
        if r.get("account"):
            channels[r["account"]].append(i)
    within = [spearman(p[group], t[group]) for group in channels.values() if len(group) >= MIN_TRAIN]
    out["within_channel"] = {"channels": len(within), "minimum_predictions": MIN_TRAIN,
                             "median_rank_corr": round(float(np.median(within)), 3) if within else None}
    rates = [(_send_save_rate(r), pi) for r, pi in zip(kept[start:], p)]
    rates = [(s, pi) for s, pi in rates if s is not None]
    if len(rates) >= MIN_TRAIN:
        out["second_label_send_save_rate"] = {"posts": len(rates), "rank_corr": round(
            spearman(np.array([pi for _, pi in rates]), np.array([s for s, _ in rates])), 3)}
    elif rates:
        out["second_label_send_save_rate"] = {"posts": len(rates), "status": f"need {MIN_TRAIN} posts with owner insights"}
    out.update({"status": "proven" if proven else "unproven",
                "why": "" if proven else f"needs {MIN_TEST}+ predictions, corr >= {PROVEN_CORR} with a 90% interval above 0, lift >= {PROVEN_LIFT}"})
    return out


def run(path: Path) -> dict:
    out = {}
    for market, rows in sorted(load(path).items()):
        graded = all((r.get("hook") or "") != "" for r in rows)
        out[market] = walk_forward(rows) if graded else walk_forward_corpus(rows)
    return out
