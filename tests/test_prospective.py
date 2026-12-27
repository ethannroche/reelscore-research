import copy
import csv
import hashlib
import itertools
import json
from datetime import datetime, timedelta
import pytest

from reelscore.prospective import FIRST, FINAL, assess, enroll, pair_bounds
from reelscore.cli import main


def stamp(d, extra=0):
    t = datetime(2026, 1, 1, 0, 0) + timedelta(hours=6 + 24 * d, minutes=extra)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def cohort(prefix="ch", n=3):
    return [
        dict(
            video_id=prefix + str(i),
            channel_id=prefix,
            topic="finance",
            published_utc="2026-01-01T00:00:00Z",
            duration_ms="12000",
            day0="0",
            day1=str([90, 5, 1][i]),
            day2=str([100, 70, 20][i]),
            at0=stamp(0),
            at1=stamp(1),
            at2=stamp(2),
        )
        for i in range(n)
    ]


def later(prefix="ch", values=(112, 100, 25)):
    return [
        dict(video_id=prefix + str(i), day19=str(n), at19=stamp(19))
        for i, n in enumerate(values)
        if n is not None
    ]


def test_exact_identification_against_brute_force():
    possibilities = [(a, b) for a in (-1, 0, 1) for b in range(a, 2)]
    for bounds in itertools.product(possibilities, repeat=3):
        differences = []
        for x, y, z in itertools.product(*(range(lo, hi + 1) for lo, hi in bounds)):
            best = max(x, y, z)
            differences.append(int(x == best) - int(y == best))
        assert pair_bounds(dict(enumerate(bounds)), 0, 1) == (
            min(differences),
            max(differences),
        )
        assert pair_bounds(dict(enumerate(bounds)), 0, 0) == (0, 0)


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("day1", "-3"),
        ("topic", "finance "),
        ("topic", "pranks"),
        ("at0", stamp(0, 31)),
        ("at1", stamp(1, -31)),
        ("at2", stamp(2, 31)),
        ("published_utc", "2026-02-29T00:00:00Z"),
        ("duration_ms", "20001"),
        ("duration_ms", "11999"),
        ("channel_id", "@title"),
        ("video_id", "one two"),
    ],
)
def test_bad_early(key, bad):
    data = cohort()
    data[1][key] = bad
    with pytest.raises(ValueError):
        enroll(data)


def test_no_leak_and_no_patching():
    rows = cohort()
    rows[0]["day19"] = "100"
    with pytest.raises(ValueError):
        enroll(rows)
    plan = enroll(cohort())
    bad = copy.deepcopy(plan)
    bad["groups"][0]["picks"]["total_views"] = "ch1"
    with pytest.raises(ValueError):
        assess(bad, later())
    with pytest.raises(ValueError):
        assess(plan, later() + later())
    with pytest.raises(ValueError):
        assess(plan, later("other"))
    with pytest.raises(ValueError):
        assess(plan, [dict(later()[0], at19=stamp(19, 31))])


def test_calendar_and_sparse_guard():
    rows = cohort()
    row = rows[1]
    for k in ("published_utc", "at0", "at1", "at2"):
        row[k] = row[k].replace("2026-01-", "2026-02-")
    with pytest.raises(ValueError):
        enroll(rows)
    row["channel_id"] = "other"
    with pytest.raises(ValueError, match="enrollment"):
        enroll(rows + cohort("lots"))
    assert enroll(cohort() + cohort("sparse", 2))["excluded_sparse"] == 2


@pytest.mark.parametrize(
    ("values", "net"),
    [
        ((112, 100, 25), [1, 1]),
        ((113, 83, 25), [0, 0]),
        ((112, 100, None), [0, 1]),
        ((None, 100, 25), [-1, 1]),
        ((None, 100, 200), [-1, 0]),
        ((None, None, None), [-1, 1]),
    ],
)
def test_sharp_outcomes(values, net):
    result = assess(enroll(cohort()), later(values=values))
    assert result["paired_net_hits"] == net
    assert result["decision"] == "retain current ranking"
    assert not result["ranking_changed"]


def test_complete_information_and_no_automatic_change():
    names = [f"channel{i}-" for i in range(40)]
    plan = enroll([r for i in names for r in cohort(i)])
    wins = [v for i in names for v in later(i)]
    result = assess(plan, wins)
    assert result["worst_case_one_sided_95_lower_pp"] > 0
    assert result["decision"].startswith("review")
    assert not result["ranking_changed"]
    assert assess(plan, [])["worst_case_one_sided_95_lower_pp"] < 0


def test_prospective_cli(tmp_path, capsys):
    a = tmp_path / "early.csv"
    b = tmp_path / "later.csv"
    plan = tmp_path / "locked.json"
    for file, header, data in [(a, FIRST, cohort()), (b, FINAL, later())]:
        with file.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=header)
            writer.writeheader()
            writer.writerows(data)
    cmd = ["finance-trial", "enroll", str(a), "--out", str(plan)]
    assert main(cmd) == 0
    digest = json.loads(capsys.readouterr().out)["sha256"]
    assert digest == hashlib.sha256(plan.read_bytes()).hexdigest()
    assert main(cmd) == 2
    read = ["finance-trial", "assess", str(plan), str(b), "--sha256", digest]
    assert main(read) == 0
    assert json.loads(capsys.readouterr().out)["paired_bounds_pp"] == [100, 100]
    plan.write_bytes(plan.read_bytes() + b" ")
    assert main(read) == 2


def test_bad_horizon_and_ambiguous_plan():
    from reelscore.momentum import unique_fields

    data = cohort()
    for r in data:
        for key in ("published_utc", "at0", "at1", "at2"):
            r[key] = (
                r[key]
                .replace("2026-01-", "9999-12-")
                .replace("12-01T", "12-21T")
                .replace("12-02T", "12-22T")
                .replace("12-03T", "12-23T")
            )
    with pytest.raises(ValueError, match="day 19"):
        enroll(data)
    with pytest.raises(ValueError, match="duplicate JSON"):
        json.loads(
            '{"picks":{"recent_gain":"vid0","recent_gain":"vid2"}}',
            object_pairs_hook=unique_fields,
        )
