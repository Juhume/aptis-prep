# Aptis Prep

A self-hosted study platform for the **Aptis ESOL General** English exam (British Council). It plans what to practise
every day from your own results, runs timed mock exams in an exam-like interface, and grades Writing and Speaking with
Claude against the Aptis rating scales.

> **Language.** The app is for Spanish speakers: the interface, the explanations in the exercises and the code
> comments are in Spanish. The exercises themselves are in English, and so is this README.

Built by Julio Huerta.

## Why I built it

I needed a B2 in all four skills for an Aptis exam one month away, and the place that asked for it counted the
**lowest** skill, not the overall result. A strong Reading would not make up for a weak Writing, so I had to know,
day by day, which part was costing me the most points. My diagnostic Writing came out at B1 less than three weeks
before the exam. I built this over that month while using it every day, and passed with a **C1, 179 out of 200**.

## Features

- **A plan that recalculates itself.** Each day is built from your attempts. The parts that cost you the most points
  come first, and skills already above target move to a weekly maintenance block.
- **Calendar generated from your dates.** It runs from your exam date and start date: a three-day diagnostic, mock
  exams on Saturdays in the last weeks, and a final stretch with no new material.
- **Mock exams** with the five components in exam order and with exam timing. They use sets kept apart from
  practice, in an interface modelled on the real one.
- **Writing and Speaking feedback.** Claude grades each part with the official task scales and gives bands, an
  estimated 0-50 score and CEFR level. You also get corrections, an improved version of your answer and the errors
  you repeat most.
- **Speaking that stays local.** Your recordings are transcribed on your own machine with faster-whisper, and Claude
  only receives the text. Fluency is measured from word timings: words per minute, pauses and fillers.
- **An exercise bank of its own**:
  - full sets: 10 Core, 8 Reading, 9 Listening, 18 Writing and 10 Speaking
  - 20 Speaking Part 4 drills, each with a model answer
  - 383 review cards
  - Listening audio generated with Kokoro TTS, mostly with British voices
- **Spaced review.** It holds collocations, linkers and exam phrases. Your own corrected mistakes are added as cards
  too.
- **Study guide**, a printable cheat sheet (`www/chuleta.html`) and a list to memorise (`www/memoria.html`).
- **Installable PWA** that works on a phone. There is also an optional daily reminder on Telegram.

## Architecture

```mermaid
flowchart LR
    subgraph Client["Phone or browser · installable PWA"]
        UI["Preact + htm<br/>no build step"]
    end

    subgraph Host["Your computer or home server"]
        Proxy["HTTPS proxy (optional)<br/>Tailscale Serve, Caddy…"]
        App["server/app.py<br/>Python stdlib HTTP + /api"]
        Plan["plan.py<br/>daily plan and levels"]
        Grader["grader.py<br/>Writing and Speaking"]
        Whisper["transcribe.py<br/>faster-whisper"]
        DB[("SQLite<br/>attempts · corrections<br/>recordings · review deck")]
        Aviso["aviso.py<br/>daily timer (optional)"]
    end

    Claude["Claude Code CLI<br/>claude -p · JSON schema"]
    TG["Telegram (optional)"]

    subgraph Build["Build time"]
        Content["content/*.json<br/>exercise bank"] --> BuildPy["build/build.py<br/>validate · publish"]
        BuildPy --> Kokoro["Kokoro-82M TTS"]
    end

    UI <--> Proxy <--> App
    App <--> DB
    App --> Plan
    App --> Grader --> Claude
    App -- "recordings queue" --> Whisper --> DB
    Aviso -- "GET /api/state" --> App
    Aviso --> TG
    BuildPy -- "www/data · www/audio" --> App
```

The server uses only the Python standard library. The transcriber starts on demand when recordings are waiting and
exits after two idle minutes, which frees the RAM used by the model.

## Quick start

You need Python 3.10 or newer (tested with 3.12 on Linux). The server and the build use only the standard
library, so there is nothing to install yet.

```bash
git clone https://github.com/Juhume/aptis-prep.git && cd aptis-prep
cp .env.example .env                 # optional: set your exam date (see Configuration)
python3 build/build.py --no-tts      # validate content/, publish www/data/, seed the review deck
python3 server/app.py                # aptis en http://127.0.0.1:8933 · plan … → examen …
```

Open <http://127.0.0.1:8933>. If you don't set a date, the first run creates a four-week plan that starts that day
and saves it in `state/dates.json`, so it does not move. To change it, set `APTIS_EXAM_DATE` (and optionally
`APTIS_START_DATE`) in `.env` and restart. It is best to do this before the first build, so the review deck is
spread over your real dates.

What each part needs:

| Part | Needs |
|------|-------|
| Plan, Core, Reading, mock structure, review deck, guide | Nothing more: works with the Quick start |
| Listening audio | Generated audio (see [Audio](#audio)) |
| Writing feedback | [Claude Code CLI](#grading) and [your own rubrics](#bring-your-own-rubrics) |
| Speaking feedback | All of the above, plus [transcription](#transcription) and HTTPS for the microphone on a phone ([Using it from your phone](#using-it-from-your-phone)) |

If something is missing, the feedback screen tells you what and offers **Reintentar** (retry). The rest of the app
keeps working.

## Full setup

Audio and transcription need a few Python packages. Install them in a virtual environment in `venv/`, which the app
picks up on its own for those tasks (on Debian and Ubuntu, `python3 -m venv` needs the `python3-venv` package):

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### Audio

The Listening recordings and the examiner's voice that reads the Speaking questions are generated with
[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) through `kokoro-onnx`. You also need `ffmpeg`.

Download `kokoro-v1.0.fp16.onnx` and `voices-v1.0.bin` from the
[kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases) into `models/`, then run
`venv/bin/python build/build.py` without `--no-tts`. Only missing files are generated, so later runs are fast.
For the exam-room background noise in Speaking (eight voices talking at once), also run
`venv/bin/python build/sala.py`.

### Transcription

Speaking uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (`small.en` by default, int8 on the CPU).
It is in `requirements.txt`. The model is downloaded the first time a recording arrives. The server runs the
transcriber with `venv/bin/python` when it exists (`APTIS_PYTHON` overrides it).

### Grading

Writing and Speaking are graded by the [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI
(`claude -p`). It runs with no tools and no MCP servers, and its output is checked against a JSON schema. Install
the CLI and log in once, interactively, as the user that runs the server. If the binary is not on `PATH`, point
`APTIS_CLAUDE` to it. `APTIS_MODEL` and `APTIS_MODEL_FALLBACK` choose the models.

### Bring your own rubrics

The grader pastes the Aptis task rating scales into every prompt, from `server/rubrics/writing.md` and
`server/rubrics/speaking.md`. They are **not included**: the official scales belong to the British Council.
[`server/rubrics/README.md`](server/rubrics/README.md) describes where they come from and the format the grader
expects. Without them, grading stops with a clear error instead of grading without a scale.

### Using it from your phone

Browsers only allow the microphone on HTTPS (or on `localhost`), so Speaking from a phone needs HTTPS in front of
the server. Any reverse proxy works, for example:

- **Tailscale Serve**, reachable only from your own devices: `tailscale serve --bg 8933`
- **Caddy**, on a domain you control: `caddy reverse-proxy --from aptis.example.com --to 127.0.0.1:8933`

> The server has **no authentication**. Keep it on `127.0.0.1` behind a private proxy like Tailscale, or put
> authentication in your proxy. Do not expose it to the internet as it is.

From the phone you can add it to the home screen as an app.

## Configuration

All settings are environment variables. They can also go in a `.env` file at the root of the repo; values already
set in the environment take precedence. Relative paths are resolved from the repo root. The full list, with
comments, is in [`.env.example`](.env.example).

| Variable | Default | Purpose |
|----------|---------|---------|
| `APTIS_EXAM_DATE` | start + 28 days (saved) | Exam day, `YYYY-MM-DD` |
| `APTIS_START_DATE` | first run (saved) | First day of the plan |
| `APTIS_EXAM_TIME` | `09:00` | Exam start time: countdown and exam-day reminder |
| `APTIS_TZ` | `Europe/Madrid` | Time zone for "today", the plan and the review deck |
| `APTIS_HOST` | `127.0.0.1` | Address the server listens on |
| `APTIS_PORT` | `8933` | Server port |
| `APTIS_LOG` | unset | `1` logs every request |
| `APTIS_STATE` | `state` | Database, recordings and backups |
| `APTIS_DB` | `state/aptis.sqlite` | SQLite database (point it at a copy for tests) |
| `APTIS_MODELS` | `models` | Kokoro model files |
| `APTIS_PYTHON` | `venv/bin/python` if it exists, else the current Python | Interpreter for transcription and audio |
| `APTIS_CLAUDE` | `claude` on `PATH`, else `~/.local/bin/claude` | Claude Code CLI binary |
| `APTIS_MODEL` | `opus` | Model that grades Writing and Speaking |
| `APTIS_MODEL_FALLBACK` | `sonnet` | Model used if the first one fails |
| `APTIS_EXPLAIN_MODEL` | `sonnet` | Model that explains a wrong multiple-choice answer |
| `APTIS_WHISPER` | `small.en` | faster-whisper model |
| `TELEGRAM_BOT_TOKEN` | unset | Daily reminder: your bot's token |
| `TELEGRAM_CHAT_ID` | unset | Daily reminder: the chat it writes to |
| `APTIS_PUBLIC_URL` | unset | Daily reminder: adds an "Open" button with this URL |

Your target lives in [`www/data/scoring.json`](www/data/scoring.json), which also documents each key in `_help`:

| Key | Default | Purpose |
|-----|---------|---------|
| `target_level` | `B2` | CEFR level you are aiming for (`A1` to `C1`). The marks, verdicts and gaps use it. |
| `lowest_skill_counts` | `true` | `true`: your weakest skill is your level, which is common for universities and employers. `false`: the overall Aptis CEFR counts. |
| `targets` | B2 cut + ~1 SEM | Target with a safety margin, per component, on the 0-50 scale. Adjust it if you change `target_level`. |
| `target_bands` | B2 values | Band that each Writing and Speaking part needs for your level |
| `diag_pool` / `mock_pool` | `*-01` / 3 sets per component | Sets reserved for the diagnostic and for the mock exams |

### Supported plan lengths

The calendar is designed for **2 to 8 weeks** and is generated from your two dates:

- **Every plan** starts with a three-day diagnostic and a day to read it. It ends with two lighter days, a
  "fine-tuning" day and an exam-eve day.
- **Mock exams** fall on Saturdays, one, two and three weeks before the exam (or the Saturday before those dates).
  Each is followed by a review day. The day before the first one suggests the official practice test, which uses the
  real exam interface.
- **Shorter than 2 weeks**: there may be no mock exam at all, because a mock has to fall on a Saturday from day 6
  on, a week or more before the exam. Below 8 days the final stretch loses a day too.
- **Longer than 8 weeks**: it works. The weeks between the diagnostic and the mocks follow the standard weekly
  template, and the three mocks still happen in the last three weeks. The review deck brings in 15 new cards a day,
  so its 383 cards run out after about 26 days.

Days outside the plan show "El plan aún no ha empezado" before the start and "Después del examen" after it.

## How it works

### A plan built from what you do

- `server/plan.py` builds each day from the attempts table. Days not fixed by the calendar follow a weekly template.
  Its "flex" slots go to your weakest skill, or to the part that costs you most points.
- One lucky result is not enough to take a skill out of the plan. The level used for decisions is the worse of your
  last two tests.
- The day's plan is frozen the first time it is requested. That way the app and the reminder always say the same
  thing.
- The diagnostic uses each component's first set (`diag_pool`). Those sets stay out of practice until you have done
  the diagnostic.

### A grader measured before trusting it

I tested the grader against **120 texts and 73 real recordings** whose levels were set by official examiners
(Cambridge, IELTS, Trinity, LanguageCert). The headline figures exclude the few rated examples (8 texts and
5 speakers) that are fed to every prompt as anchors, so they come from 112 texts and 68 speakers:

| Component | Lands on the right side of B2 | Adjustment |
|-----------|-------------------------------|------------|
| Writing | 88 % | none needed |
| Speaking | 63 % → **87 %** | It underrated by almost a full level, so every part scored above zero gets one extra band |

The method and the files the scripts expect are described in [`calib/README.md`](calib/README.md). The corpus itself
is not included.

### The exercise bank

Every set in `content/` follows the official format of its part and was written for this app. The format and quality
rules are in [`content/README.md`](content/README.md), which doubles as the brief for writing new sets.
`build/build.py --check` validates them. If you have an official practice test, you can import it for your own use:
see "Sets oficiales" in that file.

## Optional deployment

- **systemd** (Linux): `deploy/systemd/` has user-unit templates for the server (`aptis.service`) and for the daily
  reminder (`aptis-aviso.service` and `aptis-aviso.timer`). They assume the repo is in `~/aptis-prep`; the comments
  inside show how to install them.
- **Telegram reminder**:
  1. Create a bot with [@BotFather](https://t.me/BotFather) and send it any message.
  2. Get your chat ID from `https://api.telegram.org/bot<token>/getUpdates`.
  3. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
  4. Run `python3 server/aviso.py --dry` to see the message without sending it.

  The reminder sends nothing outside the plan's dates.
- **Backups**: the server copies the database when it starts and every 6 hours to `state/backups/`, keeping the
  last 28 copies. Include `state/` in your own backups.
- **Starting over**: `python3 build/reset_progress.py` makes a backup first, then deletes attempts,
  recordings and review progress, and seeds the deck again.

## Development

```bash
python3 build/build.py --check                               # validate content/
python3 -m py_compile server/*.py build/*.py
for f in www/js/*.js www/js/*/*.js build/*.mjs; do node --check "$f"; done
```

End-to-end test and screenshots with Playwright (`npm install` installs `playwright-core`). Run them against a
throwaway database, because the e2e test leaves attempts behind:

```bash
APTIS_DB=/tmp/aptis-test.sqlite APTIS_PORT=8934 python3 server/app.py &
APTIS_BASE=http://127.0.0.1:8934 CHROMIUM_PATH=/usr/bin/google-chrome node build/e2e.mjs
APTIS_BASE=http://127.0.0.1:8934 CHROMIUM_PATH=/usr/bin/google-chrome node build/shot.mjs simulacro /tmp/mock.png
```

Without `CHROMIUM_PATH` the scripts use Playwright's own browser (`npx playwright-core install chromium`).

## Repository structure

```
server/
  app.py           HTTP server: static files (with Range, which Safari needs for <audio>) and the /api
  config.py        settings: environment variables, .env, plan dates
  plan.py          calendar, daily plan, estimated levels, mock exams, review deck limits
  grader.py        Writing and Speaking grading with Claude, error tagging
  transcribe.py    faster-whisper worker and fluency metrics
  aviso.py         daily Telegram reminder (optional)
  rubrics/         rating scales (not included, see the README there)
www/               the PWA: Preact views, exam runners, styles, photos for Speaking
  data/scoring.json  target level, cut scores, targets, part weights, calibration (hand-written)
  vendor/          Preact + htm bundle and its licenses
content/           exercise bank (JSON), study guide and review decks
build/
  build.py         validates content/, publishes www/data/, generates audio, seeds the review deck
  tts.py, sala.py  Kokoro audio and the exam-room noise
  calib.py, calib_audio.py   grader calibration (needs the corpus, not included)
  qa.py, tag_mistakes.py     content checks, tagging of older corrections
  reset_progress.py          start over (with a backup)
  e2e.mjs, shot.mjs          end-to-end test and screenshots
deploy/systemd/    service and timer templates
calib/             calibration data (not included, see the README there)
```

## Not included

| What | Why |
|------|-----|
| Official rating scales (`server/rubrics/*.md`) | Copied from the British Council's *Aptis Technical Manual*. See the README in that folder for the format. |
| The official practice test (`content/*-oficial.json`) | British Council material. It can be imported for personal use (see `content/README.md`). |
| Calibration corpus (`calib/*.json`, recordings) | Exam boards' sample texts and real candidates' recordings, which I cannot redistribute |
| `state/`, `www/audio/`, `www/data/` (except `scoring.json`), `models/`, `venv/` | Your attempts and recordings, generated files and downloaded models |

## License

The code and content of this project are released under the [MIT License](LICENSE).

Third-party material keeps its own license:

- `www/vendor/preact-htm.mjs`: [Preact](https://preactjs.com/) (MIT) and [htm](https://github.com/developit/htm)
  (Apache-2.0). Full texts are in [`www/vendor/LICENSES.md`](www/vendor/LICENSES.md).
- The Speaking photos in `www/img/speaking/` are public domain or Creative Commons. Authors and licences are listed
  in [`CREDITS.md`](www/img/speaking/CREDITS.md); CC BY-SA images stay under CC BY-SA.

Aptis is a trademark of the British Council. This project is not affiliated with or endorsed by the British Council.
