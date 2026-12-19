# CaseMind Frontend — Build Progress

## Phase F1 — App Shell, Design Tokens, API Client & Cases List

**Status:** Complete & committed

## Phase F2 — Case Workspace Shell, Evidence Tab & File Viewer

**Status:** Complete & committed

## Phase F3 — Timeline Tab, TraceabilityPanel, Officer Decisions & Case Metadata Edit

**Status:** Complete & committed

## Phase F4 — Graph Tab (React Flow) & Contradictions & Gaps Tab

**Status:** Code complete; `tsc --noEmit`, `npm run lint`, and `npm run build` verified

### Done
- Updated `frontend/lib/fixtures.ts` so `getGraph` and `getCorrelation` handle newly created empty cases and sync live in-memory `officer_decision`, `decision`, and `verification_status` updates across Timeline, Graph edges, and Contradictions & Gaps.
- Styled React Flow dark chrome (`.react-flow__controls`, `.react-flow__minimap`, `.react-flow__attribution`) in `frontend/app/globals.css`.
- Built Graph visualization (`frontend/components/graph/`):
  - `layout.ts`: zero-dependency deterministic layered barycenter auto-layout placing Evidence nodes on the left, primary Entity nodes (`person`, `vehicle`, `phone`, `organization`) in the center, and scene/object Entity nodes (`place`, `object`) on the right.
  - `GraphNodes.tsx`: distinct dark cards for Evidence vs Entity nodes with monochrome type icons and neutral `"Appearance"` badge when `appearance_only === true`.
  - `GraphEdges.tsx`: outer left-side curved Bezier arcs for same-column `contradiction` edges (`#E53946` + aspect label) and right-side arcs for same-column entity links so no edge is hidden behind nodes.
  - `GraphTab.tsx`: `@xyflow/react` dot-grid canvas (`#0E0E12`), edge filter chips (`All edges`, `Contradictions & Links`, `Hide rejected`), `Reset layout` + `fitView`, node inspection side panel resolving `finding_ids[]`, and direct click-to-open `TraceabilityPanel` / `FileViewerDrawer`.
- Built `frontend/components/correlation/CorrelationTab.tsx` (`GET /cases/{case_id}/correlation`):
  - Summary metrics strip + ordered sections: **Contradictions** (crimson radial wash + side-by-side conflicting sources + `Open source` + `DecisionButtons`), **Possible Links** (`KindBadge` inference + `consistent_points` vs prominent `inconsistent_points` callout), **Evidence Gaps**, and collapsible **Covered & Excluded References**.
- Wired `GraphTab` and `CorrelationTab` into `frontend/components/workspace/CaseWorkspace.tsx`.

### Decisions
- Used a custom 3-column barycenter layout (`layout.ts`) instead of adding `@dagrejs/dagre`, keeping dependencies minimal while separating Evidence, primary entities, and physical objects cleanly at `1366×768`.
- Built custom cubic Bezier arc edges (`GraphEdges.tsx`) for same-column contradictions so the crimson arc and aspect badge always sit in open space to the left of the Evidence column.

### Verification & Known Issues
- **Verified:** `npx tsc --noEmit`, `npm run lint`, and `npm run build` all pass with 0 errors.
- **Not yet verified in live browser / live backend:** Interactive browser checks of React Flow pan/zoom/node selection and live FastAPI correlation/graph endpoints remain to be tested against Chrome and `http://localhost:8000`.
