# Methods and inputs

## File checklist

The [grader](../reelscore/score.py) combines motion, audio timing, contrast, visible words, pacing and loop similarity. Optional opening lines and captions add English-language text rules. A question, a concrete number or a direct address can change the hook score. Motion is a poor proxy for quality in a deliberate still shot. A high checklist score supplies no evidence that an idea will find an audience.

The [reviewer](Review.md) uses explicit profile weights or the built-in defaults. The separate `grade` command also reads fitted weights from `data/weights.json` in the current working directory when present.

## Match a clip to its peers

Use a CSV with this header or the longer [collector schema](../reelscore/collect/__init__.py).

```csv
platform,niche,account,post_id,posted_at,collected_at,duration_s,views
```

Use unique post IDs, stable account labels, offset-aware ISO timestamps, positive durations and nonnegative integer view counts. Select a single platform and niche with `--market platform/niche`. For `shortlist`, records must share one UTC collection date.

The default screen considers clips aged 7 to 365 days and lasting 12 to 20 seconds. Each needs at least five other clips from the same account within a factor of two in age and 1.5 in duration. Removing the highest or lowest peer bounds the median across all single omissions. A clip passes only if the lowest median stays at or above 1,000 views and the clip has at least twice the highest median. See [the screen](../reelscore/shortlist.py) for rejection codes and the complete matching rules.

## Compare historical predictions

For metadata experiments add `caption` and `followers` when available. Use positive view counts and dated observations. The target is the natural log of views divided by the median for earlier posts from that account. A scored post needs at least five earlier posts published at least seven days before it. The model uses ridge regression below 300 training rows and gradient boosting above that threshold, including 300.

- `backtest` fits in publication order with a seven-day gap before each metadata prediction batch. A pooled sample gets the legacy label `proven` only with at least 30 predictions, Spearman correlation of at least 0.30, a positive 90% lower interval endpoint and a top-to-bottom third median ratio of at least 1.5. This is a descriptive threshold. Resampling individual posts may understate uncertainty for correlated clips.
- `holdout` freezes history seven days before the last quarter of eligible posts, excludes age and follower count from features, then compares the model with the channel median and last-five median. It averages absolute log error within channels, gives each channel equal weight and resamples paired channel differences 5,000 times. Negative model-minus-baseline error favors the model.
- `predict` estimates a multiple of the account median from metadata. A snapshot can include growth that occurred after later videos were published. Neither replay reconstructs the counts an editor would actually have seen at posting time. Feature contributions come from a linear fit even when the prediction uses trees.

These metadata checks differ from the [momentum comparison](Momentum.md), which uses repeated observations of the same clips.

## Optional owner data

For graded `backtest` and `report` runs, provide all five scores for every row and use one outcome per platform and niche. The replay rejects nonfinite features, outcomes and model predictions before ranking. Provide both sends and saves plus positive reach for `engagement_per_reach`. Two zeros mean zero engagement. If both engagement fields are empty throughout a market, provide reach and a positive account median for `reach_over_median`. Partial fields or mixed outcomes stop the replay. When the bottom third averages zero, lift is undefined and the gate stays unproven. The optional metadata owner metric excludes rows without complete shares and saves.

For `calibrate --log data/results.csv`, record comparable outcomes at a consistent age.

```csv
file,hook,pace,sound_off,audio,share,reach,sends,saves,comments
```

The calibration target is (sends + 0.5 × saves) divided by reach. Fitting needs 20 positive-reach observations. A better leave-one-out rank score than the defaults saves local weights. Reserve fresh posts for independent validation. The separate `hookcheck` reads `hook,skip_rate` and checks for a negative association.

For `compare`, pass `--ours` a JSON list from `grade --json` and `--higgsfield` a directory of your own exported analysis JSON files. Match each MP4 basename to the same JSON stem. Agreement measures similarity between graders. It cannot establish audience performance.

## Optional network commands

`collect`, `discover` and `market` use live APIs. Only run them with authorized inputs and an understanding of the provider's quota and access rules. The test suite uses synthetic responses. Provider access, field availability and live results are unverified.

| Source | Environment variables used by the adapter |
|---|---|
| YouTube | `YOUTUBE_API_KEY` |
| Instagram discovery | `IG_USER_ID`, `IG_TOKEN` |
| Instagram owner | `IG_TOKEN`, optional `IG_USERNAME` |
| TikTok owner | `TIKTOK_TOKEN` |

The YouTube adapter uses duration up to 180 seconds as a proxy for short-form uploads. The Instagram adapter leaves duration empty. Supply measured durations before using those rows for matching. Keep account lists and exports in an ignored directory.
