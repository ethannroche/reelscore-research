# Delivery rules

Use a trusted local JSON file. All paths resolve relative to its directory. You
can give the same clip different hooks and captions under unique IDs. The reviewer
measures each distinct resolved path once. It limits review to ten minutes per file.

```python
import json
from pathlib import Path

from reelscore.review import review
from reelscore.brief import html

path = Path("brief.json")
result = review(json.loads(path.read_text()), base_dir=path.parent, ocr=False)
print(result["profiles"]["Mobile teaser"]["pick"])
page = html(result)
```

The required fields are a nonempty `clips` list and a nonempty `profiles` object.
Each clip needs a unique string `id` and a local `file`. Optional `hook` and
`caption` are literal text. The optional `baseline` ID turns on point changes.
The optional `project` names the report.

## Profile fields

Bounds are inclusive and apply only if set. Unknown fields, invalid ranges,
nonnumeric values, duplicate JSON keys at the command line and empty weight
vectors are errors. An empty profile ranks by checklist alone.

| Fields | Unit and bounds |
|---|---|
| `min_width`, `min_height` | Pixels, 0 to 65,536 after right-angle display rotation |
| `min_aspect`, `max_aspect` | Width divided by height, rounded to three decimals, 0 to 100 |
| `min_duration_s`, `max_duration_s` | Seconds, 0 to 600 |
| `max_still_s`, `max_silence_s`, `max_first_sound_s` | Seconds, 0 to 600 |
| `min_caption_coverage` | Exact fraction of eight samples with at least two words. Seven hits give 0.875 and fail a 0.88 minimum. |
| `min_total`, `min_hook`, `min_pace`, `min_sound_off`, `min_audio`, `min_share` | Integer score compared to a threshold from 0 to 100 |
| `weights` | Specify all five keys from the README, each 0 to 100, at least one positive. The total uses their normalized weighted mean. |

Review uses the published priors unless explicit weights are supplied. To reuse
a fitted file, copy its weights object into the profile. This keeps the review
repeatable when someone recalibrates the separate grade command.

## Interpretation

- The file's first video and first audio streams are inspected. The signal
  detector uses 20 ms mono windows at −40 dBFS. A silent or missing track has
  no first sound. An early-ending track is padded with silence.
- Picture changes use ten downscaled grey frames per second. A still interval
  spans comparisons between frames, so a held shot may read one sample short.
  Review intentional pauses and title cards before cutting.
- OCR is opt-in for review. Install Tesseract and use `--ocr` to sample text.
  Unchecked captions give a neutral sound-off score of 50, but explicit
  sound-off or coverage requirements fail. OCR is heuristic and cannot certify
  spelling, transcription, legibility or accessibility.
- Flags use your profile limits. Notes are generic editorial suggestions and
  never override a passing requirement. Each section ranks independently.
- JSON schema 1 reports profiles, rules, weights, rankings, individual
  violations with time ranges, and raw measurements. The client report omits
  filenames, detected text, captions and source footage. No scripts or remote
  assets are needed. Only share labels and metrics you are authorized to share.
