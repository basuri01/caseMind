# CaseMind AI

CaseMind is an AI investigation co-pilot for Indian police. An investigating officer uploads the evidence of a
case: FIRs, witness statements, inspection reports, photos, call recordings and CCTV clips, in Hindi and English.
Google Gemini agents read every file and extract events, people, vehicles, phones and places, each cited to the
exact page and line or audio/video timestamp. CaseMind builds one timeline and an evidence graph, flags
contradictions, gaps and possible links, re-checks every citation, and drafts a cited report. The officer can also
ask questions and get cited answers. The officer approves or rejects every finding.

> **Investigative assistance only. Findings require officer verification.**
>
> A co-pilot, not an AI detective: CaseMind never identifies people by face and never decides guilt.

## The problem, and why now

A single theft case can have a dozen files in two languages and several formats. The officer has to read and
watch all of them and spot that one witness's 9:10 PM conflicts with another's 9:30 PM, or that a camera
mentioned in a statement was never collected. Missing that costs investigations and court cases.

The volume is growing. Under the Bharatiya Nagarik Suraksha Sanhita (BNSS) 2023:
- **§105** requires searches and seizures to be recorded on audio-video.
- **§176(3)** makes forensic evidence collection mandatory for offences punishable with seven years or more.

Systems such as e-Sakshya and CCTNS capture and store this evidence. Nothing helps the officer reason across it.

## Features (built)

- **Evidence upload with integrity.** Every file gets a SHA-256 hash at upload and is stored read-only.
  "Verify integrity" re-hashes the stored originals and reports ok, modified or missing. Duplicates are rejected.
- **Four extraction agents, Hindi and English:**
  - **Documents** (PDF, text): citations to page and line.
  - **Images:** observable content only.
  - **Audio:** a timestamped transcript in Devanagari, with numbers and times kept as spoken.
  - **Video:** reads the on-screen CCTV clock and describes people by appearance only.
- **Timeline** across all files. It understands Hindi and English time expressions ("सवा दस बजे", "around
  9:10 PM") and marks approximate times. AM/PM comes from context, and a clock offset can be set per file.
  Procedural events, such as signing a statement, are hidden by default.
- **Evidence graph:** files and merged entities (people, vehicles, phones, places) with their relations,
  contradictions and possible links.
- **Contradictions, gaps and possible links.**
  - **Contradictions** cite both sides.
  - **Gaps** are evidence that is mentioned but never uploaded.
  - **Possible links** ("possibly the same vehicle") are inferences for the officer, never automatic merges.
- **Verification.** Document quotes are checked against the source text, and audio quotes against the
  transcript. Media claims behind contradictions and gaps are re-checked with the model. A quote that changes a
  number fails.
- **Officer approve/reject** on every finding, with who and when. Decisions carry over when the analysis is
  re-run.
- **Cited report** in six sections. Claims without a valid citation, or that judge guilt, are dropped. It can be
  downloaded as Markdown, or printed and saved as PDF from the browser (Devanagari-safe).
- **Ask:** questions in Hindi or English, answered with citations. When sources conflict, the answer says so and
  cites both sides. If the evidence doesn't answer the question, CaseMind says so.
- **Demo snapshots:** a fully analysed case can be saved and reloaded in under a second with no AI calls.
  Hashes are checked on load.
- **Audit log** of every upload, file view, decision, clock-offset change, integrity check, export and pipeline
  run.
- **Mock mode** (`MOCK_GEMINI=true`): the whole app runs offline on canned responses, with no API key.

## How it works

```mermaid
flowchart LR
    U["Officer uploads evidence<br/>(SHA-256, stored read-only)"] --> X
    subgraph P["Analysis pipeline"]
        X["Extract, per file<br/>document · image · audio · video"] --> E["Entities<br/>merge across files"]
        E --> T["Timeline<br/>(code, no AI)"]
        T --> C["Correlation<br/>contradictions · gaps · links"]
        C --> V["Verification<br/>re-check citations"]
    end
    V --> F[("Findings + citations")]
    F --> O["Officer approves / rejects"]
    F --> R["Report agent<br/>Markdown · print to PDF"]
    F --> A["Ask agent<br/>cited answers"]
```

| Agent | What it does | Model tier |
|---|---|---|
| Document | Events and entity mentions from FIRs, statements and reports, cited to page and line | standard |
| Image | Observable content and distinct objects in photos | standard |
| Audio | Timestamped transcript, statements, values as spoken plus a normalised form | heavy |
| Video | Vehicle events with on-screen clock times; people by appearance only | heavy |
| Entity | Merges people, vehicles, phones and places across files and languages | standard |
| Timeline | One chronological sequence with clock offsets (code, no model) | none |
| Correlation | Contradictions, gaps and possible links, built from cited events | heavy |
| Verification | Re-checks citations: text and transcripts in code, media with the model | standard, heavy for media |
| Report | Cited case report | heavy |
| Ask | Cited answers to the officer's questions | standard |

Tiers are set in `backend/.env`: `GEMINI_MODEL` (standard) and `GEMINI_MODEL_HEAVY` (heavy). Every model call
goes through one wrapper, `backend/gemini_client.py`. It enforces JSON-schema output with validation and retries,
handles rate limits with backoff and status messages, caches results on disk and counts usage.

### Orchestration with Google ADK

The pipeline can run under either of two orchestrators, chosen with `ORCHESTRATOR` in `backend/.env`. Both run
the same steps in the same order and give identical results; this is checked by a parity test on the full sample
case.

- `python` (default): a thread pool extracts the files, then the other stages run one after another.
- `adk`: Google's Agent Development Kit (`google-adk` 2.17.1) runs the same stage functions.

**What ADK does in CaseMind**
- Each stage is a custom ADK agent (a `BaseAgent` subclass) that calls the existing stage function unchanged.
- The agents are nodes of an ADK `Workflow` graph: the extract agents fan out in parallel, at most
  `GEMINI_CONCURRENCY` at a time. A join node waits for every file, then entities, timeline, correlation and
  verification run in order.
- An ADK `Runner` with an in-memory session runs the graph. The audit log records which orchestrator ran each
  pipeline.

**What ADK does not do in CaseMind**
- It makes no Gemini calls and decides nothing. There are no LLM agents and no tools, and the model does not
  choose the routing: the graph is fixed in code.
- The AI work is done by CaseMind's own agent modules through `gemini_client.py`, in both modes.
- Report and Ask are single requests from their own endpoints, not part of the ADK graph.

In one sentence: Google's Agent Development Kit orchestrates CaseMind's analysis pipeline. Each stage is an ADK
agent in a deterministic ADK workflow graph, and the specialised Gemini agents do the analysis.

## Tech stack

| Part | What |
|---|---|
| Backend | Python 3.14, FastAPI, SQLAlchemy 2 with SQLite, Pydantic 2, pypdf, pytest |
| AI | Google Gemini through the `google-genai` SDK; Google Agent Development Kit (`google-adk`) as the optional orchestrator |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, React Flow (`@xyflow/react`), lucide-react |
| API contract | OpenAPI 3.1 (`docs/api/openapi.json`), frontend types generated with `openapi-typescript` |
| Sample media | ffmpeg through `imageio-ffmpeg`, Gemini text-to-speech for the call recording |

## Quick start (Windows, PowerShell)

These steps were run on Windows 11 in a fresh clone.

### Prerequisites

- Python 3.14 (`python --version`)
- Node.js 25 and npm 11 (`node --version`, `npm --version`)
- Git
- A Gemini API key, only for real mode

### 1. Backend in mock mode (no API key)

```powershell
git clone https://github.com/basuri01/caseMind.git caseMind
cd caseMind\backend
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

The new `backend\.env` already has `MOCK_GEMINI=true` and an empty `GEMINI_API_KEY`.

### 2. Create the sample case

```powershell
.venv\Scripts\python scripts\seed.py
```

This uploads the 7 sample files, runs the full pipeline in mock mode (a few seconds) and prints the case id.
Add `--new` to create another copy.

### 3. Run the API

```powershell
.venv\Scripts\python -m uvicorn main:app --reload --port 8000
```

- http://localhost:8000/health returns `{"ok":true,"mock_gemini":true}`.
- The interactive API docs are at http://localhost:8000/docs.

### 4. Run the frontend

In a second PowerShell window:

```powershell
cd caseMind\frontend
npm install
npm run dev
```

Open http://localhost:3000. The frontend calls the API at `http://localhost:8000` by default. To use another
address, set `NEXT_PUBLIC_API_URL` in `frontend\.env.local`.

### 5. Load the demo snapshot

Snapshots live in `snapshots\` at the repo root and are not in git, so a fresh clone has none. Save the seeded
sample case as the demo snapshot once:

```powershell
cd caseMind\backend
.venv\Scripts\python scripts\snapshot.py export <case id printed by seed.py> market-road-demo
.venv\Scripts\python scripts\snapshot.py list
.venv\Scripts\python scripts\demo_reset.py
```

`demo_reset.py` loads the snapshot as a fresh case and removes earlier demo copies. It makes no Gemini calls and
checks every hash. You can also click **Load demo snapshot** on the cases page. `docs/DEMO_RUNBOOK.md` covers the
live demo.

### 6. Switch to real Gemini

Edit `backend\.env`:

```
MOCK_GEMINI=false
GEMINI_API_KEY=<your key from Google AI Studio>
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_MODEL_HEAVY=gemini-3.8-flash
```

Restart the API. Then check the key and model with one real request:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/system/gemini-check
```

- **Free-tier limits** on our key: `gemini-3.8-flash` allows 5 requests a minute and 20 a day;
  `gemini-3.5-flash-lite` allows 15 a minute and 500 a day.
- **Cost of a run:** a full uncached run of the sample case is about 10 requests (4 of them on the heavy model),
  plus 1 per report and 1 per question.
- **Caching:** responses are cached in `backend\storage\gemini_cache\`, keyed by file hashes, agent, model and
  prompt, so re-running unchanged evidence costs nothing. `?force=true` on a pipeline run bypasses the cache.
- **Throttling:** files are processed `GEMINI_CONCURRENCY` (default 1) at a time.
- **Rate limits** are retried with backoff and shown as "rate limited, retrying".
- **Usage:** `GET /system/status` shows today's requests per model.

To use the ADK orchestrator, set `ORCHESTRATOR=adk` in `backend\.env` and restart the API. `/system/status`
shows the active orchestrator.

## The sample case

`sample_case/` holds a fictional, synthetic case: a motorcycle theft near Market Road, Sector 18, Noida, on
10-12-2026. All names, numbers and places are invented.
- The call recording was generated with text-to-speech.
- The owner's photo and the CCTV clip are edited stock footage.

| File | Content |
|---|---|
| `fir.pdf` | Owner reports his black motorcycle UP16 AB 4521 stolen; parked about 9:00 PM |
| `witness_1_statement_en.txt` | A man in a dark jacket and helmet rode the motorcycle away around 9:10 PM; mentions a petrol pump camera |
| `witness_2_shopkeeper_hi.txt` | (Hindi) The motorcycle was still parked when he closed at 9:30 PM; no camera at his shop |
| `inspection_report.txt` | Broken steering lock, red fabric (Exhibit B), no usable fingerprints, Gupta Electronics CCTV |
| `owner_photo_motorcycle.jpg` | The owner's photo of the motorcycle, with a red cloth on the handlebar |
| `call_recording.mp3` | The owner's helpline call, in Hindi and English |
| `cctv_market_road.mp4` | Gupta Electronics camera, clock 21:42: a dark motorcycle passes (a possible sighting) |

What CaseMind found in a real Gemini run (saved as the demo snapshot):
- **Contradiction:** ridden away around 9:10 PM (witness 1) vs still parked at 9:30 PM (shopkeeper), with both
  quotes cited.
- **Gap:** the petrol pump camera is mentioned by the witness and in the call, but no footage was uploaded.
- **Not gaps:** the Gupta Electronics CCTV and the owner's photo were matched to uploaded files. The shopkeeper's
  camera was excluded because he says there is none.
- **Possible links, for the officer to check:**
  - Exhibit B could be the owner's handlebar cloth.
  - The CCTV motorcycle could be UP16 AB 4521.
  - The CCTV rider could be the man witness 1 describes.

Mock mode returns canned responses, so its numbers differ slightly from a real run.

## Project structure

```
caseMind/
├── backend/             FastAPI app (see backend/README.md)
│   ├── agents/          one module per agent, orchestrator.py, adk_orchestrator.py
│   ├── routers/         API endpoints
│   ├── mock_responses/  canned AI responses for mock mode
│   ├── scripts/         seed, snapshots, demo reset, API contract export
│   ├── tests/           pytest suite (mock mode, temporary database)
│   └── gemini_client.py the only code that talks to Gemini
├── frontend/            Next.js app (cases, evidence, timeline, graph, contradictions, report, Ask)
├── sample_case/         the fictional sample case and the scripts that made its media
├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── DEMO_RUNBOOK.md
│   ├── FRONTEND_SPEC.md
│   ├── TEAM_WORKFLOW.md
│   └── api/             API contract: openapi.json, API_NOTES.md, CHANGELOG.md, examples/
└── snapshots/           saved demo cases (not in git)
```

## Running tests

Backend: 372 tests, always in mock mode with a temporary database. They also check that the API contract in
`docs/api/` is up to date.

```powershell
cd caseMind\backend
.venv\Scripts\python -m pytest -q
```

Frontend: there is no unit test suite. These checks are used instead:

```powershell
cd caseMind\frontend
npm run lint
npx tsc --noEmit
npm run build
```

## Responsible AI

- **No facial recognition.** People in photos and video are described by appearance only, and are never merged
  with a named person.
- **No guilt decisions.** Prompts forbid them. In code, report claims that judge guilt are dropped and such Ask
  answers are replaced with a neutral reply.
- **Neutral language.** Words like "suspect", "accused", "thief" or "चोर" become "person described in the
  source". Possible links always say "possibly".
- **The officer is in control.** Every finding starts as pending review. Inferences are labelled, approval and
  rejection are audited, and nothing is merged or concluded automatically.
- **Citations on everything.** Every finding, report claim and answer points to a file and a location.
  Citations are re-checked, failed ones are marked and their confidence is lowered, and uncited answers are
  flagged.
- **Evidence is never altered.** Originals are read-only and hashed, and the audit log records every action.

## Limitations

- It is a prototype for one machine: SQLite, local file storage, a single server process. There is no login,
  so every decision is recorded as "officer".
- It uses the Gemini Developer API on a free tier, with low daily quotas for the heavy model and occasional 503
  "high demand" errors, which are retried.
- Model output still needs the officer.
  - In the sample run, the video agent described the CCTV motorcycle's white and red front panel as "a red and
    white bag". So the mismatch with the all-black bike in the owner's photo was only partly raised.
  - The audio agent missed one event (the caller reporting the theft), and one quote came back transliterated.
    Verification caught the transliterated quote and marked it failed.
- Scanned PDFs without a text layer can be cited by page only, not by line.
- Evidence is uploaded file by file through CaseMind; there is no import from e-Sakshya or CCTNS.

### Planned production architecture (not built)

- Deployment on Google Cloud: the API and frontend on Cloud Run, evidence in Cloud Storage, the database on
  Cloud SQL for PostgreSQL. The code already reads `DATABASE_URL`; database migrations would be added first.
- Gemini through Vertex AI in an Indian region, so evidence stays in India.
- Officer login with roles, and per-officer audit identity.
- Integration with e-Sakshya and CCTNS for evidence intake.

## Documentation

- [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md): what CaseMind is, core concepts, progress
- [docs/api/](docs/api/): the API contract (OpenAPI, notes, examples, changelog)
- [docs/DEMO_RUNBOOK.md](docs/DEMO_RUNBOOK.md): how to run the live demo
- [docs/FRONTEND_SPEC.md](docs/FRONTEND_SPEC.md): screens and behaviour
- [docs/TEAM_WORKFLOW.md](docs/TEAM_WORKFLOW.md): who owns what, branches and commits
- [backend/README.md](backend/README.md): backend setup, real mode, snapshots, troubleshooting
