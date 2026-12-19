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
**Status:** Code complete; `tsc --noEmit`, `npm run lint`, and `npm run build` verified

### Done
- Updated `frontend/API_REQUESTS.md` with proposed JSON shapes for backend Phase 6–7 features not yet in `docs/api/openapi.json` v0.5.0 (Report JSON + Markdown export, Ask Q&A + citations + uncited flag, and Demo Snapshot load).
- Updated `frontend/lib/fixtures.ts` so `getCaseAudit` handles empty newly created cases safely and records live in-memory audit events for `create_case`, `update_case`, `clock_offset`, `pipeline_run`, and `decision`.
- Built `frontend/components/layout/SystemStatusPopover.tsx` (`GET /system/status`) triggered from the top command bar status pill in `ConsoleShell.tsx`.
- Built `frontend/components/workspace/AuditLogDrawer.tsx` (`GET /cases/{case_id}/audit?limit=500`) with actor/action filters (`All`, `Decisions`, `Pipeline`, `Files`, `Views`), `Escape` guard, and focus restoration.
- Added **Print view** (`window.print()`) and refined `@media print` rules in `frontend/app/globals.css`, `DisclaimerBanner.tsx`, `CaseWorkspace.tsx`, `TimelineTab.tsx`, `CorrelationTab.tsx`, `TraceabilityPanel.tsx`, and `FileViewerDrawer.tsx` so printed views switch cleanly to `#FFFFFF` / `#111111` with `Noto Sans Devanagari` preserved and `DisclaimerBanner` visible.
- Kept `/` clean of uncontracted Phase 7 snapshot buttons and pointed Report / Ask placeholders at `frontend/API_REQUESTS.md`.

### Verification & Live-Backend Checklist
- **Verified locally (build-time):** `npx tsc --noEmit`, `npm run lint`, and `npm run build` all pass with 0 errors.
- **Pending live-browser / live-backend verification (`NEXT_PUBLIC_USE_FIXTURES=false`, FastAPI on `:8000`):**
  1. Seed backend (`python scripts/seed.py`) and start `uvicorn main:app --reload --port 8000`; set `NEXT_PUBLIC_USE_FIXTURES=false` in `frontend/.env.local`.
  2. Verify `/` loads seeded sample case, `Live API (Mock Gemini)` pill opens `SystemStatusPopover` with `GET /system/status`, and `New case` creates a case (`422` validation check on blank title).
  3. Verify Evidence tab: multi-file upload (`409` duplicate, `413` size limit, `415` unsupported extension), `Verify integrity` (`all_ok`), `clock_offset_seconds` edit, `Run analysis` / `Force re-run` 2-second polling (`rate_limited` amber status), and `FileViewerDrawer` (PDF `#page=N`, numbered Devanagari lines, image zoom, audio/video Range seeking).
  4. Verify Timeline tab (`≈ 9:10 PM`, AM/PM inferred pill, Untimed section, procedural toggle, file/entity filters), `TraceabilityPanel` → `Open source` jump, `Approve`/`Reject` optimistic persistence, `Re-verify text`/`media`, and `Edit date / tz` (`PATCH /cases/{case_id}`).
  5. Verify Graph tab (React Flow dark chrome, crimson contradiction arc, dashed possible links, node inspector) and Contradictions & Gaps tab (side-by-side Hindi/English snippets, consistent vs inconsistent points, gaps, covered/excluded refs).
  6. Verify `AuditLogDrawer` reflects live `view`/`decision`/`pipeline_run` entries and `Print view` (`Ctrl+P`) produces a clean white/black Devanagari-intact printout with `DisclaimerBanner`.
