# ReelScore

## A fast start missed more than half the clips that tripled

In a retrospective test of 2,763 clips, 89 of 680 accelerating posts tripled their day-two count by day 19. Another 111 of 2,083 flat or slowing clips did too. Adding acceleration to a size and duration forecast helped slightly per clip. With equal weight per display name, that small advantage disappeared. Paid exposure and the opening itself are absent from the public counts.

[Open the offline replay](docs/Breakout.html) · [Check the 62,389-row source and method](docs/Openings.md) · [Inspect the raw scores](docs/Breakout.json)

To compare **actual openings and organic traction**, use `python -m reelscore hooks freeze` with a labeled 24-hour export, then `python -m reelscore hooks score` with seven-day outcomes. The tool matches posts from the same creator, separates boosted and unknown traffic, and reports three-second hold, completions, shares, saves, non-follower reach and later growth. The [fictional worked example](docs/Hook%20review.html) shows how a better opening hold can coincide with weaker later growth. [Use the two sample CSV files and commands](docs/Openings.md#measure-the-opening-and-natural-traction-separately).

## Compare second picks

**Is a second clip worth reviewing?** In 542 historical groups, one pick covered 377 later view-growth leaders. Adding the total-view leader only when it differed cost 194 extra checks and covered 48 more. On the same slots the growth runner-up recovered 54 and a uniform pick would average 22.60. Missing outcomes could reverse the ranking and widen the total-view yield to 19–43 extra leaders per 100 checks across all planned groups. [Open the offline results](docs/Second%20look.html) or [check the arithmetic](docs/Second%20look.md) with `python -m scripts.secondlook`. The exercise measures shortlist coverage. Editing impact remains unknown.

Other tools answer four questions about short videos. Does an edit meet a delivery brief? Which past clips stood out for their own channel? After two days, which clip will gain the most views by day 19? Where did viewing change within one published edit?

The first question uses local video measurements. The second uses matched historical posts. The third compares fixed ranking rules against later observations. The fourth aligns watch ratios with timed captions. None establishes that changing an edit causes more views or sales.

## Try it offline

Use Python 3.10 or newer. The video examples and full test suite need `ffmpeg` with libx264 and `ffprobe` on your PATH. Tesseract is optional for caption sampling. Run these commands from the repository root in a virtual environment.

```sh
python -m pip install -e '.[test]'
python -m reelscore review --demo --html review.html
python -m scripts.example
python -m reelscore shortlist --corpus data/example.csv --market synthetic/studio --html references.html
python -m pytest -q
```

The demos generate two four-second clips and a table of 192 fictional posts. They require no account, API key or external dataset. Choose fresh paths for the HTML reports and example CSV on a repeat run.

| Output | What to check |
|---|---|
| [Delivery report](docs/Example%20Review.html) | The draft goes silent from 1 to 3 seconds. The recut passes mobile. Neither edit meets the landscape aspect ratio. |
| [Reference shortlist](docs/Synthetic%20references.html) | The screen finds two planted outliers in each of six fictional studios. The largest view count and the largest multiple of a channel's usual views belong to different clips. |

## Review a local edit

Save this as `brief.json` beside your own video files, then run `python -m reelscore review brief.json --require-pass`.

```json
{
  "project": "Studio teaser",
  "baseline": "draft",
  "clips": [
    {"id": "draft", "file": "draft.mov"},
    {"id": "recut", "file": "recut.mov"}
  ],
  "profiles": {
    "Mobile teaser": {"max_silence_s": 0.5, "max_still_s": 1, "min_aspect": 0.55, "max_aspect": 0.58}
  }
}
```

A passing edit ranks ahead of a failing edit. With `--require-pass`, a profile with no passing edit returns exit code 1. Bad inputs return 2. Use `--ocr` to check caption coverage or `--json` to inspect measurements and violations. See the [delivery rules](docs/Review.md).

For an individual checklist, run `python -m reelscore grade draft.mov --no-ocr`. The default weights are `hook` 35%, `pace` 20%, `sound_off` 15%, `audio` 10% and `share` 20%. They are editorial choices.

## Where did viewing change?

```sh
python -m reelscore retention --demo --html retention.html
python -m reelscore retention local/curve.csv --duration 20 --srt local/cut.srt --html local/moments.html
```

[Open the synthetic report](docs/Retention.html) to inspect the first command. The watch ratio falls 24 percentage points near 6 seconds and rises 12 points near 14 seconds. Four missing segments leave 94 of 99 adjacent comparisons. The chart keeps the gap visible. A large difference across that gap is never scored.

For the second command, use one video you can analyze, its exact duration in seconds and a CSV with just these YouTube Analytics fields. This four-row fragment is fictional.

```csv
elapsedVideoTimeRatio,audienceWatchRatio
0.29,0.91
0.30,0.90
0.31,0.66
0.32,0.66
```

- Keep the [elapsed ratios](https://developers.google.com/youtube/analytics/dimensions#elapsedVideoTimeRatio) in ascending hundredths from 0.01 to 1.00. They mark exclusive segment ends. Omitted rows or blank watch ratios mean unknown. Zero is observed.
- Enter decimal [watch ratios](https://developers.google.com/youtube/analytics/metrics#audienceWatchRatio). Use 0.82 for 82%. Replays can push a ratio above 1. Do not substitute relative retention or mix videos.
- Supply plain UTF-8 SRT captions from the same edit, such as a FilingFrame Relay sidecar, or omit `--srt`. ReelScore checks the time range but cannot prove the captions match. It shows text overlapping each side of the boundary. The clock marks where two intervals meet, not an exact exit time.
- `--min-change-pp 5` is the default editorial threshold. Every adjacent change of at least that size is listed, largest absolute move first. Ties go to the earlier change. These are descriptive flags, not a significance test. Check the original edit before choosing a change to test.
- `--json` includes all 100 positions and their missing values. The command does not contact YouTube, retrieve media or edit the input. Reports can contain transcript text. Keep them private and use a new destination for each HTML file.

**Could a 24-point drop mean zero exits?** Yes. In [100 fictional playbacks](tests/test-retention.py), 24 stop at 40 seconds and 24 finishers replay seconds 41 through 60. The curve looks identical to 24 stops at 60 seconds with no rewinds. Check [stoppedWatching](https://developers.google.com/youtube/analytics/metrics#stoppedWatching) separately before counting stops.

## Check the ranking against a baseline

In a [historical replay](docs/Momentum.md), recent growth picked the later leader in **377 of 542** complete groups that shared a first observation date. Total views picked **323**. Another **193** groups had missing follow-up. Across all 735 groups, the possible difference ranged from **−0.95 to +15.65 percentage points**. The missing outcomes could reverse the result.

The [aggregate counts](docs/Momentum%20results.json) and [replay script](scripts/momentum.py) accompany the analysis. [Reproduction instructions](docs/Momentum.md#reproduce-the-historical-replay) link to the original public archive. This repository contains no raw archive, channel list, owner logs or media.

Use the [two-CSV example](docs/Momentum.md#run-the-decision-before-the-outcome) to freeze decisions before scoring. A separate [prospective protocol](docs/Finance%20protocol.md) defines a timed trial for finance-themed videos and handles missing outcomes. No prospective results are claimed.

## Explore the metadata model

```sh
python -m reelscore backtest --corpus data/example.csv
python -m reelscore holdout --corpus data/example.csv
python -m reelscore report --corpus data/example.csv --out data/results.md
```

The example checks the software. Its planted patterns supply no evidence about real audiences. See [methods and input formats](docs/METHOD.md) for account baselines, calibration, optional API collectors and their limits.

Keep local media, exports, credentials, plans and output files private. The `data/` and `local/` directories are ignored by Git. Reports can contain labels and post IDs. JSON can include file names or detected text. Inspect any output before sharing it.
