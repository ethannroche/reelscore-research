# What is a second review worth?

[Open the offline report](Second%20look.html)

**48 more leaders in 194 extra checks.** Start with the clip that gained the most views on the last day. Inspect the day-two total-view leader as well if it is a different clip. This gives an editor a shortlist before learning which clip will add the most views by day 19.

| Same first observation date | Complete groups | Recent pick hits | Two picks cover | Extra checks | Recoveries per 100 extra checks |
|---|---:|---:|---:|---:|---:|
| 1–60 seconds | 542 | 377 | 425 | 194 | 24.74 |
| 12–20 seconds | 68 | 44 | 49 | 24 | 20.83 |

A hit means the list includes at least one tied or outright leader. The second rule recovered 48 of 165 misses. A larger list naturally has more chances. To control for that, we replayed all 62,389 original rows with the same review budget.

## What if an editor chose another second clip?

Keep the first pick and all review slots fixed. Only add a check when the latest one-day growth leader differs from the day-two total-view leader. In those same slots compare total views against the runner-up in one-day growth and a uniform draw from the remaining clips. Break ties by ascending video ID before checking later outcomes. A group with a successful first pick cannot earn another hit. Ties for the later leader count once.

| Duration | Checks with outcomes | Total views | Growth runner-up | Expected at random |
| --- | ---: | ---: | ---: | ---: |
| 1–60 s | 194 | 48 | 54 | 22.60 |
| 12–20 s | 24 | 5 | 8 | 3.89 |

In the wider sample both choices recovered 35 leaders, total views alone 13 and the runner-up alone 19. Neither added a hit in 127 cases. The alternatives selected the same clip 96 times. In 31 of 61 incomplete slots the alternatives picked different clips. A six-hit lead for the runner-up could therefore become anything from a 25-hit deficit to a 37-hit lead. This conservative missing-data range assigns either choice the win in every unresolved disagreement. It rules out a firm ranking on the available evidence.

We also varied which runner-up to take when recent growth tied, keeping the first pick and all review slots unchanged. Eleven of the 194 complete slots had a tie. The possible runner-up outcomes range from 51 to 59 recoveries (53.79 expected under a uniform tie break). In the smaller sample, six of 24 slots tied and the range is 7–9. These are tie-breaking limits on completed groups, separate from the missing-outcome limits above.

This retrospective comparison uses a review schedule determined by the two initial rules. It does not evaluate which accounts deserve a second check. A uniform alternative's expected gain sums the share of remaining candidates tied for top later growth in each initially missed group. It is conditional on these clips and dates. The short-duration subset overlaps the larger sample.

[Stored counts](Second%20alternatives.json) · [Row-level code](../scripts/alternatives.py). Follow the [archive instructions](Momentum.md) for the single pinned raw file. Run `python -m scripts.alternatives videos.dat` and compare the JSON. The extractor only reads literal tokens after verifying the file digest. No video or thumbnails are needed. The stored counts contain no account identifiers.

## Account for the missing groups

Of 735 groups, 480 chose the same video under both rules. Only 255 called for a second check. In 61 of those groups at least one day-19 result was unavailable. Counting each as zero or one more recovery gives 48–109 recoveries in 255 checks, or **18.82–42.75 per 100**. At a target of one recovery per five checks, three successes among the 61 would be enough. The data cannot establish whether that happened.

For 12–20 seconds, 27 of 95 groups were incomplete. Ten needed a second check. The range is 5–15 recoveries in 34 checks, or 14.71–44.12 per 100. Both ranges describe missing outcomes. They do not quantify sampling uncertainty.

## Verify without downloading data

Run `python -m scripts.look > second-review.html` at a fresh path to rebuild the report from the stored counts.

Run `python -m scripts.secondlook` in the repository root. It uses the [stored aggregates](Momentum%20results.json). For the larger sample, 102 groups hit only on recent gain, 48 only on total views, 275 on both and 117 on neither. The first two counts describe different **outcomes**. They omit 44 groups that chose different clips but had the same outcome.

The [original calculation](../scripts/momentum.py) bounded net wins by adding or subtracting one for each incomplete group with different picks. Its published endpoints are −0.952 and +15.646 percentage points. Multiply their difference by 735 and divide by 200. The nearest integer is 61. The script checks both rounded endpoints, then subtracts 61 from 255. This also matches the archived 61 unresolved comparisons.

To regenerate inputs, follow the [archive replay](Momentum.md) and run `python -m scripts.secondlook --aggregate replay.json`. To compare your own picks directly, use `python -m scripts.secondlook --early early.csv --later later.csv` with the [same CSV columns](Momentum.md). Omit unavailable outcomes. Preserve the original early rows separately. This diagnostic does not authenticate the collection dates or replace the frozen decision file.

## Try the same budget with a random alternative

```sh
python -m scripts.secondlook --early "docs/Second early.csv" --later "docs/Second later.csv"
```

In the fictional rows, two complete groups call for second checks. The total-view picks recover one leader. Uniformly drawing any other clip in each of those same groups also recovers one in expectation. The third group lacks follow-up and remains in the bounds. For each eligible complete group where the recent pick missed, the expected recovery is the number of tied leaders divided by the number of remaining clips. An already successful first pick earns no further credit. The random alternative uses the same slots and sees no outcomes when picking.

## Where the evidence ends

This replay uses [Gustav Sloth’s 2024 observations](https://zenodo.org/records/14602718). The replay excluded every copy of a repeated ID and required the first three observations. It kept the first date with at least three eligible clips per exact display name. Display names can conflate channels. Observation dates can differ from upload dates. The duration checks overlap. No separate market or finance label was available. This analysis used previously seen outcomes.

[MIT Technology Review](https://www.technologyreview.com/2008/12/04/217469/a-winning-web-formula/amp/) covered [Szabo and Huberman’s research](https://arxiv.org/abs/0811.0405) on predicting later popularity from early observations. Here the outcome is the largest **subsequent gain** within a group. Nothing was fitted. No edits, revenue or creator behavior were measured.
