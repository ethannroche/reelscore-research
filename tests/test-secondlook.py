"""Independently count the union of two picks, including ties and missing rows."""
import json
from itertools import product
from pathlib import Path

import pytest

from scripts.momentum import same_day
from scripts.secondlook import archive, from_rows, summarize


def cohort(prefix, same=False):
    counts = [(1, 2, 12), (20, 21, 22), (5, 6, 7)]
    if same:
        counts[0] = (20, 21, 31)
    return [{"video_id": prefix + name, "channel_id": prefix,
             "day0": str(a), "day1": str(b), "day2": str(c)}
            for name, (a, b, c) in zip("ABC", counts)]


def outcomes(group, gains):
    return [{"video_id": row["video_id"], "day19": str(int(row["day2"]) + gain)}
            for row, gain in zip(group, gains) if gain is not None]


def test_union_matches_all_binary_leader_patterns():
    group = cohort("x")
    for gains in product([-1, 0, 2], repeat=3):
        result = from_rows(group, outcomes(group, gains))
        observed = result["complete"]
        # Enumerate the two possible alternatives, including tied leaders.
        extra = sum(g == max(gains) and gains[0] < g for g in gains[1:]) / 2
        assert result["same_budget_random_second"]["expected_extra_hits"] == extra
        assert observed["second_checks"] == 1
        assert observed["either_hits"] == int(max(gains[:2]) == max(gains))
        assert observed["total_only"] == int(gains[1] > gains[0] and gains[1] >= gains[2])


def test_same_pick_needs_no_extra_check_even_if_outcome_unknown():
    group = cohort("x", True)
    assert from_rows(group, [])["all"] == {
        "groups": 1, "second_checks": 0, "additional_hits_bounds": [0, 0],
        "additional_per_100_checks_bounds": None}


def test_direct_and_archived_counts_reconcile():
    early, later, source = [], [], []
    for key, gains, same in [("a", [1, 3, 2], False), ("b", [5, 5, 3], False),
                             ("c", [4, 1, None], False), ("d", [0, None, 0], True),
                             ("e", [3, 4, 5], True)]:
        group = cohort(key, same)
        early.extend(group)
        later.extend(outcomes(group, gains))
        for row, gain in zip(group, gains):
            final = "" if gain is None else str(int(row["day2"]) + gain)
            source.append(dict(row, date="2024-11-05", duration=20, day19=final))
    direct = from_rows(early, later)
    assert direct.pop("excluded_sparse_videos") == 0
    assert direct.pop("same_budget_random_second")["expected_extra_hits"] == .5
    assert direct == archive(same_day(source))
    assert direct["all"]["additional_hits_bounds"] == [1, 2]
    assert direct["all"]["second_checks"] == 3


@pytest.mark.parametrize("key,counts", [("same_day", (425, 194, 48, 109)),
                                        ("same_day_12_20", (49, 24, 5, 15))])
def test_archived_results_and_rounding(key, counts):
    data = json.loads(Path("docs/Momentum results.json").read_text())[key]
    result = archive(data)
    assert (result["complete"]["either_hits"], result["complete"]["second_checks"],
            *result["all"]["additional_hits_bounds"]) == counts
    data["attrition_bounds_pp"]["total_views"][0] -= .005
    with pytest.raises(ValueError, match="attrition"):
        archive(data)


def test_reject_impossible_ledger_and_other_outcomes():
    with pytest.raises(ValueError):
        summarize(complete=2, missing=0, different=1, unknown=0, recent=1, total=1, both=0)
    with pytest.raises(ValueError, match="Unexpected"):
        from_rows(cohort("x"), outcomes(cohort("y"), [1, 2, 3]))


def test_documented_example_and_uniform_challenger():
    from reelscore.momentum import EARLY, LATER, _read

    result = from_rows(_read(Path("docs/Second early.csv"), EARLY),
                       _read(Path("docs/Second later.csv"), LATER))
    assert result["complete"]["second_checks"] == 2
    assert result["complete"]["total_only"] == 1
    assert result["same_budget_random_second"]["expected_extra_hits"] == 1
    assert result["incomplete"]["second_checks"] == 1
