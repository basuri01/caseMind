# CaseMind Frontend — Build Progress

## Phase F1 — App Shell, Design Tokens, API Client & Cases List

**Status:** Complete & committed

## Phase F2 — Case Workspace Shell, Evidence Tab & File Viewer

**Status:** Code complete; `tsc --noEmit`, `npm run lint`, and `npm run build` verified

### Done
- Enhanced `frontend/lib/fixtures.ts` and `frontend/lib/api.ts` for Phase F2:
  - Added `AbortSignal` support to `getPipelineStatus` for clean non-overlapping polling.
  - Wired `fixtures.ts` to `verify_integrity.json`, `pipeline_status_running.json` → `pipeline_status.json` simulated run progression, `file_text.json`, `file_transcript.json`, `error_400_wrong_file_type.json`, `error_409_pipeline_running.json`, and in-memory `clock_offset_seconds` updates.
- Built `frontend/components/workspace/CaseWorkspace.tsx` and updated `frontend/app/cases/[id]/page.tsx`:
  - Workspace header with case metadata, `StatusBadge`, split **Run analysis** / **Force re-run (bypass cache)** button, `409 pipeline_running` handling, persistent `DisclaimerBanner`, single-row tab navigation (`?tab=` synced with `ConsoleShell` rail), and recursive 2-second `AbortController`-guarded polling.
- Built `frontend/components/evidence/EvidenceTab.tsx`:
  - Multi-file drag-and-drop upload zone mapping `409 duplicate_file`, `413 file_too_large`, `415 unsupported_file_type`, and `400 bad_request` (with automatic file-list re-fetch on `409`/`413`).
  - **Verify integrity** card (`POST .../verify-integrity`) with `all_ok` summary and per-file `ok` / `modified` / `missing` badges.
  - Pipeline stage progress panel showing amber `rate_limited` retry messages and partial/failed stage errors.
  - Evidence table with `HashDisplay`, processing status, and inline `clock_offset_seconds` editor (`PATCH .../clock-offset`).
- Built `frontend/components/evidence/FileViewerDrawer.tsx`:
  - Numbered document text viewer (`GET .../text`) with Devanagari support, page switcher, `line_start`–`line_end` highlighting + auto-scroll, and PDF toggle / scanned-PDF fallback (`.../content#page=N`).
  - Image viewer with cited region badge and fit/actual-size toggle.
  - Audio player + timestamped Devanagari/English transcript (`GET .../transcript`) with `SpokenValueOut` chips, active segment highlighting, and immediate seek (`readyState >= 1` + `onLoadedMetadata`).
  - Video player (`.../content` HTTP Range seeking) with immediate seek support.
  - Option (A) fixtures-mode notice for binary `/content` media while keeping `file_text.json` and `file_transcript.json` interactive.

### Decisions
- Used recursive `setTimeout` (2000 ms) with `AbortController` in `CaseWorkspace.tsx` instead of `setInterval` so slow responses never overlap and unmount/case switches abort cleanly.
- Deferred inline case metadata edit (`PATCH /cases/{case_id}`) to Phase F3 as agreed.

### Verification & Known Issues
- **Verified:** `npx tsc --noEmit`, `npm run lint`, and `npm run build` all pass with 0 errors.
- **Not yet verified in live browser / live backend:** Interactive browser testing of upload, Range seeking, and live backend polling remains to be checked against the running FastAPI server (`http://localhost:8000`) and Chrome.
