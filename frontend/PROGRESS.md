# CaseMind Frontend — Build Progress

## Phase F1 — App Shell, Design Tokens, API Client & Cases List

**Status:** Code complete; `tsc --noEmit`, `npm run lint`, and `npm run build` verified

### Done
- Scaffolded Next.js 16.5.3 (App Router, TypeScript strict, Tailwind CSS v4) in `frontend/` with `@xyflow/react`, `lucide-react`, and `openapi-typescript`.
- Generated `frontend/lib/types.generated.ts` directly from `docs/api/openapi.json` (v0.5.0) via `npm run gen:types`.
- Built `frontend/lib/api.ts` (typed REST client with `ApiError` unwrapping `ErrorResponse`) and `frontend/lib/fixtures.ts` importing directly from `docs/api/examples/*.json` with an in-memory session overlay for `createCase` and officer decisions.
- Configured Dark Investigation Console tokens in `frontend/app/globals.css` and `next/font/google` (`Inter`, `Noto Sans Devanagari`, `JetBrains Mono`) in `frontend/app/layout.tsx`, plus `@media print` light-mode rules.
- Implemented shared components: `ConsoleShell`, `DisclaimerBanner`, `StatusBadge`, `CertaintyBadge`, `KindBadge`, `DecisionButtons`, `SourceChip`, `HashDisplay`, `TraceabilityPanel`, `ErrorBox`, `EmptyState`, `Spinner`.
- Implemented `/` (`CasesListView` + `NewCaseModal` using native `<dialog>` with `422` field error mapping) and `/cases/[id]` Phase F1 workspace stub.

### Decisions
- Set `turbopack.root = path.resolve(__dirname, "..")` in `frontend/next.config.ts` so `frontend/lib/fixtures.ts` can import directly from `../docs/api/examples/*.json` without duplicating fixture files.
- Disabled `cacheComponents` from the Next.js 16 starter config so client-driven investigative pages and `cache: "no-store"` API calls run without dynamic-IO caching conflicts.
- Kept `ConsoleShell` workspace navigation tabs (`Timeline`, `Graph`, `Contradictions & Gaps`, `Report`, `Ask`) visibly indicated and safely disabled until their phases (`F2–F5`) are implemented.

### Verification & Known Issues
- **Verified:** `npx tsc --noEmit`, `npm run lint`, and `npm run build` all pass with 0 errors.
- **Verified:** `npm run dev` started cleanly and returned HTTP `200` for `/` and `/cases/00000000000000000000000000000007`.
- **Not yet verified in live browser / live backend:**
  - Interactive browser verification could not connect to Chrome (`DevToolsActivePort` missing; Chrome remote debugging is not enabled at `chrome://inspect/#remote-debugging`).
  - Live backend at `http://localhost:8000` was not running during checks (`GET /health` timed out) and Python is not configured on PATH in this shell, so live-server mode (`NEXT_PUBLIC_USE_FIXTURES=false`) against FastAPI has not been tested end-to-end yet.
