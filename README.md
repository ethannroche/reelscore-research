# ReelScore

ReelScore answers three questions about short videos. Does an edit meet a delivery brief? Which past clips stood out for their own channel? After two days, which clip will gain the most views by day 19?

The first question uses local video measurements. The second uses matched historical posts. The third compares fixed ranking rules against later observations. None establishes that changing an edit causes more views or sales.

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
