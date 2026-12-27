# Which clip keeps gaining views?

An editor has several recent posts and time to study one. Should they pick the post with the largest audience, or the one gaining the most views today?

In a historical replay of **3,865 YouTube videos lasting 1–60 seconds**, the latest one-day gain identified the largest subsequent gain in **424 of 605 groups**. Sorting by total views identified 366. Picking by two-day growth identified 401. These were decisions after initial performance was visible. The outcome was subsequent view growth. We did not measure how an edit affected growth.

## What changes under a shared observation date?

The calendar-matched sensitivity check uses the earliest eligible same-start cohort per channel display name. It is stricter than the original relative-age comparison, although the recorded observation date need not be the upload date. The replay found 377 recent-growth hits versus 323 total-view hits across 542 groups. A further 193 groups had incomplete follow-up. Unknown outcomes could put the difference across all 735 groups between −0.95 and +15.65 percentage points. On 12–20 second videos, only 68 of 95 same-date groups had complete outcomes. The two rules found 44 and 38 leaders. A two-sided paired exact test on 11 wins and five losses gives p = 0.210. There is no demonstrated advantage in that narrow format or in the finance niche.

## Run the decision before the outcome

Use comparable videos with cumulative views observed at the same ages. Day 0 is the first observation. Day 2 is two calendar days later. Use stable account IDs, one platform per file and no duplicate videos. Keep the sampling time and time zone consistent. The CLI checks counts and IDs but cannot independently establish timestamps or data provenance.

Save an early CSV with exactly these columns. This tiny example is synthetic.

```csv
video_id,channel_id,day0,day1,day2
A,studio,30,35,65
B,studio,100,101,103
C,studio,1,65,66
```

```sh
python -m reelscore momentum freeze early.csv --out decisions.json
```

Record the printed SHA-256 separately before the outcome is known. The program will not overwrite a decision file. The plan lists every eligible post and all three picks for each account. The last daily gain picks A, the current total picks B and two-day growth picks C. A digest detects later edits against a separately held copy. It does not prove when the file existed.

On day 19 collect all candidate totals in a separate file.

```csv
video_id,day19
A,95
B,120
C,89
```

```sh
python -m reelscore momentum score decisions.json later.csv --sha256 "$RECORDED_DIGEST"
```

A added 30 views, B added 17 and C added 23. The comparison scores A as the winner. The CLI rejects incomplete follow-up, reports extra rows, and never treats a missing total as zero. It permits negative net growth after platform adjustments. Groups with fewer than three candidates are excluded before scoring. A score tie selects the lexicographically smallest video ID. A tie in observed growth credits any winner. Intervals are withheld below 20 groups.

## Evidence and limits

| Sample | Videos | Groups | Latest daily gain | Total views | Two-day gain | Difference vs total, percentage points (95% interval) |
|---|---:|---:|---:|---:|---:|---:|
| 1–60 seconds | 3,865 | 605 | 70.1% | 60.5% | 66.3% | +9.59 (+5.46 to +13.72) |
| 12–20 seconds | 412 | 73 | 64.4% | 54.8% | 54.8% | +9.59 (−2.74 to +20.55) |
| Complete groups only | 3,268 | 498 | 70.7% | 59.2% | 66.3% | +11.45 (+6.83 to +16.06) |
| November 1 onward | 2,709 | 436 | 69.0% | 57.3% | 65.1% | +11.70 (+6.88 to +16.51) |
| First same-date cohort per title, complete only | 3,258 | 542 | 69.6% | 59.6% | 64.9% | +9.96 (+5.72 to +14.21) |

**Selection.** The archive has 62,389 rows. Drop all 1,509 rows with repeated video IDs. Of 17,511 remaining 1–60 second posts, 10,444 had observations on days 0, 1 and 2. A further 2,984 lacked day 19, leaving 7,460. Removing 3,595 in sparse groups leaves 3,865. The first analysis compares posts at matched relative ages, sometimes across dates. Groups use exact display names, which can merge or split accounts. The archive covers multiple languages and categories. Duration cannot establish Shorts format or finance relevance.

**Calendar sensitivity.** The final row uses the earliest qualifying calendar date for each display name. We first fixed 735 groups using days 0–2 only. Of those, 193 lacked at least one outcome. Assigning each missing group its best or worst possible paired difference, with zero when picks coincide, bounds the full comparison against total views at **−0.95 to +15.65 points**. Missing data could erase the advantage. The complete-group, later-period and calendar checks reuse observations and were chosen after the first comparisons.

**Statistics.** Each group contributes one binary hit per rule. Intervals resample whole groups in pairs 3,000 times with seed 0. They assume independent groups, condition on observed cases and lack multiple-test adjustment. The 12–20 second estimate is inconclusive. A uniform random choice has 22.86% expected accuracy over the full 605 groups. Recent gain and two-day gain differ by 3.80 points (+0.66 to +6.94). No model fitting was needed.

**Next decision.** Before using this for a finance series, archive fixed-age counts for every candidate and keep an externally timestamped plan. Compare the rules once per account on fresh 12–20 second videos, publish all exclusions and keep the default ranking unchanged unless the one-sided lower bound in the [prospective protocol](Finance%20protocol.md) is positive and the sampling design passes review.

## Reproduce the historical replay

Source credit goes to Gustav Sloth, Aarhus University, [YouTube Videos With View Count Time Series](https://doi.org/10.5281/zenodo.14602718), version 1, January 2025, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The local study extracts dates, duration, ID, title grouping and cumulative totals, filters rows and computes original comparisons. No video media is needed. No external code is loaded from the data files.

Run from the repository root in a fresh checkout. The second input is optional and adds checks against the separate longer-video CSV. The archived JSON includes those checks. Never deserialize the raw input with a pickle loader. The script checks a fixed digest first and reads literal tokens with Python's standard-library disassembler.

```sh
curl -fsSL 'https://zenodo.org/records/14602718/files/videos.pkl?download=1' -o videos.dat
curl -fsSL 'https://zenodo.org/records/14602718/files/videos_labeled.csv?download=1' -o labeled.csv
python -m scripts.momentum videos.dat labeled.csv > replay.json
python -m pytest -q tests/test-momentum.py
```

Dates run from September 30 through December 4, 2024 for first observations. Missing or repeated dates count as unknown. The optional CSV excludes ≤60 second videos. Its day values match all comparable raw measurements on unique shared IDs, but it includes values absent from the raw dates. The short-video analysis uses only raw dates. The CSV sensitivity is separate.

[Aggregates](Momentum%20results.json) · [Design notes](Momentum%20protocol.md) · [Reader](../scripts/momentum.py) · [Scoring](../reelscore/momentum.py)
