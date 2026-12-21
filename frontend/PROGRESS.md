# CaseMind Frontend — Build Progress

## Phase F1 — App Shell, Design Tokens, API Client & Cases List
**Status:** Complete & committed

## Phase F2 — Case Workspace Shell, Evidence Tab & File Viewer
**Status:** Complete & committed

## Phase F3 — Timeline Tab, TraceabilityPanel, Officer Decisions & Case Metadata Edit
**Status:** Complete & committed

## Phase F4 — Graph Tab (React Flow) & Contradictions & Gaps Tab
**Status:** Complete & committed

## Phase F5a — v0.5.0 Polish Pass (Audit Log, System Status, Print View & API Requests)
**Status:** Complete & committed

## Phase F5b — Report Tab, Ask Tab, Load Demo Snapshot & v0.8.0 Polish
**Status:** Code complete; `tsc --noEmit`, `npm run lint`, `npm run build`, and production HTTP route smoke test verified

### Done
- Re-exported `v0.8.0` schemas in `frontend/lib/api-types.ts` (`ClaimCitation`, `ReportFile`, `ReportClaim`, `ReportSection`, `DroppedClaim`, `ReportOut`, `AskIn`, `AskOut`, `AskConflict`, `SnapshotOut`, `SnapshotLoadIn`, `SnapshotLoadOut`) and verified compatibility of F1–F5a against regenerated `frontend/lib/types.generated.ts`.
- Extended `frontend/lib/api.ts` with `getReport`, `generateReport`, `getReportMarkdownUrl`, `getAskHistory`, `askQuestion`, `listSnapshots`, and `loadSnapshot`, and added `frontend/app/api/fixtures/report-markdown/route.ts` (strictly gated on `NEXT_PUBLIC_USE_FIXTURES === "true"`, returning `404` otherwise).
- Wired `docs/api/examples/` (`report.json`, `report_generate.json`, `report_markdown.md`, `ask_history.json`, `ask_answer_en.json`, `ask_answer_hi.json`, `ask_not_answerable.json`, `snapshots_list.json`, `snapshot_load.json`, `error_404_no_report.json`, `error_409_not_ready.json`) into `frontend/lib/fixtures.ts`, tracking snapshot-loaded cases in memory (including `reset: true` cleanup and `case_audit` recording).
- Built **Report Tab** (`frontend/components/report/ReportTab.tsx`): renders the 6 structured sections (`Summary`, `Verified Timeline`, `Key Observations`, `Contradictions`, `Evidence Gaps`, `Possible Links`), clickable `finding_ids` (`TraceabilityPanel`) and `ClaimCitation` cards (`TraceabilityPanel` / `FileViewerDrawer`), collapsible `Evidence files analysed` and `Uncited claims dropped`, `Generate / Refresh report` (`POST /cases/{id}/report`), `Download Markdown` (UTF-8 Devanagari-safe), and `Print / Save PDF` (`@media print` `#FFFFFF`/`#111111` with `Noto Sans Devanagari` and persistent `DisclaimerBanner`, hiding interactive bars via `.no-print`).
- Built **Ask CaseMind Tab** (`frontend/components/ask/AskTab.tsx`): renders persistent per-case Q&A history (`GET /cases/{id}/ask`) and composer (`POST /cases/{id}/ask`) with 4 neutral starter question pills (populating and focusing the textarea), IME-safe Enter submit, disabled in-flight Send button, smooth scroll to the newest answer card, prominent `uncited` warning banner, `warnings[]` and `conflicts[]` callouts, `answerable` status pills (`yes` / `partly` / `no`), and clickable citations (`TraceabilityPanel` when `finding_id != null`, or `FileViewerDrawer` directly when `finding_id === null`).
- Added **Load demo snapshot** (`GET /snapshots`, `POST /snapshots/load`) with a **Reset demo snapshot** option to `frontend/components/cases/CasesListView.tsx`, refreshing the cases list, highlighting the loaded row, and surfacing a verified-hash banner with an **Open demo case** link.
- Applied `v0.8.0` & UI polish: fixed top heading clearance under the 56px top bar in `frontend/components/layout/ConsoleShell.tsx`, displayed `orchestrator_detail` in `frontend/components/layout/SystemStatusPopover.tsx`, added explicit `400 empty_file` upload handling in `frontend/components/evidence/EvidenceTab.tsx` and `410 file_missing` media error handling in `frontend/components/evidence/FileViewerDrawer.tsx`, wired Report/Ask into `frontend/components/workspace/CaseWorkspace.tsx`, and marked Phase 6–7 entries fulfilled in `frontend/API_REQUESTS.md`.

### Verification & Live-Backend Checklist
- **Verified locally:**
  - `npx tsc --noEmit` -> exit 0
  - `npm run lint` -> exit 0
  - `npm run build` -> exit 0 (routes `/`, `/_not-found`, `/api/fixtures/report-markdown`, `/cases/[id]`)
  - Production server HTTP smoke test (`next start -p 3105` in fixtures mode): `GET /` (`200`), `GET /cases/00000000000000000000000000000007` (`200`), `GET /api/fixtures/report-markdown` (`200`, `text/markdown; charset=utf-8`, 6861 bytes)
- **Pending live-browser / live-backend verification (`NEXT_PUBLIC_USE_FIXTURES=false`, FastAPI on `:8000`):**
  1. Start FastAPI (`uvicorn main:app --reload --port 8000`) and set `NEXT_PUBLIC_USE_FIXTURES=false` in `frontend/.env.local`.
  2. On `/`, click **Load demo snapshot** (`market-road-demo`) and confirm case creation, integrity banner, and **Reset demo snapshot** behavior; also check `SystemStatusPopover` (`orchestrator` + `orchestrator_detail`).
  3. On **Report** tab, verify `GET/POST /cases/{id}/report`, clickable citations into `TraceabilityPanel` / `FileViewerDrawer`, **Download Markdown** (Devanagari UTF-8 intact), and **Print / Save PDF** (`Ctrl+P`).
  4. On **Ask** tab, submit starter Hindi/English questions and an unanswerable question, verify `conflicts[]`, `warnings[]`, `uncited` badge, and citation jumps (`finding_id` present vs `null`).
  5. Verify `400 empty_file` upload rejection on Evidence tab and `410 file_missing` media viewer error if testing deleted/missing media files.
