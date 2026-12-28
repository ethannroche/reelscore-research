# Do stronger openings carry through to later views?

[Public replay](Breakout.html) · [Matched example with fictional data](Hook%20review.html) · [Public replay counts](Breakout.json)

The public archive can test a claim about how views grow. It cannot tell us what an editor said in the opening or who paid for distribution. The second workflow takes those details from the owner. Neither analysis identifies the cause of a breakout.

## An accelerating clip can still stall

During November 1–15, 2024, **89 of 680** accelerating clips reached three times their day-two views by day 19. Among the other clips, **111 of 2,083** did. Acceleration here means that day two added more views than day one. It captured 44.5% of the 200 clips that tripled. A review queue limited to accelerating clips would miss 111 and include 591 that failed to triple.

This threshold is a research convention for one sample. A jump from 100 views to 300 counts the same as reaching three million from one million. There is no platform-wide viral threshold in this study.

### Could you have predicted it?

For each clip, predict the chance that the day-19 count reaches three times the day-two count. Use only earlier observations for fitting. Score each probability against 0 or 1 and average squared errors. This is a Brier score, where lower is better.

| Inputs | Mean per clip | Mean after giving each display name equal weight |
| --- | ---: | ---: |
| Training frequency | 0.067429 | 0.069796 |
| Early views and duration | 0.065273 | 0.067247 |
| Also use acceleration | 0.064857 | 0.067265 |

Acceleration helped slightly per clip. The advantage disappeared under equal weighting by name. For a twofold target the same reversal appears. For fivefold growth, acceleration slightly improves both averages. Display names are imperfect account identifiers. Shared ownership, recommendations, common dates and repeated creators can link outcomes.

**Practical use.** Keep a sample of flat or slowing clips in the next review. A large raw difference between groups can add little to a model that already accounts for early popularity and duration. Do not use acceleration to infer whether a clip received paid promotion.

### Rebuild from raw observations

Follow the [pinned archive instructions](Momentum.md#reproduce-the-historical-replay) for the single numerical time-series file. It contains no required video media. Never deserialize untrusted Python objects. The reader verifies the pinned digest and extracts literal tokens only. From the source root, use new output paths.

```sh
python -S -m scripts.breakout videos.dat > replay.json
diff docs/Breakout.json replay.json
python -S -m scripts.breakoutreport > rebuilt.html
diff docs/Breakout.html rebuilt.html
```

1. Use [Gustav Sloth’s v1 observations](https://zenodo.org/records/14602718), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). From 62,389 rows remove every copy of repeated IDs. Require a channel label, 1–60 seconds in duration, nondecreasing day 0, 1 and 2 cumulative views, and at least 100 day-two views. This leaves 9,414. Observation dates are offsets from the first measurement. They may differ from upload ages. Duration cannot establish Shorts format.
2. Retain 1,424 observations whose day 19 falls before November 1. Fit on the 1,300 recorded outcomes. Leave out 545 crossing the cutoff. Score the next 2,763 clips first observed November 1–15. They reach day 19 by December 4, the last **first-observation** date. All had recorded outcomes. None of their 1,549 display names occurred in the training set.
3. Group initial counts by powers of ten at day two and duration in bands of 15 seconds. Estimate each group's probability as `(hits + 20 × training rate) / (observations + 20)`. Estimate the richer model the same way after splitting each group by acceleration. For an unseen cell fall back to the coarser estimate, then the training frequency. Twenty represents a modeling choice. No test labels enter the fit.
4. The next 4,682 eligible clips include 2,506 missing outcomes. Only 2,176 have measured scores. Assigning each missing outcome either result puts the tripling rate between 5.66% and 60.11% for accelerating clips and 1.80% and 54.86% for others. The missing observations could reverse the ordering. See [counts and alternate thresholds](Breakout.json).
5. This is a retrospective analysis. We examined the archive before defining the test, and a duplicate-ID screen uses the entire extract. Calling it a prospective forecast or evidence that an edit caused growth would overstate it.

## Measure the opening and natural traction separately

The owner's comparison asks what happens after the first day. Change the first three seconds and leave the rest as similar as possible. Before outcomes arrive, choose a primary contrast, one platform, the enrollment period, a later confirmation block and a stop date. Label every eligible post, including weak ones. Keep the original export and plan private. A natural-traffic label requires evidence from the owner through the entire measurement window. A public count or an empty ads field is insufficient.

The fictional [early CSV](Hook%20starts.csv) and [follow-up CSV](Hook%20outcomes.csv) show the required order. Run from a source checkout after the README setup. Use fresh paths. Save the printed digest independently and pass its 64 characters without quotes around any placeholder.

```sh
python -m reelscore hooks freeze "docs/Hook starts.csv" --split 2025-02-01T00:00:00Z --test question --control statement --out plan.json
python -m reelscore hooks score plan.json "docs/Hook outcomes.csv" --sha256 DIGEST --html review.html
```

The first command matches early rows without any day-seven results. The second rederives the pairs, rejects edited plans and scores only the original matches. A digest shows whether a local file changed relative to a receipt. It does not prove when the plan existed or whether all posts were enrolled. The earlier interval and the later one are reported side by side. No model is fit to the hook labels.

### Labeling and time rules

- Use globally unique video IDs, stable account IDs and one consistent platform definition per file. Label the content topic and production format before examining performance. Record whole seconds from 3 to 60. Use UTC timestamps with whole seconds, ending in Z. Capture the two snapshots at 24 and 168 hours after posting, each within 30 minutes.
- Use `style` to compare two predeclared spoken, written or visual openings. Examples include a result shown first versus a setup or a visible mistake versus a clean demonstration. Keep labels consistent and record the actual first line in `opening`. Do not substitute the caption or title. With a text-only contrast, replace both label switches with `--feature question`. Other choices are `specific` for any digit, `stakes` for a small English keyword list, `second_person` for direct address in the first eight words, and `setup_opener` for stock introductions. These [lexical flags](../reelscore/text.py) miss context. An empty opening is excluded in text mode. Avoid searching all contrasts and reporting just the winner.
- `traffic24` and `traffic168` describe the full period since publication. Use `organic` only for a documented unpromoted post. A boosted post with unpaid traffic is `mixed`. Ad-only is `paid`. Missing evidence is `unknown` or blank. Check the platform's own [traffic report](https://support.google.com/youtube/answer/9314415?hl=en) and [advertising source](https://developers.google.com/youtube/analytics/dimensions#insightTrafficSourceType) where applicable. The tool cannot certify these labels.
- For `views24` and `views168` use cumulative counts from the same definition. At 24 hours add starts, starts held at three seconds, completions, unique accounts reached, non-followers reached, shares and saves when available. The hold and completion counts use the same starting population. A completion must have crossed three seconds. Use whole counts, leave unavailable optional metrics blank and preserve observed zeros. A ratio needs both matching denominators at least 100. A share or save is an action, so its rate can exceed one per person. Some platform reports do not expose these fields. Do not invent them.
- Use one line per eligible ID at follow-up. Omit unavailable observations. A later traffic label other than organic makes the pair unresolved. A downward revision in reported cumulative views remains signed. Never drop an initial pair because the count fell.

### Matching and interpretation

Each pair shares account, platform, topic, format and period. Posts are at most seven days apart and durations differ by at most two seconds. Earlier posts must complete their entire seven-day window including tolerance before the cutoff. Within a group, start with the closest time difference first, then closest length, then video IDs. Each post appears at most once. Version 2 reassigns existing matches only along paths that add a pair. This gives the largest feasible number of pairs, without optimizing total distance. Version 1 receipts keep the earlier greedy rule. For example, with test posts on January 2 and 9 and controls on January 8 and 15, a nearest-only choice pairs 9 with 8 and strands January 2. Version 2 pairs 2 with 8 and 9 with 15. Performance metrics play no role in choosing the links. The second pairing can increase time separation, so check comparability even when coverage improves. Look at exclusion counts before interpreting results.

The primary comparison uses **additional views from hour 24 to 168**. Count test wins, control wins and ties. Bound net wins by giving all unresolved pairs to either arm. Both absolute growth and tripling can depend on exposure. The latter is a secondary measure among posts with at least 100 early views. Early differences cover the frozen pairs even if later follow-up is unknown.

For each metric, calculate the test minus control gap within each pair, the median gap within each account, then the median across accounts. Every contributing account has one vote in this summary. A direction is shown only with at least 10 complete pairs and three accounts, the same direction in the account summary and a net-win range excluding zero. These are reporting guardrails, not a statistical test. The missing-pair bounds cover net wins only. The medians may also change with missing data. Treat every contrast as exploratory until a separately timed randomized comparison supports it.

**Fictional example.** The 51 first-day rows include three paid, mixed or unknown cases. Twenty-four pairs remain. The later period has ten complete pairs across four accounts, one missing follow-up and one mixed post. The question style gains about eight percentage points in early hold but loses four in completion, five shares per thousand reached and 300 later views in the typical matched comparison. The tool suggests testing earlier delivery of the promised payoff. All effects in this example were constructed. They are not recommendations about actual viewers.

The generated HTML omits post IDs and transcripts. The plan contains both and the JSON includes paired IDs. Keep all files local. Posting time, exposure mix and audience composition can still confound the comparison. No network requests or account credentials are required.
