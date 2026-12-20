# CaseMind AI: Project Overview

*Team EXO · Last updated: 19 Dec 2026 · Backend status: Phase 6 complete; Phase 7 next*

---

## 1. What CaseMind is

An **AI investigation co-pilot for Indian police**.

An investigating officer uploads all the evidence of one case: CCTV clips, call recordings, photos,
the FIR, witness statements and forensic or inspection reports, in Hindi and English. CaseMind:

1. **Reads every file** with Google Gemini (documents, images, audio, video).
2. **Extracts events, people, vehicles, phones and places**, each with a citation to the exact source
   (page and line, or audio/video timestamp).
3. **Builds one timeline** across all files and an **evidence connection graph**.
4. **Flags contradictions** (e.g., two witnesses giving incompatible times) and **gaps**
   (evidence that is mentioned but was never collected).
5. **Drafts a cited report**, and answers questions about the case with cited answers.

**The officer stays in control.** Every finding shows where it came from and is approved or rejected
by the officer. CaseMind never identifies people by face, never decides guilt, and never labels
anyone a "suspect".

Pitch line: *"A co-pilot, not an AI detective."*

**Why now:** under BNSS 2023, §105 requires searches and seizures to be audio-video recorded and
§176(3) makes forensic evidence collection mandatory for offences punishable with 7+ years, so video
evidence per case keeps growing. e-Sakshya and CCTNS capture and store evidence; nothing helps the
officer reason across it.

---

## 2. Architecture

```
┌──────────────────────┐      REST (JSON)      ┌────────────────────────────────────┐
│ frontend/  (Next.js)  │  ───────────────────▶ │ backend/  (FastAPI, Python)         │
│ case list, evidence,  │  NEXT_PUBLIC_API_URL  │  routers → orchestrator → agents    │
│ timeline, graph,      │  default :8000        │  SQLite via SQLAlchemy              │
│ contradictions,       │                       │  storage/ (originals, processed,    │
│ report, Ask           │                       │           gemini_cache)             │
└──────────────────────┘                       └──────────────┬─────────────────────┘
                                                              │ google-genai SDK
                                                              ▼
                                                     Google Gemini API
```

### Tech stack

| Part | Choice |
|---|---|
| Backend | Python 3.14, FastAPI, SQLAlchemy 2.0, SQLite (`DATABASE_URL`, Postgres-ready), pytest |
| AI | Google Gemini via the official `google-genai` SDK |
| Frontend | Next.js (App Router) + TypeScript + Tailwind CSS + React Flow (`@xyflow/react`) |
| Media tools | ffmpeg (bundled through `imageio-ffmpeg` in the backend venv) |

### The agents (backend)

| Agent | Job | Model tier |
|---|---|---|
| Orchestrator | Runs the pipeline per case; tracks status per file and per stage | — |
| Document | FIRs, statements, reports (PDF/text), with page and line citations | standard |
| Image | Photos: observable content and distinct objects | standard |
| Audio | Timestamped Hindi/English transcript (Devanagari), statements; keeps values *as spoken* plus a normalised form | heavy |
| Video | Events with media timestamps, reads on-screen CCTV clocks, people by appearance only | heavy |
| Entity | Merges people, vehicles, phones and places across files and languages | standard |
| Timeline | One chronological sequence with per-file clock offsets *(Phase 4)* | — |
| Correlation | Contradictions, gaps, possible links *(Phase 4)* | heavy |
| Verification | Re-checks every citation before it's shown *(Phase 4)* | standard / heavy for media |
| Report | Cited case report *(Phase 6)* | heavy |
| Ask | Q&A over the case with cited answers *(Phase 6)* | standard |

**Model tiers** (set in `backend/.env`): `GEMINI_MODEL` = `gemini-3.5-flash-lite` (standard),
`GEMINI_MODEL_HEAVY` = `gemini-3.8-flash` (heavy). On the free tier, 3.8 Flash allows about 20 requests
a day, so a **disk cache** avoids repeat calls, and **mock mode** (`MOCK_GEMINI=true`) runs the whole
app with canned responses and no API key.

---

## 3. Core concepts (read before building any screen)

### Finding
Everything the AI produces is a **Finding**:

| Field | Meaning |
|---|---|
| `finding_type` | `event` · `entity` · `contradiction` · `gap` (plus possible-link inferences from Phase 4) |
| `kind` | `observation` (stated in the source) or `inference` (deduced) |
| certainty → `confidence` | `direct` 0.95 · `paraphrase` 0.75 · `inferred` 0.5 · failed citation 0.25 |
| `verification_status` | `verified` · `unverified` · `failed` (worst of its citations) |
| `officer_decision` | `pending` · `approved` · `rejected` (every change is audited) |

### Citation (`FindingCitation`)
A finding can have **several citations** (a contradiction cites at least two sources). Each citation has
`file_id`, `location` (page/line, or media timestamp), `quoted_snippet` and its own `verification_status`.

### Traceability = the core feature
For every finding, the UI must be able to show: source file, exact location, the quoted snippet,
observation vs inference, certainty/confidence, verification status, and Approve/Reject.

### Evidence integrity
Every upload is SHA-256 hashed. Originals are stored read-only and never modified. "Verify integrity"
re-hashes stored files and reports `ok` / `modified` / `missing`. Duplicate uploads are rejected (409).
This matches the BSA 2023 §63(4) requirement that electronic-evidence certificates disclose hash values.

### Safety rules built into the backend
- People seen in photos or video are described **by appearance only**; nothing seen in media is ever
  auto-merged with a named person.
- Model labels like "suspect" are replaced with "person described in the source".
- Possible links (e.g., "possibly the same vehicle") are **inference findings for the officer**, never
  automatic merges.
- A quoted snippet that differs from the source in **any number** fails verification.

---

## 4. Backend progress

| Phase | Scope | Status |
|---|---|---|
| 1 | Database models, upload + SHA-256, read-only originals, integrity check, audit log, Gemini wrapper (retries, rate-limit handling), mock mode, `/system/status`, `/system/gemini-check` | ✅ Done |
| 2 | Document, image and entity agents; orchestrator; snippet checker; certainty rules; relation predicates (`phone_of`, `owner_of`, `located_at`, `seen_at`, `possession_of`, `works_at`, `related_to`) | ✅ Done |
| 3 | Audio and video agents; video sampled at 5 fps, high resolution | ✅ Done |
| 4 | Time parser (Hindi + English), timeline, correlation, verification | ✅ Done|
| 5 | **Frontend-ready API**: published contract, example JSON, demo-data seed command, file streaming | ✅ Done |
| 6 | Report agent, export, Ask agent | ✅ Done |
| 7 | Demo snapshots (save/load a perfect run), error handling, end-to-end test | ✅ Done |
| 8 | Google ADK orchestrator (switchable with the plain Python one) | Next |

Frontend phases are in `docs/FRONTEND_SPEC.md`.

---

## 5. The sample case (in `sample_case/`)

**Motorcycle theft near Market Road, Sector 18, Noida.** Incident date 10-12-2026. A fictional,
synthetic case used for development and the demo.

| File | What it is |
|---|---|
| FIR (`fir.pdf` / `fir.txt`) | Owner Rahul Verma; black Hero Splendor Plus, UP16 AB 4521; phone +91 98756 43210; parked about 9:00 PM, back about 10:15 PM; mentions a photo given to police |
| Witness 1 (English) | Amit Sharma: a man in a dark jacket wearing a helmet rode the black motorcycle away at **around 9:10 PM**; mentions a petrol pump camera |
| Witness 2 (Hindi) | Shopkeeper Ramesh Kumar Sharma, Sharma General Store: closed at **9:30 PM**, motorcycle **still parked**, didn't see anyone take it; there is no camera at his shop |
| Inspection report | Broken steering lock; Exhibit B red fabric on the shutter railing about 1 m high; no usable fingerprints; Gupta Electronics CCTV listed |
| `call_recording.mp3` | Owner's call to the helpline (Hindi/English, generated with text-to-speech) |
| `cctv_market_road.mp4` | "CAM 02 GUPTA ELECTRONICS", clock 21:42:02 to 21:42:17; a dark motorcycle with a helmeted rider in a dark jacket passes about 21:42:05; it has a white/red front panel |
| `owner_photo_motorcycle.jpg` | Owner's photo of the black motorcycle before the theft; red cloth tied to the handlebar |

**What CaseMind should surface** (used only to *check* results; never put into AI prompts):
- **Contradiction:** ridden away around 9:10 PM (witness 1) vs still parked at 9:30 PM (shopkeeper).
- **Possible sighting:** CCTV dark motorcycle at about 21:42, flagged as a possible mismatch
  (white/red front panel vs the all-black owner photo).
- **Possible link:** Exhibit B red fabric may be the owner's handlebar cloth.
- **Gap:** petrol pump camera mentioned but never uploaded.
- **Not gaps:** Gupta Electronics CCTV (uploaded) and the shopkeeper's camera (doesn't exist).

The demo opens with the 9:10 vs 9:30 contradiction, then shows the CCTV as a cautious "possible
sighting", which demonstrates that the AI does not jump to conclusions.

---

## 6. Repository layout

```
caseMind/
├── backend/            FastAPI app, agents, tests        (backend owner)
├── frontend/           Next.js app                       (frontend owner)
├── sample_case/        mock case files and media scripts (backend owner)
├── docs/
│   ├── PROJECT_OVERVIEW.md   this file
│   ├── TEAM_WORKFLOW.md      who owns what, branches, commits
│   ├── FRONTEND_SPEC.md      screens and behaviour
│   └── api/                  API contract (backend publishes, frontend reads)
│       ├── openapi.json
│       ├── API_NOTES.md
│       ├── CHANGELOG.md
│       └── examples/*.json
└── README.md
```
