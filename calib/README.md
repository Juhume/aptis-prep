# Grader calibration (data not included)

Before trusting Claude as an examiner, I measured it against performances whose level is already known. This
folder held that data in the private version. It is not published: the texts are copied verbatim from exam boards'
sample materials (Cambridge English, IELTS, Trinity and LanguageCert) and the recordings are real
candidates. None of it is mine to redistribute. The scripts that use it are in `build/`.

## Files the scripts expect

| File | Written by | Content |
|------|-----------|---------|
| `corpus.json` | by hand | Writing scripts and Speaking transcripts with a reference CEFR level |
| `audio_sources.json` | by hand | Speaking recordings: URL, candidate turns (`segments` with `start`/`end`) and reference level |
| `corpus_audio.json` | `build/calib_audio.py` | Each recording cut to the candidate's turn and transcribed with the **same** faster-whisper setup as the app, with fluency metrics |
| `anchors.json` | by hand | A few rated examples (8 texts + 5 speakers) that `grader.py` injects into every prompt to pin the scale |
| `results-<tag>.json` | `build/calib.py run` | Bands given by the grader in each run |

A `corpus.json` entry looks like this:

```json
{
  "id": "cam-b2f-p2-A", "kind": "writing", "task_type": "formal email",
  "prompt": "<task given to the candidate>", "text": "<the candidate's answer, errors included>",
  "ref": {"cefr": "B2", "cefr_basis": "explicit: <who states it>"}
}
```

`anchors.json` uses the same fields plus `why` (one line on what makes it that level). If the file is missing,
the grader simply runs without anchors.

## How reference levels were assigned

Every entry records, in `ref.cefr_basis`, which rule gave its level. The main ones:

- **explicit**: the publisher states the CEFR level of that performance.
- **Cambridge subscale marks (0-5)**: on Cambridge's scales, band 3 is the exam's target level, 5 one level above and
  1 one level below. The level comes from the mean of the subscales.
- **IELTS bands**: mapped to CEFR with the official IELTS comparison table.
- **Aptis task bands**: mapped with the official task scales (e.g. Writing Task 4: 3 = B2.1, 4 = B2.2, 5 = C1).

## Method and results

```
build/calib.py run --runs 3 --exclude-anchors   # blind grading, 3 runs per sample, anchors left out of the test set
build/calib.py report base                      # exact / ±half a level / correct side of B2 / bias / MAE / spread
```

The number that matters for this exam is whether a performance lands on the right side of B2.

| Component | Correct side of B2 | Finding | Action |
|-----------|-------------------|---------|--------|
| Writing | 88 % | bias -0.27 levels | none |
| Speaking | 63 % | underrated by about 0.8 levels | `+1` band per part (`www/data/scoring.json > calibration.speaking_band_shift`), which took it to **87 %** |

The Speaking bias makes sense: the grader only sees a Whisper transcript, and Whisper tidies up speech. That is also
why the grader judges fluency from word timings (words per minute, long pauses, fillers) and not from the text.
