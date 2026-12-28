"""Collectors (on synthetic API shapes, no network), corpus features, and the walk-forward gate."""
import csv
import math
import random
from datetime import datetime, timedelta, timezone

import numpy as np

from reelscore import backtest as bt
from reelscore import corpus_model as cm
from reelscore.collect import FIELDS, instagram, merge, tiktok, youtube

T0 = datetime(2026, 6, 1, tzinfo=timezone.utc)
SEEN = (T0 + timedelta(days=200)).isoformat()


def fake_get(routes):
    calls = []

    def get(url, params):
        calls.append((url, params))
        for key, resp in routes:
            if key(url, params):
                return resp(params) if callable(resp) else resp
        raise AssertionError(f"unexpected call {url} {params}")
    get.calls = calls
    return get


def test_iso_duration():
    assert youtube.iso_duration("PT45S") == 45
    assert youtube.iso_duration("PT1M5S") == 65
    assert youtube.iso_duration("PT1H") == 3600
    assert youtube.iso_duration("bad") == 0


def test_youtube_keeps_shorts_and_pages():
    pages = {None: {"items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}],
                    "nextPageToken": "p2"},
             "p2": {"items": [{"contentDetails": {"videoId": "c"}}]}}
    vids = {"items": [
        {"id": "a", "contentDetails": {"duration": "PT30S"}, "snippet": {"title": "You need this", "publishedAt": "2026-06-01T10:00:00Z"},
         "statistics": {"viewCount": "1200", "likeCount": "40", "commentCount": "3"}},
        {"id": "b", "contentDetails": {"duration": "PT12M"}, "snippet": {"title": "long", "publishedAt": "2026-06-02T10:00:00Z"},
         "statistics": {"viewCount": "9"}},
        {"id": "c", "contentDetails": {"duration": "PT2M"}, "snippet": {"title": "two min", "publishedAt": "2026-06-03T10:00:00Z"},
         "statistics": {"viewCount": "50"}},
    ]}
    get = fake_get([
        (lambda u, p: u.endswith("/channels"), {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
                                                          "statistics": {"subscriberCount": "5000"},
                                                          "snippet": {"customUrl": "@fin"}}]}),
        (lambda u, p: u.endswith("/playlistItems"), lambda p: pages[p.get("pageToken")]),
        (lambda u, p: u.endswith("/videos"), vids),
    ])
    rows = youtube.collect("fin", "finance", "KEY", get=get)
    assert [r["post_id"] for r in rows] == ["a", "c"]          # 12-minute video dropped
    assert rows[0]["views"] == "1200" and rows[0]["followers"] == "5000"
    assert get.calls[0][1]["forHandle"] == "@fin"


def test_instagram_public_reads_reels_only_and_follows_cursor():
    page1 = {"business_discovery": {"followers_count": 900, "media": {
        "data": [{"id": "1", "media_product_type": "REELS", "timestamp": "2026-06-01T10:00:00+0000",
                  "caption": "your boss", "like_count": 5, "comments_count": 1, "view_count": 800},
                 {"id": "2", "media_product_type": "FEED", "timestamp": "2026-06-02T10:00:00+0000"}],
        "paging": {"cursors": {"after": "C1"}}}}}
    page2 = {"business_discovery": {"followers_count": 900, "media": {
        "data": [{"id": "3", "media_product_type": "REELS", "timestamp": "2026-06-03T10:00:00+0000", "view_count": 50}],
        "paging": {"cursors": {}}}}}
    get = fake_get([(lambda u, p: ".after(C1)" in p["fields"], page2), (lambda u, p: True, page1)])
    rows = instagram.public("somecreator", "finance", "IGID", "TOKEN", get=get)
    assert [r["post_id"] for r in rows] == ["1", "3"]
    assert rows[0]["views"] == 800 and rows[0]["followers"] == 900


def test_instagram_owner_reads_insights_both_shapes():
    media = {"data": [{"id": "9", "media_product_type": "REELS", "timestamp": "2026-06-01T10:00:00+0000",
                       "caption": "x"}], "paging": {}}
    ins = {"data": [{"name": "reach", "values": [{"value": 1000}]},
                    {"name": "saved", "total_value": {"value": 12}},
                    {"name": "shares", "values": [{"value": 7}]},
                    {"name": "views", "values": [{"value": 1500}]},
                    {"name": "ig_reels_avg_watch_time", "values": [{"value": 4200}]},
                    {"name": "reels_skip_rate", "values": [{"value": 0.41}]}]}
    get = fake_get([(lambda u, p: u.endswith("/insights"), ins),
                    (lambda u, p: u.endswith("/media"), media),
                    (lambda u, p: True, {"followers_count": 300})])
    r = instagram.owner("IGID", "finance", "TOKEN", "test-studio", get=get)[0]
    assert (r["reach"], r["saves"], r["shares"], r["views"], r["avg_watch_s"], r["skip_rate"]) == (1000, 12, 7, 1500, 4.2, 0.41)


def test_tiktok_display_pages_by_cursor():
    pages = [{"data": {"videos": [{"id": "1", "create_time": 1780000000, "title": "your boss", "view_count": 900,
                                   "duration": 22, "share_count": 4}], "cursor": 5, "has_more": True}},
             {"data": {"videos": [{"id": "2", "create_time": 1780090000, "view_count": 10}], "has_more": False}}]
    seen = []

    def post(url, params, body, token):
        seen.append(body)
        return pages[len(seen) - 1]
    rows = tiktok.collect("TOK", "finance", "@me", post=post)
    assert [r["post_id"] for r in rows] == ["1", "2"] and seen[1]["cursor"] == 5
    assert rows[0]["shares"] == 4 and rows[0]["posted_at"].startswith("2026-")


def test_merge_upserts_newest(tmp_path):
    out = tmp_path / "c.csv"
    merge(out, [{"platform": "p", "post_id": "1", "views": "10", "collected_at": "2026-01-01"}])
    merge(out, [{"platform": "p", "post_id": "1", "views": "99", "collected_at": "2026-02-01"}])
    rows = list(csv.DictReader(out.open()))
    assert len(rows) == 1 and rows[0]["views"] == "99" and list(rows[0]) == FIELDS


def test_merge_keeps_a_post_in_every_niche_it_was_found_in(tmp_path):
    # a channel found under two niches used to have its posts moved to the newer niche
    out = tmp_path / "c.csv"
    merge(out, [{"platform": "p", "niche": "finance", "post_id": "1", "views": "10", "collected_at": "2026-01-01"}])
    merge(out, [{"platform": "p", "niche": "office-humour", "post_id": "1", "views": "12", "collected_at": "2026-02-01"}])
    rows = list(csv.DictReader(out.open()))
    assert sorted(r["niche"] for r in rows) == ["finance", "office-humour"]
    merge(out, [{"platform": "p", "niche": "finance", "post_id": "1", "views": "99", "collected_at": "2026-03-01"}])
    rows = {r["niche"]: r for r in csv.DictReader(out.open())}
    assert rows["finance"]["views"] == "99" and rows["office-humour"]["views"] == "12"

def synth(n_accounts=8, posts=20, signal=True, seed=1):
    rng = random.Random(seed)
    rows = []
    for a in range(n_accounts):
        size = 10 ** rng.uniform(3, 5)
        for i in range(posts):
            posted = T0 + timedelta(days=i * 3 + a * 0.1, hours=rng.randint(0, 23))
            you = rng.random() < 0.5
            mult = (2.2 if you else 0.6) if signal else 1.0
            views = size * mult * math.exp(rng.gauss(0, 0.5))
            cap = ("You will get asked this in your interview" if you else "Market recap for today") + f" {rng.randint(0, 99)}"
            rows.append({"posted_at": posted.isoformat(), "platform": "youtube_shorts", "niche": "finance",
                         "account": f"acct{a}", "post_id": f"{a}-{i}", "caption": cap, "followers": str(int(size * 10)),
                         "views": str(int(views)), "collected_at": SEEN, "duration_s": "30"})
    return rows


def test_build_never_uses_the_future():
    rows = synth()
    x_all, _, kept_all = cm.build(rows)
    cut = sorted(r["posted_at"] for r in rows)[len(rows) // 2]
    x_half, _, kept_half = cm.build([r for r in rows if r["posted_at"] <= cut])
    n = len(kept_half)
    assert [r["post_id"] for r in kept_all[:n]] == [r["post_id"] for r in kept_half]
    assert np.allclose(x_all[:n], x_half)


def test_young_posts_and_thin_accounts_are_left_out():
    rows = synth(n_accounts=1, posts=8)
    _, y, kept = cm.build(rows)
    assert len(y) == 1      # posts are 3 days apart; only the 8th has 5 earlier posts that are 7+ days old
    for r in rows:
        r["collected_at"] = r["posted_at"]       # zero days old
    assert len(cm.build(rows)[1]) == 0


def test_backtest_finds_a_real_signal_and_rejects_noise():
    real = bt.walk_forward_corpus(synth(signal=True))
    noise = bt.walk_forward_corpus(synth(signal=False, seed=7))
    assert real["status"] == "proven", real
    assert real["rank_corr"] > 0.5 and real["top_third_vs_bottom_third"] > 1.5
    assert noise["status"] == "unproven", noise


def test_backtest_routes_corpus_without_file_grades(tmp_path):
    path = tmp_path / "corpus.csv"
    merge(path, synth())
    out = bt.run(path)
    assert out["youtube_shorts/finance"]["model"] == "ridge"      # small market: too few rows for trees


def test_predict_new_prefers_the_pattern_that_worked():
    rows = synth()
    you = cm.predict_new(rows, {"account": "acct0", "caption": "You will get asked this in your interview"})
    recap = cm.predict_new(rows, {"account": "acct0", "caption": "Market recap for today"})
    assert you["status"] == "ok" and you["expected_vs_usual"] > recap["expected_vs_usual"]
    assert cm.predict_new(rows, {"account": "nobody", "caption": "x"})["status"].startswith("account")


def test_discover_ranks_channels_by_hits():
    page = {"items": [{"snippet": {"channelId": "A", "channelTitle": "a"}},
                      {"snippet": {"channelId": "B", "channelTitle": "b"}},
                      {"snippet": {"channelId": "A", "channelTitle": "a"}}]}
    got = youtube.discover("finance", "KEY", get=lambda u, p: page)
    assert [c["channel_id"] for c in got] == ["A", "B"] and got[0]["hits"] == 2


def test_hookcheck_refuses_small_and_reads_direction(tmp_path):
    from reelscore import calibrate as cal
    path = tmp_path / "h.csv"
    path.write_text("hook,skip_rate\n" + "".join(f"{i},{1 - i / 30}\n" for i in range(5)))
    assert "need" in cal.hookcheck(path)["status"]
    path.write_text("hook,skip_rate\n" + "".join(f"{i},{1 - i / 30}\n" for i in range(25)))
    out = cal.hookcheck(path)
    assert out["rank_corr_hook_vs_skip"] == -1.0 and out["status"].startswith("negative association")


def test_collect_reads_account_list_file(tmp_path, monkeypatch):
    from reelscore import cli
    lst = tmp_path / "a.txt"
    lst.write_text("# comment\n@one\n\n@two\n")
    seen = []
    monkeypatch.setenv("YOUTUBE_API_KEY", "K")
    monkeypatch.setattr(youtube, "collect", lambda acct, niche, key, mx: seen.append(acct) or [])
    assert cli.main(["collect", "youtube", str(lst), "--niche", "finance", "--out", str(tmp_path / "c.csv")]) == 0
    assert seen == ["@one", "@two"]


def test_report_lists_every_market_and_stales(tmp_path):
    from datetime import date
    from reelscore import report
    corpus = tmp_path / "c.csv"
    rows = synth()
    rows += [{**r, "platform": "instagram_reels", "post_id": "ig" + r["post_id"]} for r in synth(n_accounts=1, posts=6)]
    merge(corpus, rows)
    text = report.write(corpus, tmp_path / "R.md", date(2026, 12, 2))
    assert "youtube_shorts/finance" in text and "instagram_reels/finance" in text
    assert "| proven |" in text and "| unproven |" in text
    assert report.is_stale(date(2026, 10, 1), date(2026, 12, 2)) and not report.is_stale(date(2026, 11, 20), date(2026, 12, 2))


def test_format_features():
    f = cm._caption("POV: your MD asks for the model at 5:59pm")
    assert f["pov_format"] == 1 and f["second_person"] == 1
    assert cm._caption("3 mistakes every intern makes")["list_format"] == 1
    assert cm._caption("Day 14 of learning DCFs")["series_format"] == 1
    assert cm._caption("Market recap")["pov_format"] == 0


def test_market_runs_discover_collect_backtest_report(tmp_path, monkeypatch, capsys):
    from reelscore import cli
    rows = synth()
    by_acct = {}
    for r in rows:
        by_acct.setdefault(r["account"], []).append(r)
    monkeypatch.setenv("YOUTUBE_API_KEY", "K")
    monkeypatch.setattr(youtube, "discover", lambda q, key, mx: [{"channel_id": a, "hits": 1} for a in by_acct] + [{"channel_id": "bad", "hits": 9}])

    def collect(cid, niche, key, mx):
        if cid == "bad":
            raise LookupError("gone")
        return by_acct[cid]
    monkeypatch.setattr(youtube, "collect", collect)
    out = tmp_path / "R.md"
    assert cli.main(["market", "finance", "money tips", "--corpus", str(tmp_path / "c.csv"), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "160 Shorts from 8 channels" in printed and '"status": "proven"' in printed
    assert "youtube_shorts/finance" in out.read_text()


def test_recent_posts_are_not_treated_as_known(monkeypatch):
    rows = synth(n_accounts=1, posts=12)

    def last_features(views):                            # change the post just before the last one
        return cm.build(rows[:-2] + [dict(rows[-2], views=views), rows[-1]])[0][-1]
    base = cm.build(rows)[0][-1]
    assert np.allclose(base, last_features("999999999")) and np.allclose(base, last_features("1"))
    monkeypatch.setattr(cm, "KNOWN_AFTER_DAYS", 0)       # without the lag the same change leaks in
    base = cm.build(rows)[0][-1]
    assert not (np.allclose(base, last_features("999999999")) and np.allclose(base, last_features("1")))


def test_large_market_uses_trees_and_still_rejects_noise():
    real = bt.walk_forward_corpus(synth(n_accounts=12, posts=45))
    noise = bt.walk_forward_corpus(synth(n_accounts=12, posts=45, signal=False, seed=3))
    assert real["model"] == "gradient boosting" and real["status"] == "proven", real
    assert noise["status"] == "unproven", noise


def test_second_label_needs_owner_insights():
    rows = synth()
    assert "second_label_send_save_rate" not in bt.walk_forward_corpus(rows)
    for r in rows:                      # owner rows: sends and saves track views here
        r.update(reach="1000", shares=str(int(r["views"]) // 100), saves="10")
    out = bt.walk_forward_corpus(rows)["second_label_send_save_rate"]
    assert out["posts"] >= 20 and out["rank_corr"] > 0.3


def test_training_labels_respect_the_same_seven_day_lag(monkeypatch):
    rows = synth(n_accounts=6, posts=20)
    _, _, kept = cm.build(rows)
    dates = [datetime.fromisoformat(r["posted_at"]) for r in kept]
    seen = []

    def check_training(x, y):
        def predict(batch):
            seen.append((len(y), len(batch)))
            return np.zeros(len(batch))
        return "ridge", predict

    monkeypatch.setattr(cm, "fit_model", check_training)
    result = bt.walk_forward_corpus(rows)
    start = len(kept) - result["predictions"]
    assert start > bt.MIN_TRAIN
    for train, batch_size in seen:
        assert train >= bt.MIN_TRAIN
        assert dates[train - 1] + timedelta(days=cm.KNOWN_AFTER_DAYS) <= dates[start]
        start += batch_size
    assert start == len(kept)
    assert result["within_channel"]["channels"] == 0
    assert result["within_channel"]["median_rank_corr"] is None


def test_corpus_reports_channel_level_ranking_separately():
    result = bt.walk_forward_corpus(synth(n_accounts=4, posts=45))
    assert result["within_channel"]["channels"] == 4
    assert result["within_channel"]["median_rank_corr"] > 0.5


def test_replay_rejects_nonfinite_metadata_inputs_and_predictions(monkeypatch):
    import pytest

    rows = synth()
    monkeypatch.setattr(cm, "fit_model", lambda x, y: ("test", lambda batch: np.full(len(batch), np.inf)))
    with pytest.raises(ValueError, match="finite"):
        bt.walk_forward_corpus(rows)
    monkeypatch.setattr(cm, "build", lambda rows: (np.array([[np.nan]]), np.array([1.0]), []))
    with pytest.raises(ValueError, match="finite"):
        bt.walk_forward_corpus(rows)
