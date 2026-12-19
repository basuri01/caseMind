# CaseMind Frontend — Build Progress

## Phase F1 — App Shell, Design Tokens, API Client & Cases List

**Status:** Complete & committed

## Phase F2 — Case Workspace Shell, Evidence Tab & File Viewer

**Status:** Complete & committed

## Phase F3 — Timeline Tab, TraceabilityPanel, Officer Decisions & Case Metadata Edit

**Status:** Code complete; `tsc --noEmit`, `npm run lint`, and `npm run build` verified

### Done
- Added `formatCaseLocalTime` in `frontend/lib/format.ts` to format case-local times in readable 12-hour format (`≈ 9:10 PM` / time ranges) without re-shifting timezone.
- Updated `frontend/lib/fixtures.ts` so `getTimeline`, `listEntities`, and `verifyFinding` (`finding_verify.json`) handle newly created empty cases, live in-memory `officer_decision`/`verification_status` updates, and updated `incident_date`/`timezone`.
- Built `frontend/components/timeline/TimelineTab.tsx`:
  - Chronological vertical timeline (`GET /cases/{case_id}/timeline`) with approximate time markers, `±tolerance`, AM/PM inferred pills (`time_reason`), Devanagari `raw_time`, `SourceChip`, `KindBadge`, `CertaintyBadge`, `StatusBadge` (verification & decision), polarity/procedural indicators, and separate **Untimed Events** section (`untimed_reason` + `candidates`).
  - Filters by source file, person/vehicle/entity (`GET /cases/{case_id}/entities`), and **Show procedural events** toggle (`include_procedural`, showing hidden count).
- Upgraded `frontend/components/findings/TraceabilityPanel.tsx`:
  - Full loading/error states for `GET /cases/{case_id}/findings/{finding_id}`.
  - On-demand citation re-verification (`POST .../verify?media=false|true`) with AI quota notice and `502` error display.
  - Wired `DecisionButtons` (`POST .../decision`) with optimistic UI, rollback on error, and immediate timeline sync.
  - Added `suppressEscape` guard so `Escape` closes `FileViewerDrawer` (`z-50`) first before closing `TraceabilityPanel` (`z-40`).
- Built `frontend/components/workspace/EditCaseModal.tsx` (`PATCH /cases/{case_id}`) and wired end-to-end Timeline → `TraceabilityPanel` → **Open source** → `FileViewerDrawer` jumping + automatic timeline refresh in `frontend/components/workspace/CaseWorkspace.tsx`.

### Decisions
- Avoided nested `<button>` elements on timeline cards by rendering separate sibling interactive controls for **Traceability** and `SourceChip` direct source opening.
- Layered `FileViewerDrawer` (`z-50`) above `TraceabilityPanel` (`z-40`) with `suppressEscape` so closing the viewer returns focus directly to the finding under inspection.

### Verification & Known Issues
- **Verified:** `npx tsc --noEmit`, `npm run lint`, and `npm run build` all pass with 0 errors.
- **Not yet verified in live browser / live backend:** Interactive browser testing of timeline filtering, `TraceabilityPanel` → `FileViewerDrawer` jumping, and live FastAPI `PATCH`/`POST` calls remains to be checked against Chrome and `http://localhost:8000`.
