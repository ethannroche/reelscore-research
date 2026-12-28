import csv
import subprocess
from pathlib import Path

import numpy as np
import pytest

from reelscore import calibrate as cal
from reelscore.features import measure
from reelscore.score import DEFAULT_WEIGHTS, grade, total
from reelscore.text import caption_features, hook_features


def make(path, vf, af, dur=6):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", vf, "-f", "lavfi", "-i", af,
           "-t", str(dur), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(path)]
    subprocess.run(cmd, check=True)
    return str(path)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    busy = make(d / "busy.mp4", "testsrc2=s=270x480:r=30", "sine=f=440:d=6")
    frozen = make(d / "frozen.mp4", "color=c=gray:s=270x480:r=30", "anullsrc=r=16000:cl=mono")
    return busy, frozen


def test_measure_reads_the_file(clips):
    m = measure(clips[0], ocr=False)
    assert 5.5 < m["duration"] < 6.5
    assert m["aspect"] == pytest.approx(0.5625, abs=0.01)
    assert m["has_audio"] and m["first_sound_s"] is not None and m["first_sound_s"] < 0.2


def test_frozen_silent_clip_scores_below_a_moving_loud_one(clips):
    busy, frozen = (grade(measure(c, ocr=False)) for c in clips)
    assert busy["scores"]["pace"] > frozen["scores"]["pace"]
    assert busy["scores"]["audio"] > frozen["scores"]["audio"]
    assert busy["total"] > frozen["total"]
    assert any("frozen" in n.lower() or "moves" in n.lower() for n in frozen["fix_first"])


def test_hook_words():
    good = hook_features("Your model, thirty seconds before the client call.")
    bad = hook_features("Hey guys, today I want to talk about discounted cash flow models in general")
    assert good["hook_second_person"] and good["hook_stakes"] and not good["hook_setup_opener"]
    assert bad["hook_setup_opener"] and not bad["hook_second_person"]


def test_caption_asks():
    c = caption_features("Send this to the friend who says final_v27.\nComment CHECK for the drill. #finance #excel")
    assert c["caption_send_prompt"] and c["caption_comment_word"] and c["caption_hashtags"] == 2


def test_hook_line_moves_the_hook_score(clips):
    m = measure(clips[0], ocr=False)
    with_good = grade({**m, **hook_features("Your model, thirty seconds before the client call.")})
    with_bad = grade({**m, **hook_features("Hey guys, today I want to talk about discounted cash flow models in general terms for a while")})
    assert with_good["scores"]["hook"] > with_bad["scores"]["hook"]


def test_total_is_weighted_mean():
    s = {k: 50 for k in DEFAULT_WEIGHTS}
    assert total(s, DEFAULT_WEIGHTS) == 50


def _log(path: Path, n: int, seed: int = 1):
    rng = np.random.default_rng(seed)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "hook", "pace", "sound_off", "audio", "share", "reach", "sends", "saves", "comments"])
        for i in range(n):
            s = rng.uniform(20, 95, 5)
            reach = 1000
            sends = max(0, round(0.5 * s[0] + 0.1 * s[4] + rng.normal(0, 2)))  # hook drives sends
            w.writerow([f"r{i}.mp4", *[round(v) for v in s], reach, sends, 0, 0])


def test_calibrate_refuses_small_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(cal, "WEIGHTS_FILE", tmp_path / "w.json")
    log = tmp_path / "r.csv"
    _log(log, 6)
    rep = cal.fit(log)
    assert "need 14 more" in rep["status"] and not (tmp_path / "w.json").exists()


def test_calibrate_finds_the_driver(tmp_path, monkeypatch):
    monkeypatch.setattr(cal, "WEIGHTS_FILE", tmp_path / "w.json")
    log = tmp_path / "r.csv"
    _log(log, 60)
    rep = cal.fit(log)
    assert rep["rank_corr_fitted_loo"] > 0.8
    assert rep["weights"]["hook"] == max(rep["weights"].values())


def _corpus(path: Path, n: int, signal: float, seed: int = 3):
    rng = np.random.default_rng(seed)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["posted_at", "platform", "niche", "file", "hook", "pace", "sound_off", "audio", "share",
                    "reach", "sends", "saves", "comments"])
        for i in range(n):
            s = rng.uniform(20, 95, 5)
            sends = max(1, round(signal * s[0] + rng.normal(0, 8) + 10))
            w.writerow([f"2026-01-{i:03d}", "instagram", "finance", f"r{i}", *[round(v) for v in s], 1000, sends, 0, 0])


def test_backtest_marks_real_signal_proven_and_noise_unproven(tmp_path):
    from reelscore import backtest as bt
    good, noise, small = tmp_path / "g.csv", tmp_path / "n.csv", tmp_path / "s.csv"
    _corpus(good, 90, signal=0.6)
    _corpus(noise, 90, signal=0.0)
    _corpus(small, 12, signal=0.6)
    g = bt.run(good)["instagram/finance"]
    assert g["status"] == "proven" and g["rank_corr"] > 0.5 and g["top_third_vs_bottom_third"] > 1.5
    assert bt.run(noise)["instagram/finance"]["status"] == "unproven"
    assert bt.run(small)["instagram/finance"]["status"] == "unproven"


def test_compare_lines_up_the_two_tools(tmp_path):
    import json
    from reelscore import compare as cmp
    ours = tmp_path / "ours.json"
    hf = tmp_path / "hf"
    hf.mkdir()
    rows = []
    for i in range(6):
        rows.append({"file": f"v{i}.mp4", "total": 50 + i, "scores": {"hook": 40 + i}})
        (hf / f"v{i}.json").write_text(json.dumps({"duration_seconds": 8, "scores": {
            "overall_score": 30 + i, "hook_score": 60 - i, "viral_potential": 40, "brain_engagement": 35,
            "sustain": 90, "peak_second": 2}}))
    ours.write_text(json.dumps(rows))
    t = cmp.table(ours, hf)
    a = cmp.agreement(t)
    assert len(t) == 6 and a["rank_corr_total_vs_hf_overall"] == 1.0 and a["rank_corr_hook_vs_hf_hook"] == -1.0
    assert "not meaningful" in cmp.agreement(t[:3])["note"]


def test_calibration_leaves_one_out_before_scaling(tmp_path, monkeypatch):
    log = tmp_path / "results.csv"
    _log(log, 24)
    x, y = cal.read_log(log)
    sizes = []
    fit_weights = cal._weights

    def check(train_x, train_y, ridge):
        if len(train_y) < len(y):
            index = len(sizes)
            np.testing.assert_array_equal(train_x, np.delete(x, index, axis=0))
            np.testing.assert_array_equal(train_y, np.delete(y, index))
        sizes.append(len(train_y))
        return fit_weights(train_x, train_y, ridge)

    monkeypatch.setattr(cal, "_weights", check)
    monkeypatch.setattr(cal, "WEIGHTS_FILE", tmp_path / "local" / "weights.json")
    cal.fit(log)
    assert sizes == [23] * 24 + [24]


def test_compare_requires_local_inputs(tmp_path, capsys):
    from reelscore import cli

    with pytest.raises(SystemExit) as exc:
        cli.main(["compare"])
    assert exc.value.code == 2
    assert "--ours" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        cli.main(["compare", "--ours", "missing.json", "--higgsfield", str(tmp_path)])
    assert exc.value.code == 2
    assert "invalid comparison input" in capsys.readouterr().err


@pytest.mark.parametrize("zero", [0, "0"])
def test_recorded_zero_is_an_engagement_rate(zero):
    from reelscore import backtest as bt

    row = dict(reach=1000, account_median=250, sends=zero, saves=zero)
    assert bt._target(row) == 0
    assert bt._target(dict(row, saves=4)) == 0.002
    assert bt._target(dict(row, sends="", saves="")) == 4


@pytest.mark.parametrize("change", [
    {"saves": ""}, {"reach": 0}, {"sends": -1}, {"saves": "nan"}, {"reach": "inf"},
])
def test_bad_observation_never_falls_back_to_reach(change):
    from reelscore import backtest as bt

    row = dict(reach=1000, account_median=250, sends=0, saves=0)
    with pytest.raises(ValueError):
        bt._target({**row, **change})


def test_graded_backtest_does_not_mix_outcome_units():
    from reelscore import backtest as bt

    row = dict.fromkeys(bt.KEYS, 50) | dict(reach=1000, account_median=250)
    with pytest.raises(ValueError, match="mix"):
        bt.walk_forward([row, dict(row, sends=0, saves=0)])


def test_all_zero_outcomes_have_no_lift_and_valid_json():
    import json
    from reelscore import backtest as bt

    row = dict.fromkeys(bt.KEYS, 50) | dict(reach=1000, sends=0, saves=0)
    result = bt.walk_forward([row] * 50)
    assert result["top_third_vs_bottom_third"] is None
    assert result["status"] == "unproven"
    json.dumps(result, allow_nan=False)


def test_metadata_owner_label_requires_both_observations():
    from reelscore import backtest as bt

    assert bt._send_save_rate(dict(reach=1000)) is None
    assert bt._send_save_rate(dict(reach=1000, shares=0, saves="")) is None
    assert bt._send_save_rate(dict(reach=1000, shares=0, saves=0)) == 0


def test_graded_cli_reports_target_and_rejects_mixed_csv(tmp_path, capsys):
    import json
    from reelscore import cli

    path, report = tmp_path / "graded.csv", tmp_path / "report.md"
    header = "posted_at,platform,niche,hook,pace,sound_off,audio,share,reach,account_median,sends,saves\n"
    row = "2026-01-01,local,finance,1,2,3,4,5,100,20,,\n"
    path.write_text(header + row)
    assert cli.main(["backtest", "--corpus", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["local/finance"]["target"] == "reach_over_median"
    assert cli.main(["report", "--corpus", str(path), "--out", str(report)]) == 0
    assert "reach_over_median" in report.read_text()
    existing = report.read_bytes()
    path.write_text(header + row + "2026-01-02,local,finance,1,2,3,4,5,100,20,0,0\n")
    for command in [["backtest"], ["report", "--out", str(report)]]:
        assert cli.main(command + ["--corpus", str(path)]) == 2
        assert "cannot mix" in capsys.readouterr().err
    assert report.read_bytes() == existing


@pytest.mark.parametrize("field,bad", [("hook", "nan"), ("pace", "inf"), ("audio", "-inf")])
def test_nonfinite_grades_cannot_create_false_signal(field, bad):
    from reelscore import backtest as bt

    base = dict.fromkeys(bt.KEYS, 50) | dict(reach=1000, saves=0)
    rows = [dict(base, sends=1 if i < 40 else 100) for i in range(50)]
    assert bt.walk_forward(rows)["rank_corr"] == 0
    rows[40][field] = bad
    with pytest.raises(ValueError, match="finite"):
        bt.walk_forward(rows)


def test_nonfinite_derived_target_and_prediction_are_rejected(monkeypatch):
    from reelscore import backtest as bt

    base = dict.fromkeys(bt.KEYS, 50) | dict(reach=1000, sends=1, saves=0)
    with pytest.raises(ValueError, match="finite"):
        bt.walk_forward([dict(base, reach=1e-200, sends=1e200)])
    monkeypatch.setattr(bt, "_fit", lambda x, y: (np.full(5, np.nan), np.zeros(5), np.ones(5)))
    with pytest.raises(ValueError, match="finite"):
        bt.walk_forward([base] * 50)


def test_blank_hook_never_switches_a_graded_market_to_metadata(tmp_path):
    from reelscore import backtest as bt

    path = tmp_path / "mixed.csv"
    path.write_text(
        "posted_at,platform,niche,hook,pace,sound_off,audio,share,reach,sends,saves\n"
        "2026-01-01,local,finance,1,2,3,4,5,100,0,0\n"
        "2026-01-02,local,finance,,2,3,4,5,100,0,0\n"
    )
    with pytest.raises(ValueError, match="incomplete"):
        bt.run(path)
