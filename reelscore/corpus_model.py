"""Construct features in publication order from a dated snapshot.

The target is log views relative to the same account's earlier median.
Collection-time counts can include growth that happened after later posts.
The age cutoff reduces overlap but cannot reconstruct earlier observations.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

import numpy as np

from .text import SECOND_PERSON, SETUP, STAKES

MIN_HISTORY = 5      # earlier posts an account needs before one of its posts is used
MIN_AGE_DAYS = 7     # views still climb in the first days; younger posts are left out
K_SIMILAR = 5
GBM_MIN_ROWS = 300   # below this the trees have too little to split on; ridge is used
KNOWN_AFTER_DAYS = 7  # an earlier post's views only count as known once it is this old at posting time
_TOKEN = re.compile(r"[a-z0-9']{3,}")
_STOP = frozenset("the and for you your with this that are how why what from have will can not but all get shorts short".split())
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_MONEY = re.compile(r"[$₹€£]|\b\d+k\b|million|billion", re.I)
_SEND = re.compile(r"\b(send|tag|share)\b", re.I)
_COMMENT = re.compile(r"\bcomment\b", re.I)
_POV = re.compile(r"^\s*(pov|when (you|your)|me when|that moment when|nobody:)", re.I)
_LIST = re.compile(r"\b\d+\s+(ways|tips|things|mistakes|rules|signs|habits|steps|reasons)\b", re.I)
_SERIES = re.compile(r"\b(part|pt\.?|day|episode|ep\.?)\s*\d+\b", re.I)

KEYS = ["log_age_days", "log_followers", "log_duration", "hour_sin", "hour_cos", "weekend",
        "log_caption_chars", "hashtags", "second_person", "question", "has_number", "stakes",
        "setup_opener", "send_prompt", "comment_prompt", "pov_format", "list_format", "series_format",
        "log_gap_days", "momentum_3", "account_momentum", "momentum_10", "last_post", "momentum_ewma",
        "account_spread", "log_n_prior", "similar_own", "similar_other", "token_history",
        "title_len", "title_words", "title_caps", "title_emoji", "title_money", "title_excl",
        "title_hashtag", "under_15s", "over_60s",
        "rel_duration", "rel_title_len", "rel_hashtags", "rel_caption_chars"]
_REL = {"rel_duration": "log_duration", "rel_title_len": "title_len", "rel_hashtags": "hashtags",
        "rel_caption_chars": "log_caption_chars"}


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00").replace("+0000", "+00:00"))


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _title(text: str) -> str:
    return text.strip().split("\n")[0]


def _tokens(text: str) -> set[str]:
    """Words of the title line. Descriptions are mostly boilerplate links and drown the signal."""
    return {t for t in _TOKEN.findall(_title(text).lower()) if t not in _STOP}


def _caption(text: str) -> dict:
    first = text.strip().split("\n")[0][:200]
    return {
        "log_caption_chars": math.log1p(len(text)),
        "hashtags": float(len(re.findall(r"#\w+", text))),
        "second_person": float(bool(SECOND_PERSON.search(first))),
        "question": float("?" in first),
        "has_number": float(bool(re.search(r"\d", first))),
        "stakes": float(bool(STAKES.search(text))),
        "setup_opener": float(bool(SETUP.search(first))),
        "send_prompt": float(bool(_SEND.search(text))),
        "comment_prompt": float(bool(_COMMENT.search(text))),
        "pov_format": float(bool(_POV.search(first))),
        "list_format": float(bool(_LIST.search(first))),
        "series_format": float(bool(_SERIES.search(first))),
    }


def _own(posted: datetime, age: float, r: dict) -> dict:
    """Features of the post itself: nothing here depends on any other post."""
    text = r.get("caption", "") or ""
    title, hour, dur = _title(text), posted.hour + posted.minute / 60, _f(r.get("duration_s"))
    return {
        "log_age_days": math.log1p(age) if age == age else 0.0,
        "log_followers": math.log1p(_f(r.get("followers"))),
        "log_duration": math.log1p(dur),
        "hour_sin": math.sin(2 * math.pi * hour / 24),
        "hour_cos": math.cos(2 * math.pi * hour / 24),
        "weekend": float(posted.weekday() >= 5),
        **_caption(text),
        "title_len": math.log1p(len(title)),
        "title_words": float(len(title.split())),
        "title_caps": sum(c.isupper() for c in title) / (len(title) or 1),
        "title_emoji": float(bool(_EMOJI.search(title))),
        "title_money": float(bool(_MONEY.search(title))),
        "title_excl": float("!" in title),
        "title_hashtag": float("#" in title),
        "under_15s": float(0 < dur < 15),
        "over_60s": float(dur > 60),
    }


def _similar(toks: set[str], pool) -> float:
    best = sorted(((len(toks & t) / (len(toks | t) or 1), y) for t, y in pool), reverse=True)[:K_SIMILAR]
    top = [y for s, y in best if s > 0]
    return float(np.mean(top)) if len(top) >= 2 else 0.0


def build(rows: list[dict], *, history_end: datetime | None = None) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Build one market. Posts after history_end can be scored but never enter any history."""
    usable = []
    for r in rows:
        if not r.get("posted_at") or _f(r.get("views")) <= 0:
            continue
        posted = _ts(r["posted_at"])
        seen = _ts(r["collected_at"]) if r.get("collected_at") else None
        age = (seen - posted).total_seconds() / 86400 if seen else float("nan")
        usable.append((posted, age, r))
    usable.sort(key=lambda t: t[0])

    history: dict[str, list[tuple[datetime, float, dict]]] = defaultdict(list)
    past: list[tuple[datetime, set[str], float, str]] = []   # kept earlier posts in this market
    known = 0                                                  # past[:known] were old enough at this post's time
    token_sum: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    xs, ys, kept = [], [], []
    for posted, age, r in usable:
        acct, views = r.get("account", ""), _f(r["views"])
        cut = posted - timedelta(days=KNOWN_AFTER_DAYS)
        while known < len(past) and past[known][0] <= cut:
            for t in past[known][1]:
                token_sum[t][0] += past[known][2]
                token_sum[t][1] += 1
            known += 1
        earlier = history[acct]
        prior = [h[1] for h in earlier if h[0] <= cut]
        f = _own(posted, age, r)
        if len(prior) >= MIN_HISTORY and not (age < MIN_AGE_DAYS):
            logs = np.log(prior)
            base = math.log(median(prior))
            y = math.log(views) - base
            toks = _tokens(r.get("caption", ""))
            seen_toks = [token_sum[t] for t in toks if token_sum[t][1] >= 5]
            last10 = logs[-10:]
            f.update({
                "log_gap_days": math.log1p(max((posted - earlier[-1][0]).total_seconds(), 0) / 86400),
                "momentum_3": float(np.median(logs[-3:]) - base),
                "account_momentum": float(np.median(logs[-5:]) - base),
                "momentum_10": float(np.median(last10) - base),
                "last_post": float(logs[-1] - base),
                "momentum_ewma": float(np.average(last10, weights=0.7 ** np.arange(len(last10))[::-1]) - base),
                "account_spread": float(logs.std()),
                "log_n_prior": math.log1p(len(prior)),
                "similar_own": _similar(toks, ((t, py) for _, t, py, a in past[:known] if a == acct)),
                "similar_other": _similar(toks, ((t, py) for _, t, py, a in past[:known] if a != acct)),
                "token_history": float(np.mean([s / n for s, n in seen_toks])) if seen_toks else 0.0,
            })
            for rel, src in _REL.items():   # this post against the account's own habit
                f[rel] = f[src] - float(np.median([h[2][src] for h in earlier])) if len(earlier) >= MIN_HISTORY else 0.0
            xs.append([f[k] for k in KEYS])
            ys.append(y)
            kept.append(r)
            if history_end is None or posted <= history_end:
                past.append((posted, toks, y, acct))
        if history_end is None or posted <= history_end:
            earlier.append((posted, views, {src: f[src] for src in _REL.values()}))
    x = np.array(xs, dtype=float).reshape(len(xs), len(KEYS))
    return x, np.array(ys, dtype=float), kept


def fit(x: np.ndarray, y: np.ndarray, ridge: float = 3.0) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    mu, sd = x.mean(0), x.std(0) + 1e-9
    xs = (x - mu) / sd
    w = np.linalg.solve(xs.T @ xs + ridge * np.eye(x.shape[1]), xs.T @ (y - y.mean()))
    return w, mu, sd, float(y.mean())


def fit_model(x: np.ndarray, y: np.ndarray):
    """Trees when there is enough data, ridge otherwise. Returns (name, predict function)."""
    if len(y) >= GBM_MIN_ROWS:
        from sklearn.ensemble import HistGradientBoostingRegressor
        m = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=30,
                                          l2_regularization=1.0, loss="absolute_error", random_state=0).fit(x, y)
        return "gradient boosting", m.predict
    w, mu, sd, y0 = fit(x, y)
    return "ridge", lambda a: y0 + ((a - mu) / sd) @ w


def predict_new(rows: list[dict], new: dict) -> dict:
    """Score an unposted post against one market's corpus: expected views vs the account's usual."""
    acct = new.get("account", "")
    mine = sorted(_ts(r["posted_at"]) for r in rows if r.get("account") == acct and _f(r.get("views")) > 0)
    if len(mine) < MIN_HISTORY:
        return {"status": f"account {acct!r} has {len(mine)} posts in the corpus; need {MIN_HISTORY}"}
    latest = max(_ts(r["posted_at"]) for r in rows if r.get("posted_at"))
    posted = _ts(new["posted_at"]) if new.get("posted_at") else latest + timedelta(days=KNOWN_AFTER_DAYS)
    if posted <= latest:
        return {"status": "posted_at must be later than every post in the corpus"}
    probe = {**new, "posted_at": posted.isoformat(), "views": "1", "post_id": "__new__",
             "collected_at": (posted + timedelta(days=MIN_AGE_DAYS)).isoformat()}
    x, y, kept = build(rows + [probe])
    if not kept or kept[-1].get("post_id") != "__new__":
        return {"status": f"account {acct!r} needs {MIN_HISTORY} posts that are {KNOWN_AFTER_DAYS}+ days old"}
    x, y, v = x[:-1], y[:-1], x[-1]
    cutoff = posted - timedelta(days=KNOWN_AFTER_DAYS)
    eligible = sum(_ts(row["posted_at"]) <= cutoff for row in kept[:-1])
    x, y = x[:eligible], y[:eligible]
    if len(y) < 20:
        return {"status": f"market has {len(y)} usable posts; need 20 to fit"}
    name, predict = fit_model(x, y)
    w, mu, sd, _ = fit(x, y)
    contrib = (v - mu) / sd * w
    order = np.argsort(contrib)
    views = [_f(r["views"]) for r in rows if r.get("account") == acct and _f(r.get("views")) > 0
             and _ts(r["posted_at"]) <= cutoff]
    return {"status": "ok", "model": name, "fitted_on": len(y),
            "expected_vs_usual": round(math.exp(float(predict(v[None, :])[0])), 2),
            "account_median_views": round(median(views)),
            "helping": [KEYS[i] for i in order[::-1][:3] if contrib[i] > 0],
            "hurting": [KEYS[i] for i in order[:3] if contrib[i] < 0]}
