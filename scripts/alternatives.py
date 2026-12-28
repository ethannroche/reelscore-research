"""Compare three second picks in exactly the same groups. No media or object loading."""
from __future__ import annotations

from fractions import Fraction
import argparse
import json
from pathlib import Path

from .momentum import RAW, read_rows, same_day_candidates
from reelscore.momentum import EARLY, freeze


def compare(cohorts):
    early = [{k: v[k] for k in EARLY} for videos in cohorts.values() for v in videos]
    plan = freeze(early)
    checks = completed = initial_hits = unknown = unresolved_pair = 0
    total_only = runner_only = both = neither = same = 0
    random = Fraction()
    tie_groups = tie_min = tie_max = 0
    tie_average = Fraction()
    for group in plan["groups"]:
        rows = group["candidates"]
        first = group["picks"]["recent_gain"]
        total = group["picks"]["total_views"]
        # Ascending ID breaks every tie. Only day 0–2 information determines slots and picks.
        rest = [r for r in rows if r["video_id"] != first]
        deltas = {r["video_id"]: int(r["day2"])-int(r["day1"]) for r in rest}
        second_gain = max(deltas.values())
        alternatives = [v for v in deltas if deltas[v] == second_gain]
        runner = min(alternatives)
        extra = first != total
        members = cohorts[group["channel"]]
        if any(r["day19"] == "" for r in members):
            unknown += int(extra)
            unresolved_pair += int(extra and total != runner)
            continue
        completed += 1
        gains = {r["video_id"]: int(r["day19"])-int(r["day2"]) for r in members}
        best = max(gains.values())
        hit = gains[first] == best
        initial_hits += int(hit)
        if not extra:
            continue
        checks += 1
        same += int(runner == total)
        if not hit:
            random += Fraction(sum(x == best for x in gains.values()), len(rest))
        # Let only second-place ties vary, with the original first pick and slots fixed.
        tie_groups += int(len(alternatives) > 1)
        options = [int(not hit and gains[v] == best) for v in alternatives]
        tie_min += min(options)
        tie_max += max(options)
        tie_average += Fraction(sum(options), len(options))
        a = not hit and gains[total] == best
        b = not hit and gains[runner] == best
        total_only += int(a and not b)
        runner_only += int(b and not a)
        both += int(a and b)
        neither += int(not a and not b)
    net = total_only - runner_only
    return dict(planned=len(plan["groups"]), complete=completed, first_hits=initial_hits,
                checks=checks, incomplete_checks=unknown, identical_second_picks=same,
                total_hits=total_only+both, runner_hits=runner_only+both,
                expected_random_hits=round(float(random), 6),
                total_only=total_only, runner_only=runner_only, both=both, neither=neither,
                tied_runner_slots=tie_groups, runner_tie_bounds=[tie_min, tie_max],
                expected_uniform_tiebreak=round(float(tie_average), 6),
                unresolved_distinct=unresolved_pair,
                net_total_minus_runner_bounds=[net-unresolved_pair, net+unresolved_pair])


def study(raw_path: Path) -> dict:
    rows = read_rows(raw_path)
    return dict(source_sha256=RAW, source_rows=len(rows),
                same_day=compare(same_day_candidates(rows)),
                same_day_12_20=compare(same_day_candidates(rows, 12, 20)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    print(json.dumps(study(cli.parse_args().archive), indent=2, allow_nan=False))
