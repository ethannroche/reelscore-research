"""Opening comparisons must preserve exposure, missingness and the planned pairs."""
from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys

import pytest

from reelscore import hooks
from reelscore.hookreport import render

DOCS = Path(__file__).resolve().parents[1]/"docs"
STARTS = DOCS/"Hook starts.csv"
ENDS = DOCS/"Hook outcomes.csv"
SPLIT = "2025-02-01T00:00:00Z"


def inputs():
    return hooks._read(STARTS, hooks.FIRST), hooks._read(ENDS, hooks.LAST)


def match(rows):
    return hooks.freeze(rows, SPLIT, test="question", control="statement")


def test_early_hold_does_not_imply_late_growth():
    early, later = inputs()
    p = match(early)
    d = hooks.assess(p, later)
    assert len(p["pairs"]) == 24
    assert p["excluded"] == {"mixed": 1, "unknown": 1, "paid": 1, "unmatched": 0}
    assert d["matched_traffic168"] == {"organic": 46, "missing": 1, "mixed": 1}
    window = d["windows"]["later"]
    assert window["net_win_bounds"] == [-8, -4]
    assert window["metrics"]["held3_pp"]["typical_gap"] == pytest.approx(8.011)
    assert window["metrics"]["added_views"]["typical_gap"] == -300
    assert window["metrics"]["shares_per_1000"]["typical_gap"] == -5
    assert window["metrics"]["nonfollower_pp"]["typical_gap"] == 4
    assert "payoff" in d["next_test"]


def test_pair_order_does_not_depend_on_metrics_or_input_order():
    rows, later = inputs()
    before = match(rows)
    after = deepcopy(rows)
    after[0]["views24"] = "1234567890"
    after[1]["shares"] = "1234567890"
    assert before["pairs"] == match(after[::-1])["pairs"]
    assert hooks.assess(before, later) == hooks.assess(before, later[::-1])


def test_contrast_features_have_clear_denominators():
    rows, later = inputs()
    assert hooks.freeze(rows, SPLIT, "question")["pairs"] == match(rows)["pairs"]
    rows[1]["opening"] = ""
    assert hooks.freeze(rows, SPLIT, "question")["excluded"]["unlabeled_or_other"] == 1
    rows[1]["shares"] = ""
    rows[1]["saves"] = "0"
    rows[0].update(starts="80", held3="70", completed="50")
    m = hooks.assess(match(rows), later)["windows"]["early"]["metrics"]
    assert m["shares_per_1000"]["pairs"] == 11 and m["saves_per_1000"]["pairs"] == 12
    assert m["held3_pp"]["pairs"] == 11
    assert m["added_views"]["pairs"] == 12


@pytest.mark.parametrize("field,bad", [
    ("traffic24","probably"), ("platform","other"), ("shares","-3"), ("at24","2025-01-03T14:30:01Z"),
    ("held3","99999"), ("completed","800"), ("nonfollowers","900"), ("seconds","2"),
    ("video_id","fiction-0-00-1"), ("account",""), ("views24","1e9"),
])
def test_reject_invalid_posts(field, bad):
    rows, _ = inputs()
    rows[0][field] = bad
    with pytest.raises(ValueError):
        match(rows)


def test_matching_enforces_duration_topic_format_creator_and_dates():
    rows, _ = inputs()
    for change in [dict(seconds="20"), dict(topic="other"), dict(account="new"),
                   dict(format="duet"), dict(posted="2025-01-12T14:00:00Z", at24="2025-01-13T14:00:00Z")]:
        assert not match([rows[0], dict(rows[1], **change)])["pairs"]
    assert len(match([rows[0], dict(rows[1], seconds="18")])["pairs"]) == 1
    assert match(rows[:2]+[dict(rows[1],video_id="extra")])["excluded"]["unmatched"] == 1
    assert match([dict(rows[0],traffic24=""),rows[1]])["excluded"]["unknown"] == 1


def test_boundary_coverage_and_outcome_failures():
    rows, late = inputs()
    rows[0].update(posted="2025-01-25T00:00:00Z", at24="2025-01-26T00:00:00Z")
    p = match(rows)
    assert p["excluded"]["boundary"] == 1
    for patch in [dict(video_id="abc"), dict(at168="2024-01-02T00:00:00Z"), dict(views168="-1")]:
        with pytest.raises(ValueError):
            hooks.assess(p, [dict(late[0], **patch)])
    with pytest.raises(ValueError):
        hooks.assess(p, [late[1], late[1]])


def test_complete_followup_and_independent_account_floor():
    rows, late = inputs()
    none = hooks.assess(match(rows), [])
    assert none["windows"]["later"]["net_win_bounds"] == [-12, 12]
    assert none["windows"]["later"]["status"] == "insufficient support"
    tiny = hooks.assess(match(rows[:2]), late[:2])
    assert tiny["windows"]["early"]["status"] == "insufficient support"
    assert not hooks.describe([("one", 1)]*100)["supported"]
    repeated = hooks.describe([("one", 100)]*50 + [("two", -1), ("three", -2)])
    assert repeated["typical_gap"] == -1


def test_html_avoids_post_ids_and_escapes_style_names():
    rows, late = inputs()
    r = hooks.assess(match(rows),late)
    r["control"] = "<img src=x>"
    s = render(r)
    assert "<img" not in s and "&lt;img" in s
    assert "fiction-0-" not in s and rows[0]["opening"] not in s


def test_cli_digest_and_exclusive_outputs(tmp_path):
    proof, html = tmp_path/"plan.json", tmp_path/"hook.html"
    cmd = [sys.executable, "-m", "reelscore", "hooks"]
    lock = cmd+["freeze",str(STARTS),"--split",SPLIT,"--test","question","--control","statement","--out",str(proof)]
    receipt = json.loads(subprocess.check_output(lock))
    assert subprocess.run(lock, capture_output=True).returncode == 2
    score = cmd+["score",str(proof),str(ENDS),"--sha256",receipt["sha256"]]
    assert json.loads(subprocess.check_output(score+["--html",str(html)]))["demo"]
    assert html.read_bytes() == (DOCS/"Hook review.html").read_bytes()
    assert subprocess.run(score+["--html",str(html)],capture_output=True).returncode == 2
    proof.write_bytes(proof.read_bytes()+b" ")
    assert subprocess.run(score,capture_output=True).returncode == 2


def trap():
    source = inputs()[0][0]
    return [dict(source, style=style,video_id=str(d),seconds="20",
                 posted=f"2025-01-{d:02}T12:00:00Z",at24=f"2025-01-{d+1:02}T12:00:00Z")
            for style,days in [("question",[2,9]),("statement",[8,15])] for d in days]


def test_recover_second_pair_without_touching_frozen_choice():
    rows = trap()
    old = hooks.freeze(rows,SPLIT,test="question",control="statement",version=1)
    assert old["pairs"]==[dict(period="early",test="9",control="8")]
    plan = match(rows)
    assert plan["version"]==2
    assert {(p["test"],p["control"]) for p in plan["pairs"]}=={("2","8"),("9","15")}
    assert plan==match(rows[::-1])
    assert match([dict(r, views24="999999") for r in rows])["pairs"]==plan["pairs"]


def test_all_three_by_three_eligibility_graphs():
    from itertools import combinations
    for mask in range(512):
        edges=[(k,0,k//3,k%3+3) for k in range(9) if mask>>k&1]
        found=hooks.choose_pairs(edges,2)
        possible=max(n for n in range(4) if any(
            len({e[2] for e in c})==len({e[3] for e in c})==n for c in combinations(edges,n)))
        assert len(found)==len(set(i for i,j in found))==len(set(j for i,j in found))==possible
        assert set(found)<={(i,j) for _,_,i,j in edges}


def test_original_and_unknown_receipts(tmp_path):
    import hashlib
    from types import SimpleNamespace
    plan=hooks.freeze(trap(),SPLIT,test="question",control="statement",version=1)
    args=SimpleNamespace(action="score",plan=tmp_path/"Receipt.json",later=tmp_path/"Later.csv",html=None)
    args.later.write_text(",".join(hooks.LAST)+"\n")
    def score(version):
        raw=json.dumps(dict(plan,version=version)).encode()
        args.plan.write_bytes(raw)
        args.sha256=hashlib.sha256(raw).hexdigest()
        return hooks.command(args)
    assert score(1)["windows"]["early"]["matched"]==1
    with pytest.raises(ValueError,match="pairings"):
        score(2)
    with pytest.raises(ValueError,match="version"):
        score(3)
