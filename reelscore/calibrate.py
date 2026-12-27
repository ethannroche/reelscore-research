"""Explore checklist weights using owner-provided logs.

Each row includes file,hook,pace,sound_off,audio,share,reach,sends,saves,comments.
The response is (sends + 0.5 * saves) / reach. Collect at consistent ages.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from .score import DEFAULT_WEIGHTS, WEIGHTS_FILE

MIN_ROWS = 20
KEYS = list(DEFAULT_WEIGHTS)


def _rank(x: np.ndarray) -> np.ndarray:
    """Average tied ranks. Equal scores carry no evidence about relative order."""
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(counts) - (counts + 1) / 2)[inverse]


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra, rb = _rank(a), _rank(b)
    if ra.std() == 0 or rb.std() == 0:
        return 0.0
    return float(np.corrcoef(ra, rb)[0, 1])


def read_log(path: Path) -> tuple[np.ndarray, np.ndarray]:
    rows = [r for r in csv.DictReader(path.open()) if float(r["reach"] or 0) > 0]
    x = np.array([[float(r[k]) for k in KEYS] for r in rows], dtype=float)
    y = np.array([(float(r["sends"]) + 0.5 * float(r["saves"])) / float(r["reach"]) for r in rows])
    return x, y


def _weights(x, y, ridge):
    """Fit preprocessing and positive checklist weights on training rows only."""
    xs = (x - x.mean(0)) / (x.std(0) + 1e-9)
    ys = (y - y.mean()) / (y.std() + 1e-9)
    raw = np.linalg.solve(xs.T @ xs + ridge * np.eye(len(KEYS)), xs.T @ ys)
    positive = np.clip(raw, 0.02, None)
    return np.round(positive / positive.sum(), 3)


def fit(path: Path, ridge: float = 1.0) -> dict:
    x, y = read_log(path)
    n = len(y)
    report = {"rows": n, "min_rows": MIN_ROWS}
    if n == 0:
        return {**report, "status": "no results logged yet", "weights": DEFAULT_WEIGHTS}
    prior = np.array([DEFAULT_WEIGHTS[k] for k in KEYS])
    report["rank_corr_priors"] = round(spearman(x @ prior, y), 3)
    if n < MIN_ROWS:
        return {**report, "status": f"need {MIN_ROWS - n} more posted reels before fitting",
                "weights": DEFAULT_WEIGHTS}
    preds = np.zeros(n)
    for i in range(n):
        keep = np.arange(n) != i
        fold = _weights(x[keep], y[keep], ridge)
        preds[i] = (x[i] @ fold) / fold.sum()
    w = _weights(x, y, ridge)
    report["rank_corr_fitted_loo"] = round(spearman(preds, y), 3)
    weights = {k: round(float(v), 3) for k, v in zip(KEYS, w)}
    better = report["rank_corr_fitted_loo"] > report["rank_corr_priors"]
    report["status"] = "fitted weights saved" if better else "fit is no better than priors, no weights written"
    report["weights"] = weights if better else DEFAULT_WEIGHTS
    if better:
        WEIGHTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        WEIGHTS_FILE.write_text(json.dumps(
            {"weights": weights, "basis": f"fitted on {n} posted reels, leave-one-out rank corr "
                                          f"{report['rank_corr_fitted_loo']}"}, indent=2))
    return report


def hookcheck(path: Path) -> dict:
    """Most direct test of the hook grader: higher hook score should mean a lower skip rate."""
    if not path.exists():
        return {"status": f"no {path}; log one row per reel: hook (from grade) and skip_rate (from insights)"}
    rows = [r for r in csv.DictReader(path.open()) if r.get("hook") and r.get("skip_rate")]
    n = len(rows)
    if n < MIN_ROWS:
        return {"rows": n, "status": f"need {MIN_ROWS - n} more reels with both a hook score and a skip rate"}
    h = np.array([float(r["hook"]) for r in rows])
    s = np.array([float(r["skip_rate"]) for r in rows])
    corr = spearman(h, s)
    return {"rows": n, "rank_corr_hook_vs_skip": round(corr, 3),
            "status": "negative association in this log" if corr <= -0.3 else "no strong negative association in this log"}
