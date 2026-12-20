# API contract changelog

Every change to an endpoint, field or enum is listed here, newest first.
**Breaking** marks changes that need frontend changes.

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
