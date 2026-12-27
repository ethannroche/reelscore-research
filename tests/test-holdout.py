import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from reelscore import cli, corpus_model as cm
from reelscore.collect import merge
from reelscore.holdout import evaluate, paired_errors

START = datetime(2025, 1, 1, tzinfo=timezone.utc)


def corpus():
    return [
        dict(platform="shorts", niche="test", account=account, post_id=f"{account}-{i}",
             posted_at=(START + timedelta(days=i)).isoformat(), collected_at="2026-01-01T00:00:00Z",
             views=str(100 + i), followers="5000", caption=f"Weekly update {i}")
        for i in range(60) for account in ("one", "two")
    ]


def test_embargo_and_test_outcomes_never_inform_features_or_training(monkeypatch):
    seen = []

    def spy(x, y):
        def predict(batch):
            seen.append((x, y, batch))
            return np.zeros(len(batch))
        return "spy", predict

    monkeypatch.setattr(cm, "fit_model", spy)
    rows = corpus()
    before = evaluate(rows)
    assert before["test_from"] == (START + timedelta(days=45)).isoformat()
    # Days 0..38 are available, 39..44 fall in the gap, 45..59 are held out.
    assert before["embargoed"] == 12 and before["predictions"] == 30
    assert before["training_rows"] == 2 * (39 - 11)
    altered = [dict(row, followers="999", collected_at="2026-03-01T00:00:00Z") for row in rows]
    for row in altered[2 * 39:]:
        row["views"] = "999999"
    after = evaluate(altered)
    assert after["model_mean_channel_log_mae"] > before["model_mean_channel_log_mae"]
    assert seen[0][0].shape[1] == len(cm.KEYS) - 2
    for a, b in zip(*seen):
        np.testing.assert_allclose(a, b)
    # The all-history median is 119, the last-five median is 136.
    for label, median in [("channel_median", 119), ("last_five_median", 136)]:
        truth = np.mean(np.log(np.arange(145, 160) / median))
        assert before["baselines"][label]["mean_channel_log_mae"] == pytest.approx(truth, abs=0.00005)


def test_channel_pairs_get_equal_weight_and_one_channel_has_no_interval():
    args = (["a", "a", "a", "b"], np.array([1., 1., 1., 2.]), np.ones(4), np.zeros(4))
    result = paired_errors(*args)
    assert result == paired_errors(*args)
    assert result["model_mean_channel_log_mae"] == 0.5
    assert result["baselines"]["channel_median"]["mean_channel_log_mae"] == 1.5
    assert result["baselines"]["channel_median"]["paired_channel_95ci"] == [-1.0, -1.0]
    one = paired_errors(["a"] * 4, *args[1:])
    assert one["baselines"]["channel_median"]["paired_channel_95ci"] is None


def test_holdout_replay_and_missing_history(tmp_path, capsys):
    path = tmp_path / "corpus.csv"
    rows = corpus()
    for row in rows[-10:]:
        row["account"] = "new"
    merge(path, rows)
    assert cli.main(["holdout", "--corpus", str(path)]) == 0
    report = json.loads(capsys.readouterr().out)["shorts/test"]
    assert report["predictions"] == 20 and report["test_without_history"] == 10
    assert evaluate(rows[:5])["status"] != "ok"
    assert evaluate([dict(rows[0], collected_at="")])["eligible"] == 0
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(rows + [rows[0]])
