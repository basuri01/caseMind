# CaseMind Frontend — API Requests

Requests for endpoints not yet published in `docs/api/openapi.json` (currently **v0.5.0**).
No uncontracted endpoints or fields are called by the frontend; these features await backend Phases 6–7.

---

## 1. Case Report & Markdown Export (Phase F5 / Backend Phase 6)

- **Screen / Phase:** Case Workspace → **Report** tab (`/cases/{case_id}?tab=report`)
- **Data needed:**
  1. Structured report JSON (`GET /cases/{case_id}/report`, plus `POST /cases/{case_id}/report/generate` or `POST /cases/{case_id}/report?force=` if regeneration is separate) containing executive summary, timeline highlights, contradictions, gaps, suggested follow-ups, and cited `finding_id` / `CitationOut` references so every claim is clickable into `TraceabilityPanel` and `FileViewerDrawer`.
  2. Downloadable Markdown export (`GET /cases/{case_id}/report/markdown` or `?format=markdown` with `Content-Disposition: attachment; filename="case_<id>_report.md"`).
- **Example JSON shape:**
```json
{
  "case_id": "00000000000000000000000000000007",
  "generated_at": "2026-12-20T03:00:00Z",
  "summary": "Investigative summary text...",
  "sections": [
    {
      "id": "contradictions",
      "title": "Key Contradictions",
      "items": [
        {
          "text": "Witness 1 places departure at ~9:10 PM whereas shopkeeper states motorcycle was parked at 9:30 PM.",
          "finding_ids": ["000000000000000000000000000000df"],
          "citations": [
            { "file_id": "...", "filename": "witness_1_statement_en.txt", "location": "p1 L14-15" }
          ]
        }
      ]
    }
  ],
  "follow_ups": [
    {
      "text": "Obtain petrol pump CCTV footage referenced by Witness 1 and Caller.",
      "finding_ids": ["000000000000000000000000000000e0"]
    }
  ]
}
```

---

## 2. Ask CaseMind Q&A (Phase F5 / Backend Phase 6)

- **Screen / Phase:** Case Workspace → **Ask** tab (`/cases/{case_id}?tab=ask`)
- **Data needed:**
  - `POST /cases/{case_id}/ask` taking an officer's question (and optional conversation history) and returning a grounded answer, cited `finding_id`s / `CitationOut` chips, and a boolean `uncited` (or `grounded`) flag so the UI can show a prominent warning whenever an answer lacks source citations.
- **Example JSON shape:**
```json
// Request
{
  "question": "What time did the shopkeeper close the store?"
}

// Response
{
  "answer": "Ramesh Kumar Sharma stated he closed Sharma General Store at 9:30 PM (AM/PM inferred from 'रात').",
  "uncited": false,
  "finding_ids": ["00000000000000000000000000000042"],
  "citations": [
    {
      "file_id": "0000000000000000000000000000000a",
      "filename": "witness_2_shopkeeper_hi.txt",
      "location": "p1 L11-12",
      "quoted_snippet": "मैंने अपनी दुकान रात 9:30 बजे बंद की।"
    }
  ]
}
```

---

## 3. Demo Snapshot Load (Phase F5 / Backend Phase 7)

- **Screen / Phase:** Cases List (`/`) — `"Load demo snapshot"` button (`FRONTEND_SPEC.md` §3.1)
- **Data needed:**
  - Endpoint to restore/load a pre-recorded demo snapshot case into the active database (`POST /system/demo-snapshot/load` or `POST /snapshots/load`), returning the loaded `CaseOut` so `/` can refresh and highlight the restored case.
- **Example JSON shape:**
```json
// POST /system/demo-snapshot/load -> 200 / 201
{
  "case": {
    "id": "00000000000000000000000000000007",
    "title": "Sample: Motorcycle theft, Market Road, Noida",
    "incident_date": "2026-12-10",
    "timezone": "Asia/Kolkata",
    "created_at": "2026-12-19T18:46:42.179713Z",
    "file_count": 7,
    "finding_count": 72,
    "pipeline_status": "done"
  }
}
```
