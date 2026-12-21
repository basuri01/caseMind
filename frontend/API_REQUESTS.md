# CaseMind Frontend — API Requests

Status of frontend contract requests against `docs/api/openapi.json` (**v0.8.0**).

---

## Fulfilled by Backend Contract v0.6.0 – v0.8.0

All Phase F5 requirements logged during F5a have been fulfilled and integrated:

1. **Case Report & Markdown Export** — **Fulfilled in v0.6.0 / v0.7.0**
   - `POST /cases/{case_id}/report?force=` (`201 ReportOut`)
   - `GET /cases/{case_id}/report` (`ReportOut`)
   - `GET /cases/{case_id}/report/markdown` (UTF-8 `.md` attachment)
   - `ClaimCitation` includes full `CitationOut` fields plus `finding_id` & `citation_id`.
2. **Ask CaseMind Q&A** — **Fulfilled in v0.6.0 / v0.7.0**
   - `POST /cases/{case_id}/ask` (`AskIn` → `AskOut`)
   - `GET /cases/{case_id}/ask` (`AskOut[]` history)
   - Includes `answerable`, `cited`, `uncited`, `warnings[]`, `conflicts[]` (`AskConflict`), `finding_ids[]`, and `citations[]`.
3. **Demo Snapshot Load** — **Fulfilled in v0.7.0**
   - `GET /snapshots` (`SnapshotOut[]`)
   - `POST /snapshots/load` (`SnapshotLoadIn` → `201 SnapshotLoadOut` with `reset` option and `integrity` report)

---

## Open Requests

None — all screens in `docs/FRONTEND_SPEC.md` (F1–F5) are covered by `docs/api/openapi.json` v0.8.0.
