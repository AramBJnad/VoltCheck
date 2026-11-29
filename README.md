# VoltCheck

*The site visit copilot for Reonic installers.*

Reonic track, Big Berlin Hack 2026. Upload a site visit's **meeting transcript** and **photos**, pick the **checklist type**, and the app fills the Reonic checklist for you:
- each answer comes with its evidence (photo or transcript quote);
- photos are sorted into the right slots;
- conflicts and gaps are flagged;
- risks (asbestos roof, old meter cabinet, …) are raised for the planner;
- what's still missing can be requested from the homeowner through a portal link. Their answers flow back in automatically.

Uploaded photos and transcripts stay locally under `data/`, while visits, runs, edits, homeowner requests, and Gemini response caches are stored in **ClickHouse** (ClickHouse Cloud or a local ClickHouse container).

---

## Turn it on (Windows)

1. Install **Python 3.11 or newer** from https://www.python.org/downloads/. Tick "Add python.exe to PATH" during setup.
2. Configure **ClickHouse** (choose one):
   - **ClickHouse Cloud (recommended):** create a service in ClickHouse Cloud and put its HTTPS endpoint and credentials into `.env`:
     ```env
     CLICKHOUSE_URL=https://<host>:8443
     CLICKHOUSE_USER=default
     CLICKHOUSE_PASSWORD=<your-password>
     CLICKHOUSE_DATABASE=onevisit
     ```
   - **Local Docker (optional):** run a local ClickHouse server on the default `http://127.0.0.1:8123`:
     ```powershell
     docker run -d --name voltcheck-clickhouse -p 8123:8123 -p 9000:9000 --ulimit nofile=262144:262144 clickhouse/clickhouse-server
     ```
3. Get a **Gemini API key** at https://aistudio.google.com/apikey.
4. In this folder, **double-click `start.bat`**, or in PowerShell run:
   ```powershell
   .\start.ps1
   ```

On the first run the script:
- creates a Python environment in `.venv` and installs the dependencies (about a minute);
- creates `.env` from `.env.example` if missing and asks for your Gemini API key (required: the app always uses Gemini);
- verifies connectivity to `CLICKHOUSE_URL` and bootstraps the `onevisit` database and tables automatically;
- starts the server and opens **http://127.0.0.1:8000** in your browser.

Stop the server with **Ctrl+C** in the window. Later starts skip the setup and take a few seconds.

### Without the script (any OS)
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
On macOS or Linux, use `.venv/bin/python` and `cp` instead. Put your ClickHouse credentials and Gemini API key into `.env` before starting.

---

## Using it

1. **New visit.** Fill in:
   - **Checklist type**: one of the 9 types from `checklist.types.ts`.
   - **Checklist template**: the example `checklist.example.en.json` is offered for `h360Offer`. For any other type, upload a template JSON whose `type` matches.
   - **Visit details**: reference, date, engineer, homeowner name and contact.
   - **Scope** (optional): leave it empty to detect it from the conversation.
   - **Conversation**: choose either the **transcript JSON** or a **voice memo** (m4a, mp3, wav, ogg, webm, …). A voice memo is turned into a transcript with speakers and times by `MODEL_VOICE`, then used exactly like an uploaded transcript.
   - **Photos**.
2. **Wait for the run.** A progress bar shows each stage: sorting photos, reading the transcript, filling the checklist. A typical visit takes 1–3 minutes.
3. **Action list.** Work through what needs you, in this order:
   - flags for the planner;
   - **conflicts**, each showing both sides with evidence. Pick one or keep the current answer;
   - items that **need you**;
   - **missing** items (required first);
   - photos that went into no slot;
   - low-confidence answers.
4. **Checklist.** The full template in Reonic's order, with block colours and a "ready to sign" status per segment.
   - Click an evidence chip to see the photo, or the transcript at that moment.
   - **Edit** changes a value. Edits are pinned: re-runs never overwrite them.
   - **Not applicable** marks an item that doesn't apply.
   - **Sign** a segment by typing a name. Signatures that lock a segment freeze it until the signature is removed.
5. **Homeowner requests.** Missing photos and answers the homeowner can provide appear as drafts.
   - Edit and **approve** them, then send the **portal link** to the homeowner.
   - Their uploads and answers start a new run automatically. A request closes itself once its item is filled.
6. **Export JSON** downloads the filled checklist. It's keyed by the template's own item and part ids.
7. **💬 Ask** opens a side panel on any visit, past or new. Type a question or press **🎤 Speak** (transcribed by Gradium; check the text, then send).
   - Answers come only from the stored results and link to their sources: click a chip to open the item, photo or transcript moment.
   - Questions can also cover other visits ("which visits have an asbestos flag?").
   - The panel is read-only: it explains the results and says where to change them.
   - **🔊** under an answer reads it aloud (Gradium text-to-speech, in the panel's language); click again to stop. The **Read aloud** switch reads every new answer automatically and is remembered.
   - Behind it: after every run and edit, the results are written to a search index in ClickHouse (`idx_docs`, `idx_gen`); past visits are indexed on start-up. Gemini (`MODEL_CHAT`) answers with read-only lookups in that index, at most 6 per question.

You can add more photos or transcripts to a visit at any time ("Add photos" / "Add transcript"). Only the new material is sent to Gemini; everything else comes from the ClickHouse cache.

---

## Configuration (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | – | Your Gemini API key |
| `MODEL_TRIAGE` | `gemini-4-carbon` | Photo sorting, quality check, meter/nameplate reading (strongest model for every photo) |
| `MODEL_SECOND_LOOK` | `gemini-4-carbon` | Full-resolution second look at critical or unclear photos (meter cabinet, roof, nameplate) |
| `PHOTO_ENHANCER` | `gemini` | Blurry photos are flagged and an enhanced copy is read again. `gemini` = AI restoration (falls back to `pillow`), `pillow` = sharpening in code, `off` = flag only |
| `MODEL_ENHANCER` | `gemini-3-pro-image` | Image model used by `PHOTO_ENHANCER=gemini` |
| `MODEL_VOICE` | `gemini-3.5-transcribe` | Turns a voice memo into a transcript with speakers and timestamps (verbatim mode, up to 30 minutes per file) |
| `MODEL_CHAT` | `gemini-3.8-flash` | The "Ask" side panel: answers questions about the results with read-only tools over the ClickHouse search index |
| `GRADIUM_API_KEY` | – | Gradium key for spoken questions in the "Ask" panel (optional: without it the panel is typed only) |
| `GRADIUM_LANGUAGE` | `en` | Language of spoken questions: `en`, `de`, `fr`, `es`, `pt` |
| `GRADIUM_URL` | `https://api.gradium.ai/api/speech/asr` | Gradium speech-to-text endpoint (`eu.api.gradium.ai` for EU-only processing) |
| `GRADIUM_TTS_URL` | `https://api.gradium.ai/api/speech/tts` | Gradium text-to-speech endpoint for reading answers aloud |
| `GRADIUM_VOICE` | – | Voice id for reading aloud; empty = a voice matching the panel's language |
| `MODEL_TRANSCRIPT` | `gemini-4-argon` | Reads the transcript: speakers, scope, facts, announced photos |
| `MODEL_FILL` | `gemini-4-argon` | Maps the evidence onto each segment's items |
| `MODEL_COMPILER` | `gemini-4-carbon` | Once per template: groups duplicate questions, decides who can answer what |
| `MODEL_REQUESTS` | `gemini-3.5-flash-lite` | Words the homeowner requests |
| `MODEL_FALLBACK` | `gemini-3.8-flash` | Used automatically when a model above fails |
| `SECOND_LOOK` | `true` | Turn the second look off to save cost |
| `MAX_PARALLEL_CALLS` | `4` | Gemini calls at the same time |
| `CLICKHOUSE_URL` | `http://127.0.0.1:8123` | ClickHouse HTTP/HTTPS endpoint (e.g. `https://<host>:8443` for ClickHouse Cloud) |
| `CLICKHOUSE_USER` | `default` | ClickHouse username |
| `CLICKHOUSE_PASSWORD` | `""` | ClickHouse password |
| `CLICKHOUSE_DATABASE` | `onevisit` | ClickHouse database (created automatically on startup if missing) |
| `CLICKHOUSE_TABLE_PREFIX` | `""` | Optional prefix prepended to all 7 table names (used by tests for isolation) |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Where the server listens |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:8000` | Base of the homeowner portal link |
| `DATA_DIR` | `data` | Local folder for uploaded photos and transcripts |

The model IDs were taken from Google's Gemini models page on 2026-11-28. If Google renames one, change it here.

---

## How it works

The full design is in [ARCHITECTURE.md](ARCHITECTURE.md). In short: separate steps, the model proposes, code decides.

| Stage | What happens | Where |
|---|---|---|
| S0 Intake | Validates the template against `checklist.types.ts` (including the rules in its comments) and the transcript format. Removes photo location data | `app/pipeline/ingest.py`, `app/checklist/model.py` |
| S1 Compile | Flattens the template into tasks: Radio item, Checkbox part, Image slot, Freetext item. Gemini groups duplicate questions and marks who can answer each one (cached per template) | `app/checklist/compile.py`, `app/pipeline/canonical.py` |
| S2 Photos | One call per photo: category, quality, readings, risk cues, which slots it fits. Code assigns slots, respecting `maxAttachments` and `allowedAttachmentType`. Blurry photos are enhanced and read again; the original stays flagged, and readings from an AI-enhanced copy are marked as unverified | `app/pipeline/photos.py`, `app/pipeline/enhance.py` |
| S3 Transcript | Speaker roles (played-back media is ignored), scope, facts with their kind (estimate, measurement, …), photos announced during the visit. Code drops any fact whose quote isn't in the transcript | `app/pipeline/transcript.py` |
| S4+S5 Fill | Per segment, Gemini maps evidence onto each item's own options. Option ids are an enum, so it **can't invent an option**. Code applies the fusion rules: a measurement beats an estimate, a later statement beats an earlier one, a photo vs. the conversation becomes a **conflict** | `app/pipeline/fill.py` |
| S6 Status | Show/hide conditions, task status, segment completion, signature locks. Code only, as in `checklist.types.ts` | `app/checklist/engine.py` |
| S7 Flags | Rules for asbestos, meter cabinet, less than 5 m to the neighbour, unknown main fuse, access, existing systems, photos announced but never uploaded, bad photo quality | `app/pipeline/flags.py` |
| S8 Requests | Drafts for what the homeowner can supply. Never planner-only items, never bank data | `app/pipeline/requests.py` |

**Statuses:** `filled`, `missing`, `conflict`, `needs_human` (shown as "Needs you"), `not_applicable`, `hidden`. "Not applicable" counts as done for a required task, as `checklist.types.ts` allows.

---

## Project layout

```
app/
  main.py                FastAPI: engineer API, homeowner portal API, static UI
  config.py, db.py       settings from .env, ClickHouse storage
  checklist/             contract (model.py), compiler, status engine
  pipeline/              S0–S8 and the run orchestrator (run.py)
  gemini/client.py       structured JSON calls, cache, retries, fallback (+ dry run for tests only)
  static/                engineer UI (index.html, app.js, styles.css) and portal.html
tests/                   unit tests and a dry-run end-to-end API test against ClickHouse
start.ps1 / start.bat    one-step start
checklist.types.ts, checklist.example.en.json, transcript-*.json, CONTEXT.md   challenge material
site/                    static "Checklist Anatomy" explainer (python site/build.py)
```

## Tests

```powershell
.\.venv\Scripts\python -m pytest -q
```
The tests load `.env` for ClickHouse credentials, run without Gemini (`GEMINI_MOCK=true`, which the app refuses outside pytest; throwaway `DATA_DIR`), isolate tables with a random `CLICKHOUSE_TABLE_PREFIX`, and drop all temporary test tables automatically on teardown. They cover:
- the template contract, including its enums being checked against `checklist.types.ts`;
- conditions, completion and signature locks;
- the fusion rules;
- a full API flow against ClickHouse: create visit → run → edit → sign/lock → homeowner portal answer and photo → re-run → export.

---

## Known limitations

- **Model IDs change.** If a model is renamed or retired, update `.env`. Failing calls fall back to `MODEL_FALLBACK`.
- **Uploads:** photos (JPEG, PNG, WebP), Reonic transcript JSON and voice memos. No PDFs, videos or HEIC yet.
- **Voice memos:** at most 30 minutes per file are transcribed with speakers (the model silently drops the rest; the app warns when a memo reaches that length). Telling apart three or more speakers is experimental.
- **Only `h360Offer` has a sample template.** Other types need your own template JSON.
- **The homeowner portal runs on your computer.** The homeowner can only open the link if they can reach this machine (same network, or a tunnel; set `PUBLIC_BASE_URL`). Sending the link by SMS or email isn't built: copy the link.
- **No login.** The app is meant for local use. Don't expose it to the internet as it is.
- **Signatures are typed names**, not drawn signatures.
## Data and privacy

- Uploaded photos and transcripts stay in `data/`, which git ignores; structured visit state, checklist runs, and model caches are stored in your configured ClickHouse database.
- Photo location data (EXIF) is stripped on upload.
- Bank details (the power of attorney) are never requested and never sent to a model.
- Gemini receives the transcript text and the photos. Use a paid Gemini API key for real customer data, and check Google's data-use terms first.
- `.env` holds your Gemini API key and ClickHouse credentials and is never committed.
