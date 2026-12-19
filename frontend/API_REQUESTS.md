# CaseMind Frontend — API Requests

Requests for new endpoints or fields not yet present in `docs/api/openapi.json` (currently v0.5.0).

## Format

- **Screen / Phase:** Where the data is needed
- **Data needed:** Plain description of the endpoint or field
- **Example JSON shape:** Proposed request/response structure

---

## Phase F1 (No blocking gaps)

All Phase F1 screens (`/` Cases list, New Case modal, `/cases/[id]` stub, and `ConsoleShell` health indicator) are fully supported by `docs/api/openapi.json` v0.5.0 (`GET /cases`, `POST /cases`, `GET /cases/{case_id}`, `GET /health`, `GET /system/status`).

*(Upcoming Phase F5 screens — Report, Ask, and Demo Snapshot — will be logged here if their endpoints are not yet in `docs/api/` when we reach F5.)*
