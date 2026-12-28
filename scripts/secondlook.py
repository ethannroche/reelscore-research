"""How many extra later leaders are covered by inspecting a second, distinct pick?"""
from __future__ import annotations

import argparse
import csv
import json
from fractions import Fraction
from pathlib import Path

from reelscore.momentum import EARLY, LATER, _read, _validate, evaluate, freeze, unique_fields


def summarize(*, complete, missing, different, unknown, recent, total, both):
    """One group, one possible recovery. Different picks can tie on the later outcome."""
    numbers = (complete, missing, different, unknown, recent, total, both)
    if not all(type(n) is int and n >= 0 for n in numbers):
        raise ValueError("Expected nonnegative group counts")
    additional = total - both
    either = recent + additional
    if not (both <= min(recent, total) and either <= complete and unknown <= missing
            and recent + total - 2 * both <= different <= complete and complete + missing):
        raise ValueError("Inconsistent paired counts")
    checks = different + unknown
    bounds = [additional, additional + unknown]

    def pct(n, d):
        return round(100 * n / d, 3) if d else None

    return {
        "complete": {"groups": complete, "recent_only": recent - both, "total_only": additional,
                     "both": both, "neither": complete - either, "recent_hits": recent,
                     "either_hits": either, "second_checks": different,
                     "additional_per_100_checks": pct(additional, different)},
        "incomplete": {"groups": missing, "second_checks": unknown},
        "all": {"groups": complete + missing, "second_checks": checks,
                "additional_hits_bounds": bounds,
                "additional_per_100_checks_bounds": [pct(n, checks) for n in bounds] if checks else None},
    }


def archive(sample):
    """Reconcile integer counts with the older archive's rounded attrition bounds."""
    complete = sample["channels"]
    n = sample["planned_groups"]
    missing = sample["missing_groups"]
    p = sample["partial_identification"]
    paired = sample["recent_minus"]["total_views"]
    wins, losses = paired["wins"], paired["losses"]
    recent, total = sample["hits"]["recent_gain"], sample["hits"]["total_views"]
    for value in (complete, n, missing, wins, losses, recent, total, p["identical_picks"], paired["same_result"]):
        if type(value) is not int or value < 0:
            raise ValueError("Invalid source count")
    if not (0 < n < 100000 and n == p["channels"] == complete + missing
            and complete == p["complete_channels"] == wins + losses + paired["same_result"]
            and recent - total == wins - losses):
        raise ValueError("Inconsistent source totals or ambiguous rounding")
    # The historical script rounded 100*(wins-losses ± unknown)/n to .001 pp.
    # With n < 100000 one additional group changes the endpoint by > .001 pp.
    lo, hi = sample["attrition_bounds_pp"]["total_views"]
    unknown = round((hi - lo) * n / 200)
    if [lo, hi] != [round(100 * (wins - losses + x) / n, 3) for x in (-unknown, unknown)]:
        raise ValueError("Unreconciled attrition bounds")
    different = n - p["identical_picks"] - unknown
    return summarize(complete=complete, missing=missing, different=different, unknown=unknown,
                     recent=recent, total=total, both=recent - wins)


def from_rows(early, later):
    """Select from early rows before dropping any group for missing outcomes."""
    plan = freeze(early)
    _validate(later, LATER)
    known = {r["video_id"]: int(r["day19"]) for r in later}
    if not known.keys() <= {r["video_id"] for r in early}:
        raise ValueError("Unexpected video in day 19 outcomes")
    observed = []
    random_extra = Fraction()
    different = unknown = 0
    for group in plan["groups"]:
        pick = group["picks"]
        extra = pick["recent_gain"] != pick["total_views"]
        if all(r["video_id"] in known for r in group["candidates"]):
            observed.append(group)
            different += extra
            if extra:
                # Keep the same first pick and spend the same second slot.
                # A new recovery is possible only if the first pick missed.
                gains = {r["video_id"]: known[r["video_id"]] - int(r["day2"])
                         for r in group["candidates"]}
                high = max(gains.values())
                if gains[pick["recent_gain"]] < high:
                    winners = sum(gain == high for gain in gains.values())
                    random_extra += Fraction(winners, len(gains) - 1)
        else:
            unknown += extra
    recent = total = both = 0
    if observed:
        candidates = [r for g in observed for r in g["candidates"]]
        scored = evaluate(freeze(candidates), later)
        recent = scored["hits"]["recent_gain"]
        total = scored["hits"]["total_views"]
        both = recent - scored["recent_minus"]["total_views"]["wins"]
    result = summarize(complete=len(observed), missing=len(plan["groups"]) - len(observed),
                       different=different, unknown=unknown, recent=recent, total=total, both=both)
    result["same_budget_random_second"] = {
        "complete_second_checks": different,
        "expected_extra_hits": round(float(random_extra), 6),
        "total_pick_minus_random_extra_hits": round(float(total - both - random_extra), 6),
    }
    result["excluded_sparse_videos"] = plan["excluded_sparse"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aggregate", type=Path, help="JSON from scripts.momentum")
    parser.add_argument("--early", type=Path, help="momentum day 0 to 2 CSV")
    parser.add_argument("--later", type=Path, help="day 19 CSV with unavailable videos omitted")
    args = parser.parse_args()
    if bool(args.early) != bool(args.later) or (args.early and args.aggregate):
        parser.error("Provide --early and --later together or supply --aggregate")
    try:
        if args.early:
            result = from_rows(_read(args.early, EARLY), _read(args.later, LATER))
        else:
            path = args.aggregate or Path(__file__).resolve().parents[1] / "docs" / "Momentum results.json"
            data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
            result = {key: archive(data[key]) for key in ("same_day", "same_day_12_20")}
        print(json.dumps(result, indent=2, allow_nan=False))
    except (csv.Error, ValueError, OSError, KeyError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
