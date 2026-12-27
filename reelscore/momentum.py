"""Freeze a within-account follow-up list and later compare three rules."""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean

EARLY = ("video_id", "channel_id", "day0", "day1", "day2")
LATER = ("video_id", "day19")
RULES = ("recent_gain", "total_views", "two_day_gain")
MIN_POSTS = 3


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key}")
        result[key] = value
    return result


def _read(path: Path, schema: tuple[str, ...]) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != schema:
            raise ValueError("expected only columns " + ",".join(schema))
        return list(reader)


def _validate(rows, schema):
    seen = set()
    for row in rows:
        if set(row) != set(schema):
            raise ValueError("unexpected columns")
        for key in schema:
            value = row[key]
            if not isinstance(value, str) or not value or value.strip() != value:
                raise ValueError(f"missing or untrimmed {key}")
            if key.startswith("day") and not re.fullmatch(r"[0-9]{1,19}", value):
                raise ValueError(f"invalid count at {key}")
        if row["video_id"] in seen:
            raise ValueError("duplicate video_id")
        seen.add(row["video_id"])


def freeze(rows: list[dict]) -> dict:
    """Only accept the early schema. Exclude sparse groups before joining outcomes."""
    _validate(rows, EARLY)
    groups = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["video_id"]):
        groups[row["channel_id"]].append(row)
    decisions = []
    for channel, videos in sorted(groups.items()):
        if len(videos) < MIN_POSTS:
            continue
        # max keeps the first candidate on ties. The rows are ordered by ID.
        picks = {}
        for rule, prior in zip(RULES, ("day1", None, "day0")):

            def score(row, prior=prior):
                return int(row["day2"]) - (int(row[prior]) if prior else 0)

            picks[rule] = max(videos, key=score)["video_id"]
        decisions.append({"channel": channel, "candidates": videos, "picks": picks})
    if not decisions:
        raise ValueError("need at least three videos from one account")
    return {
        "version": 1,
        "day": 2,
        "horizon": 19,
        "inputs": len(rows),
        "excluded_sparse": len(rows) - sum(len(g["candidates"]) for g in decisions),
        "groups": decisions,
    }


def _contrast(deltas):
    # Sample entire channel groups in pairs. Zero means both hit or both miss.
    rng = random.Random(0)
    n = len(deltas)
    draws = sorted(sum(rng.choices(deltas, k=n)) / n for _ in range(3000))
    return {
        "wins": deltas.count(1),
        "losses": deltas.count(-1),
        "same_result": deltas.count(0),
        "difference_pp": round(mean(deltas) * 100, 3),
        "paired_95pct_pp": [round(draws[j] * 100, 3) for j in (74, 2924)]
        if n >= 20
        else None,
    }


def evaluate(plan: dict, outcomes: list[dict]) -> dict:
    """Never drop a missing outcome, even if it was not a pick."""
    _validate(outcomes, LATER)
    later = {r["video_id"]: int(r["day19"]) for r in outcomes}
    if not isinstance(plan, dict) or not isinstance(plan.get("groups"), list):
        raise TypeError("expected a momentum plan")
    groups = plan["groups"]
    early = [r for g in groups for r in g["candidates"]]
    rebuilt = freeze(early)
    if (
        plan.get("version") != 1
        or plan.get("day") != 2
        or plan.get("horizon") != 19
        or rebuilt["groups"] != groups
        or plan["inputs"] != len(early) + plan["excluded_sparse"]
    ):
        raise ValueError("invalid frozen decisions")
    expected = {r["video_id"] for r in early}
    missing = expected - later.keys()
    if missing:
        raise ValueError(f"missing day19 for {len(missing)} eligible videos")
    hits = {rule: [] for rule in RULES}
    chance = []
    for group in groups:
        gains = {
            r["video_id"]: later[r["video_id"]] - int(r["day2"])
            for r in group["candidates"]
        }
        highest = max(gains.values())
        winners = {v for v in gains if gains[v] == highest}
        chance.append(len(winners) / len(gains))
        for rule, pick in group["picks"].items():
            hits[rule].append(int(pick in winners))
    return {
        "channels": len(groups),
        "eligible": len(early),
        "excluded_sparse": plan["excluded_sparse"],
        "ignored_extra_outcomes": len(later.keys() - expected),
        "count_declines_after_day2": sum(
            later[r["video_id"]] < int(r["day2"]) for r in early
        ),
        "hits": {k: sum(v) for k, v in hits.items()},
        "accuracy_pct": {k: round(mean(v) * 100, 3) for k, v in hits.items()},
        "random_expected_pct": round(mean(chance) * 100, 3),
        "recent_minus": {
            k: _contrast([a - b for a, b in zip(hits["recent_gain"], hits[k])])
            for k in RULES[1:]
        },
    }


def run(args) -> dict:
    if args.action == "freeze":
        plan = freeze(_read(args.early, EARLY))
        payload = (json.dumps(plan, sort_keys=True, indent=2) + "\n").encode()
        with args.out.open("xb") as f:
            f.write(payload)
        return {
            "groups": len(plan["groups"]),
            "excluded_sparse": plan["excluded_sparse"],
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    payload = args.plan.read_bytes()
    if hashlib.sha256(payload).hexdigest() != args.sha256:
        raise ValueError("plan differs from the recorded digest")
    return evaluate(json.loads(payload,object_pairs_hook=unique_fields), _read(args.later, LATER))
