# CaseMind AI: Frontend Specification

Read `PROJECT_OVERVIEW.md` first (especially section 3, Core concepts).
The **API contract in `docs/api/` is the source of truth** for endpoints and field names. This spec
describes screens and behaviour; where it names data, use the real field names from `docs/api/`.

---

## 1. Principles

1. **Traceability everywhere.** Any finding on any screen opens its traceability panel (section 5).
2. **The officer decides.** Approve/Reject is always visible on findings; the AI never "concludes".
3. **Honest states.** Show `unverified` / `failed` / `pending` clearly. Never hide errors.
4. **Neutral language.** Never show "suspect", "culprit", "guilty". People from photos or video are
   described by appearance only.
5. **Demo-proof.** Every screen must work with the seeded sample case in mock mode, and look good at
   1366×768 and on a projector.

**Disclaimer banner on every case page:**
"Investigative assistance only. Findings require officer verification."

---

## 2. Visual style

| Token | Value |
|---|---|
| Background | `#F6F3EE` (warm off-white) |
| Text | `#16161C` |
| Accent | `#C8201E` (red), for primary actions, contradiction edges, alerts |
| Muted text | `#6B6B73` |
| Borders | `#E2DDD5` |
| Cards | white, 1 px border, 8–12 px radius, subtle shadow |
| Status colours | verified: green · unverified: amber · failed: red · pending: grey |

Clean, professional, readable; no gradients or playful elements. It's a tool for officers.
Body text 14–16 px. Hindi (Devanagari) must render correctly: use a font stack that includes
a Devanagari font (e.g., Noto Sans Devanagari via `next/font`).

---

## 3. Screens

### 3.1 Cases list (`/`)
- Table/cards of cases: title, incident date, number of files, pipeline status, created date.
- "New case" form: title, incident date, timezone (default `Asia/Kolkata`).
- Later (backend Phase 7): "Load demo snapshot" button.

### 3.2 Case workspace (`/cases/[id]`)
Header: case title, incident date, overall pipeline status, **Run analysis** button (with a
"force re-run" option in a menu), disclaimer banner. Tabs:

#### Evidence tab
- Upload (drag and drop, multiple files). Show the server's errors in plain words:
  duplicate (409), unsupported type (415), too large (413).
- List of files: name, type icon, size, uploaded at, **SHA-256** (shortened, copyable),
  processing status, per-file clock offset input (seconds, used for timeline correction).
- **Verify integrity** button → each file shows `ok` / `modified` / `missing`.
- While the pipeline runs: **poll status every 2 s**; show per-file and per-stage progress, including
  messages like "rate limited, retrying". Stop polling when done or failed.
- Clicking a file opens a **viewer**: PDF/text (highlight the cited lines when opened from a
  citation), image, audio player, video player that can jump to a timestamp.

#### Timeline tab
- Vertical chronological list of events across all files.
- Each event: time (show approximate times as "≈ 9:10 PM"; show when AM/PM was inferred), short text,
  source file chip, certainty badge, verification badge, decision state.
- Separate "Untimed events" section. Toggle "Show procedural events" (hidden by default).
- Filter by source file and by person/vehicle entity.
- Click → traceability panel.

#### Graph tab (React Flow)
- **Evidence nodes** (files) in one style; **entity nodes** (person, vehicle, phone, place, object) in
  another, with a type icon.
- Edges: entity ↔ evidence (mentioned in), entity ↔ entity (relation predicate as label).
- **Contradiction edges in red**; **possible links** dashed.
- Click a node → side panel with its mentions and findings. Layout must be readable for the sample
  case (about 20 entities, 7 files) without manual dragging.

#### Contradictions & Gaps tab
- **Contradiction cards**: the two (or more) conflicting sources **side by side**, each with its quoted
  snippet, location and a link to open the source at that spot; a one-line summary of the conflict;
  confidence; verification; Approve/Reject.
- **Possible links** (e.g., "possibly the same vehicle"): an inference badge, the evidence for and
  against, Approve/Reject.
- **Gaps**: what evidence is referenced, where it's mentioned, and that it hasn't been uploaded.

#### Report tab (backend Phase 6)
- The generated report: summary, timeline, contradictions, gaps, suggested follow-ups; every claim
  shows its citation and can be clicked.
- **Download Markdown** (from the API) and **Print / Save as PDF** via a print-friendly view
  (print CSS; Devanagari must print correctly).

#### Ask tab (backend Phase 6)
- Chat-style questions about the case. Answers show their cited findings/citations as clickable chips.
- If the backend flags an answer as uncited, show a warning instead of presenting it as fact.

---

## 4. Shared components

`DisclaimerBanner` · `StatusBadge` (verified / unverified / failed / pending) · `CertaintyBadge`
(direct / paraphrase / inferred) · `KindBadge` (observation / inference) · `DecisionButtons`
(Approve / Reject, optimistic UI with rollback on error) · `SourceChip` (file + location) ·
`HashDisplay` · `TraceabilityPanel` · `ErrorBox` · `EmptyState` · `Spinner`.

## 5. Traceability panel (most important component)

A right-side drawer that opens from any finding and shows:
1. The finding text, `finding_type`, kind (observation/inference), certainty and confidence.
2. **Each citation**: file name, location (page/line or timestamp), quoted snippet (Devanagari intact),
   its verification status, and **Open source** (opens the viewer at that spot).
3. Verification status overall, with the reason when it failed.
4. **Approve / Reject**, with the current decision and who/when if the API provides it.

---

## 6. Frontend phases

Stop after each phase, test, then commit (by a human).

| Phase | Scope | Needs from backend |
|---|---|---|
| F1 | Next.js app in `frontend/`, design tokens, shared components, API client with a **fixtures mode** (reads `docs/api/examples/`), cases list + new case | `docs/api/` published (backend Phase 5) |
| F2 | Case workspace shell, Evidence tab (upload, polling, hash, integrity, clock offset), file viewer | file streaming endpoint |
| F3 | Timeline tab, TraceabilityPanel, Approve/Reject | timeline + findings + decision endpoints |
| F4 | Graph tab, Contradictions & Gaps tab | graph + correlation endpoints (Phase 4/5) |
| F5 | Report tab with print view, Ask tab, demo snapshot button, polish, full demo run-through | backend Phases 6–7 |

**Until an endpoint exists, build against `docs/api/examples/` in fixtures mode**
(`NEXT_PUBLIC_USE_FIXTURES=true`), then switch to the live API. Never hard-code sample-case data in components.

## 7. Quality bar

- `npm run build` and `npm run lint` pass with no errors; TypeScript strict mode.
- Types for API data come from `docs/api/openapi.json` (e.g., generated with `openapi-typescript`),
  not hand-written guesses.
- Every screen handles: loading, empty, error, and partial results (some files failed).
- Keyboard accessible; visible focus; sensible ARIA labels on icons and buttons.
