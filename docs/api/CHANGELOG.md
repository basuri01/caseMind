# API contract changelog

Every change to an endpoint, field or enum is listed here, newest first.
**Breaking** marks changes that need frontend changes.

## 2026-12-20: Google ADK orchestrator (API version 0.8.0)

No breaking changes. One field was added and one field now has a fixed set of values.

- `GET /system/status`:
  - `orchestrator` is now typed as the enum `"python" | "adk"` (it was a free string with the same values). It is
    the orchestrator that actually runs. If `ORCHESTRATOR=adk` but Google ADK cannot be loaded, it is `python`.
  - **New field** `orchestrator_detail` (string): one line saying what the active orchestrator is, or why `adk`
    fell back to `python`. Safe to show as-is (for example in a footer or a "system" panel).
- Pipeline results, statuses, messages and every other endpoint are unchanged. Both orchestrators give
  identical findings, citations and statuses.
- The `pipeline_complete` audit entry's `details` now includes `"orchestrator"` (`python` or `adk`). `details`
  was always a free-form object.

## 2026-12-20: Demo snapshots, Ask conflicts, error handling (API version 0.7.0)

No breaking changes: every field and endpoint from 0.6.0 is unchanged, and all new fields are additions.
Four error responses changed from an unclear or missing error to a specific one (listed under "Behaviour").

### For the frontend: everything new since 0.5.0

| Screen | What to use |
|---|---|
| Cases list | **Load demo snapshot:** `POST /snapshots/load` (empty body = the demo snapshot; `{"reset": true}` replaces earlier demo copies) returns `{case: CaseOut, ...}`; refresh the list and highlight `case.id`. `GET /snapshots` lists the saved ones (`is_default` marks the demo snapshot). |
| Report tab | `POST /cases/{id}/report` (generate, about 30–90 s in real mode), `GET /cases/{id}/report` (latest), `GET /cases/{id}/report/markdown` (download, UTF-8, attachment). Claim citations now carry every `CitationOut` field, so reuse the citation chip and "Open source". |
| Ask tab | `POST /cases/{id}/ask` and `GET /cases/{id}/ask` (history). Show a warning, not a fact, when `uncited` is true; `finding_ids` open the traceability panel; show `conflicts[]` and `warnings[]` prominently; `answerable: "no"` is an honest "not in the evidence" state. |
| Evidence tab / viewer | Upload of an empty file → 400 `empty_file`. A stored original that went missing → 410 `file_missing` from `.../content`. |
| Pipeline status | New failure texts (safe to show): Gemini unreachable or out of quota ("not attempted ... Check the internet connection"), original missing or changed since upload, corrupt PDF, "Interrupted: the server stopped during this run". No case stays `running` after a server restart. |

### Changes in 0.7.0

- **New endpoints:** `GET /snapshots`, `POST /snapshots/load` (201).
- **New schemas:** `SnapshotOut`, `SnapshotLoadIn`, `SnapshotLoadOut`, `AskConflict`.
- **New fields:**
  - `AskOut`: `uncited` (bool), `finding_ids` (list), `conflicts` (list of `{finding_id, text, both_sides_cited}`).
    Answers stored before 0.7.0 get these filled in when read.
  - `ClaimCitation` (report and Ask citations) now extends `CitationOut`: it gains `id` (= `citation_id`, or a
    stable 32-hex id for a direct quote) and `claim`. `finding_id` and `citation_id` are unchanged.
- **New error codes:** `empty_file` (400), `file_missing` (410), `snapshot_invalid` (409).
- **Behaviour:**
  - Uploading a 0-byte file is now rejected with 400 `empty_file` (it was accepted and failed later in the
    analysis).
  - `GET .../files/{file_id}/content` for a missing original returns 410 `file_missing` (it was a 500).
  - `POST .../findings/{finding_id}/verify?media=true` returns 502 `upstream_error` and changes nothing when the
    media re-check fails (it returned 200 with the finding unchanged, which looked like success).
  - Report, Ask and verify retry Gemini at most twice, so a Gemini outage gives a 502 quickly. In
    `upstream_error` details, `kind` is `unavailable` when 5xx or network errors persisted (it was `api`).
  - Ask answers: when sources conflict on what was asked, the answer says so and cites every side (prompt
    `ask-v2`); citations are one per place; internal source tags such as `[D3 p1 L12]` are removed from the
    answer text.
  - Contradiction, gap and link texts: more internal-id forms are removed (e.g. "In E7, ...").
- **New examples:** `snapshots_list`, `snapshot_load`, `error_404_snapshot`, `error_400_empty_file`,
  `error_410_file_missing`. `ask_answer_en` now shows a conflict the canned answer cited on one side only
  (`both_sides_cited: false`, with the added citation and warning).

## 2026-12-20: Report and Ask (API version 0.6.0)

No breaking changes; everything is additive.

- **New endpoints:**
  - `POST /cases/{case_id}/report?force=` (201) generates a cited report.
  - `GET /cases/{case_id}/report` returns the latest report.
  - `GET /cases/{case_id}/report/markdown` downloads it as Markdown (audited as an export).
  - `POST /cases/{case_id}/ask` answers a question; `GET /cases/{case_id}/ask` returns the history.
- **New schemas:** `ReportOut`, `ReportSection`, `ReportClaim`, `ClaimCitation`, `DroppedClaim`,
  `ReportFile`, `AskIn`, `AskOut`.
- **New error code:** `not_ready` (409): report or Ask on a case that has not been analysed.
- **Behaviour:** contradiction, gap and link texts no longer contain the agent's internal ids (such as
  "(E7)"). This takes effect after the next pipeline run, and the fields are unchanged.
- **New examples:**
  - `report_generate`, `report`, `report_markdown.md`
  - `ask_answer_en`, `ask_answer_hi`, `ask_not_answerable`, `ask_history`
  - `error_404_no_report`, `error_409_not_ready`

## 2026-12-20: Initial contract (API version 0.5.0)

This is the first published contract: `openapi.json`, `API_NOTES.md` and `examples/`. Build against it.

**Endpoints**

| Area | Endpoints |
|---|---|
| Cases | `GET /cases`, `POST /cases`, `GET /cases/{case_id}`, `PATCH /cases/{case_id}`, `GET /cases/{case_id}/audit` |
| Evidence | `GET/POST /cases/{case_id}/files`, `GET /cases/{case_id}/files/{file_id}`, `GET .../content` (Range), `GET .../text`, `GET .../transcript`, `PATCH .../clock-offset`, `POST /cases/{case_id}/verify-integrity` |
| Pipeline | `POST /cases/{case_id}/pipeline/run?force=`, `GET /cases/{case_id}/pipeline/status` |
| Findings | `GET /cases/{case_id}/findings`, `GET .../findings/{finding_id}`, `POST .../decision`, `POST .../verify` |
| Analysis | `GET /cases/{case_id}/timeline`, `GET /cases/{case_id}/correlation`, `GET /cases/{case_id}/graph`, `GET /cases/{case_id}/entities` |
| System | `GET /health`, `GET /system/status`, `POST /system/gemini-check` |

**Changes from the pre-contract backend.** These are listed for the record; no frontend existed yet.

- **Breaking:** the error body is now `{"error": {status, code, message, details}}` for every error. It used
  to be FastAPI's `{"detail": ...}`.
- **New endpoints:**
  - `GET /cases/{case_id}/correlation` (contradictions, gaps and links with typed fields)
  - `GET /cases/{case_id}/graph`
- **Typed responses:**
  - `GET /cases/{case_id}/timeline` is now typed and adds `locator`, `certainty` and `entity_ids` per event.
  - `GET .../text` and `GET .../transcript` are now typed. Transcript segments add `start_seconds` and
    `end_seconds`.
- **New fields:**

  | Where | New fields |
  |---|---|
  | Cases | `pipeline_status` |
  | Pipeline status | overall `status` |
  | Findings | `certainty`, `decision` (who/when/note), `polarity`, `procedural` |
  | Citations | `locator` (parsed location), `claim` |

- **Enum fields:** `type`, `processing_status`, `finding_type`, `kind`, `verification_status`,
  `officer_decision` and the stage fields are now enums in the schema; they were plain strings.
- **File streaming:** `GET .../content` supports HTTP Range (206) and `?download=true`, and audits once per
  opening rather than on every request.
- **CORS:** exposes `Content-Range`, `Accept-Ranges`, `Content-Length` and `Content-Disposition`.
- **Seed command:** `python scripts/seed.py` creates the sample case in mock mode.
