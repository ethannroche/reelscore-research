"""Small groups with known growth ranks, ties, missing follow-up and one valid cutoff."""
import json
from pathlib import Path

from scripts.alternatives import compare
from scripts.momentum import same_day_candidates


def group(gains, name="group"):
    return {name: [dict(video_id=str(i), channel_id=name, day0="0", day1=str(base),
                        day2=str(base+change),
                        day19="" if gain is None else str(base+change+gain))
                   for i, (base, change, gain) in enumerate(zip([0, 80, 5], [10, 1, 9], gains))]}


def test_exactly_same_second_slot_even_when_first_is_correct():
    r = compare(group([50, 1, 1]))
    assert r["checks"] == r["first_hits"] == r["neither"] == 1
    assert r["total_hits"] == r["runner_hits"] == r["expected_random_hits"] == 0


def test_tied_leaders_and_uniform_expectation():
    r = compare(group([1, 2, 2]))
    assert r["both"] == r["expected_random_hits"] == 1
    r = compare(group([1, 2, 3]))
    assert r["runner_only"] == 1 and r["expected_random_hits"] == 0.5
    assert r["net_total_minus_runner_bounds"] == [-1, -1]


def test_missing_does_not_move_which_checks_were_planned():
    r = compare(group([None, 2, 3]))
    assert r["incomplete_checks"] == r["unresolved_distinct"] == 1
    assert r["net_total_minus_runner_bounds"] == [-1, 1]
    rows = group([None, 2, 3])
    rows["group"][2].update(day1="100", day2="109")
    assert compare(rows)["net_total_minus_runner_bounds"] == [0, 0]


def test_date_selection_does_not_use_outcomes_or_repeated_ids():
    original = group([None, 2, 3])["group"]
    later = group([7, 8, 9])["group"]
    for row in original:
        row.update(date="2024-01-01", duration="12")
    for row in later:
        row.update(date="2024-01-02", duration="12", video_id="b"+row["video_id"])
    picked = same_day_candidates(later + original)
    assert picked["group"] == original
    assert compare(picked)["incomplete_checks"] == 1
    assert same_day_candidates(original + later + [original[0]])["group"] == later


def test_archive_and_report_agree_on_every_shared_count():
    root = Path(__file__).resolve().parents[1]/"docs"
    totals = json.loads((root/"Second alternatives.json").read_text())
    saved = json.loads((root/"Momentum results.json").read_text())
    html = (root/"Second look.html").read_text()
    assert totals["source_sha256"] == saved["archive"]
    for label in ("same_day", "same_day_12_20"):
        t, s = totals[label], saved[label]
        p = s["partial_identification"]
        assert t["checks"] + t["incomplete_checks"] == p["channels"] - p["identical_picks"]
        assert t["incomplete_checks"] == p["unresolved_channels"]
        assert t["first_hits"] == s["hits"]["recent_gain"]
        assert t["total_hits"] == s["recent_minus"]["total_views"]["losses"]
        assert t["runner_hits"] == t["both"] + t["runner_only"]
        assert t["checks"] == t["total_only"] + t["runner_only"] + t["both"] + t["neither"]
        assert f'{t["expected_random_hits"]:.2f}' in html


def test_second_place_tie_sensitivity_keeps_first_pick_fixed():
    rows = group([0, 2, 9])
    rows["group"][1]["day2"] = "89"
    rows["group"][1]["day19"] = "91"
    result = compare(rows)
    assert result["tied_runner_slots"] == 1
    assert result["runner_hits"] == 0
    assert result["runner_tie_bounds"] == [0, 1]
    assert result["expected_uniform_tiebreak"] == 0.5
