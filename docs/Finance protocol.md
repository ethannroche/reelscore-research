# ReelScore | prospective finance cohort

This is an analysis plan. No fresh observations, external registration or audience test are claimed. The September 30 to December 4, 2024 historical replay is a separate sensitivity check.

## Question

Can the latest day's view gain pick the future view leader more reliably than the day-two total? The decision unit is one distinct YouTube channel with at least three 12–20 second finance clips published on one UTC date. Use stable video and channel IDs. Before collecting, record the enrollment list, objective finance tag, window, target channels and close date externally. Keep the first eligible date per channel, record sparse days and missing early captures, and never replace a group based on future performance. A snapshot cannot prove that all videos were submitted.

## Fixed measurement

Capture cumulative views at 6, 30, 54 and 462 hours after publication with a 30-minute tolerance. Use UTC timestamps, the same platform and count definition. Archive raw exports outside the repo. Freeze early inputs before any day-19 result is available. For staggered dates, enroll a synchronized wave and seal it before its first outcome. Archive the returned digest with an independent timestamp. Never backfill from current counts. If a later measurement is unavailable, omit that row from the later file and document the reason. The candidate stays in the denominator.

Choose by day-two minus day-one views versus day-two total. A tied pick uses the lowest video ID in bytewise ASCII order. A hit means the pick shares the highest day-19 minus day-two gain. Counts can fall. The paired outcome per channel is −1, 0 or 1. A common pick always contributes zero. Use every frozen channel. Extreme assignments use nonnegative later counts consistent with the observed values. A partially observed group contributes the tightest attainable range given its known counts. Each pick tied for the lead receives one full hit.

## Decision

One primary contrast, one final look. Treat channels as independent sampling units only if recruitment supports it. A simultaneous trend or common owner can break that assumption. Use a one-sided 95% Hoeffding lower limit on the worst feasible paired sample mean, subtracting sqrt(2 log(20) / n) on the fraction scale. This conservative limit handles bounded scores and avoids degenerate bootstrap intervals. Do not recommend a ranking change unless the lower limit clears zero. Even then require external protocol and sampling review. The software never changes a default. Historical display names and first-observation dates cannot establish independent channels or known publication ages. No revenue or engagement claim follows.

## Operator workflow

Use `python -m reelscore finance-trial enroll early.csv --out locked.json` and archive the returned hash and plan outside the analyst's machine. Dates must be UTC to the second, e.g. `2026-01-01T06:00:00Z`. First file header in exact order

```csv
video_id,channel_id,topic,published_utc,duration_ms,day0,at0,day1,at1,day2,at2
```

After the registered close use `python -m reelscore finance-trial assess locked.json later.csv --sha256 DIGEST`. Second file header

```csv
video_id,day19,at19
```

Both inputs use unformatted nonnegative cumulative counts and stable IDs. Read the *paired bounds* before interpreting any complete-only gap. The interval concerns missing measurement, whereas the one-sided lower limit also allows for sampling variability under independence. The design cannot tell whether views reflect posting, distribution or quality. A digest detects changed bytes relative to a trusted copy. It does not prove when enrollment happened or that the clips were finance content.

## Historical comparison

The [retrospective replay](Momentum.md) reports the feasible paired hit differences for partially observed same-date groups. For the full 735 historical groups, 480 pairs picked the same post and 61 groups still have an unresolved comparison. Recent growth could have lost by seven or won by 115 net hits. Timing comes from first observations and account grouping from display names, so this replay cannot qualify as the prospective trial. The stricter 12–20 second slice is reported separately, without a finance label.

For the 12–20 second slice, 529 clips entered 95 eligible groups. Recent growth hit 44 leaders and cumulative views hit 38 in the 68 complete groups. Of 27 incomplete groups, 10 could change the comparison. Across all 95, the attainable paired gap ranges from −4 to +16 net hits, or −4.21 to +16.84 percentage points. Missing later counts can take any value from 0 through 9,999,999,999,999,999,999 under the input schema. The two-sided paired exact p-value on complete groups alone is 0.210. These clips have no verified finance classification. Keep the current ranking.
