# CaseMind API: notes for the frontend

This page explains the API in plain words. The exact endpoints and field types are in `openapi.json`. Real
responses from the sample case are in `examples/`, and `examples/index.json` says which request produced each
one. Contract changes are listed in `CHANGELOG.md`.

- **Base URL:** `http://localhost:8000`. Interactive docs are at `http://localhost:8000/docs`.
- **Ready-made data:** run `python scripts/seed.py` in `backend/`. It creates the sample case in mock mode
  (see `backend/README.md`).
- **Fixtures mode:** the files in `examples/` are real responses. Their ids are fixed
  (`00000000000000000000000000000001` and so on), so links between examples work. Timestamps change each
  time the examples are regenerated.
- **Types:** generate them from `openapi.json`, for example with `openapi-typescript`. The file uses
  OpenAPI 3.1.

## 1. Conventions

| Thing | Format |
|---|---|
| Ids | 32-character lowercase hex strings. Treat them as opaque. |
| Timestamps (`created_at`, `uploaded_at`, `event_time`, ...) | ISO 8601 in UTC with `Z`, e.g. `2026-12-19T18:39:57.265705Z` |
| Dates (`incident_date`) | `YYYY-MM-DD` |
| Case-local times (timeline `local_time`) | `YYYY-MM-DD HH:MM:SS` in the case's `timezone`, with the clock offset already applied. Show these to the officer, not `event_time`. |
| Text | UTF-8. Hindi arrives in Devanagari: render it as is, and never transliterate or "clean" quotes. |
| `extra` (on findings) | Agent internals. Not part of the stable contract: don't build on it. Every field you need is a top-level field. |

## 2. Errors (one shape for everything)

Every response with status 400 or higher has this body:

```json
{"error": {"status": 409, "code": "duplicate_file", "message": "b.txt is identical (same SHA-256) to already-uploaded file 'a.txt'", "details": {"filename": "b.txt", "existing_file_id": "…", "existing_filename": "a.txt", "sha256": "…"}}}
```

`message` is readable and safe to show the officer. Use `code` to decide behaviour. `details` is `null` or
extra data.

| HTTP | `code` | When | Suggested UI |
|---|---|---|---|
| 400 | `bad_request` | Malformed request, e.g. an upload with no files | Show the message |
| 400 | `empty_file` | Upload: a file is empty (0 bytes); nothing was stored for it | "File is empty" |
| 400 | `wrong_file_type` | The endpoint doesn't apply to this file (e.g. the transcript of a video) | Hide that action for this file type |
| 404 | `not_found` | Unknown case, file, finding or route | "Not found" state |
| 404 | `not_available` | Exists, but has no data yet (e.g. a transcript before the pipeline ran) | "Run analysis first" |
| 409 | `duplicate_file` | Upload: identical content is already in this case. `details.existing_filename` says which file. | "Already uploaded as …" |
| 409 | `pipeline_running` | Run requested while a run is in progress (also report/ask during a run) | Keep polling; disable the button |
| 409 | `not_ready` | Report or Ask on a case that has not been analysed yet | "Run analysis first" |
| 409 | `snapshot_invalid` | Loading a snapshot whose files fail their hash check (or an unreadable snapshot). `details` lists each problem. Nothing was imported. | Error box |
| 410 | `file_missing` | File content: the stored original is missing from evidence storage | "Original missing" in the viewer |
| 413 | `file_too_large` | Upload exceeds `MAX_UPLOAD_MB`. `details.max_upload_mb` has the limit. | "Too large (max N MB)" |
| 415 | `unsupported_file_type` | Extension not supported. `message` lists the supported ones. | Show the message |
| 416 | `range_not_satisfiable` | File streaming: the byte range is outside the file | Players handle this |
| 422 | `validation_error` | Invalid body or query. `details` is a list of `{location, message, type}`, e.g. `body.title`. | Show next to the form fields |
| 500 | `internal_error` | Unexpected server error (message has the exception text) | Error box |
| 502 | `upstream_error` | A Gemini call failed (endpoints that call Gemini directly: verify, report, ask). These retry only twice (`GEMINI_INTERACTIVE_MAX_RETRIES`), so the error comes within about 10 s plus the call time, not minutes. `verify?media=true` also returns 502 (and changes nothing) when a media re-check fails. | Error box, offer retry |

**Uploads:** a batch with an unsupported file is rejected as a whole (415) before anything is stored. Files
are stored one by one, so on a 409 or 413 the files earlier in the batch are already saved. Re-fetch the file
list after any upload error.

Supported upload extensions:
- Documents: `.pdf .txt .md`
- Images: `.jpg .jpeg .png .webp .heic .heif`
- Audio: `.mp3 .wav .m4a .aac .ogg .flac .aiff`
- Video: `.mp4 .mov .avi .mkv .webm .mpeg`

## 3. Which endpoint feeds which screen

| Screen | Endpoints |
|---|---|
| Cases list | `GET /cases` (each case has `file_count`, `finding_count`, `pipeline_status`), `POST /cases`; "Load demo snapshot": `GET /snapshots`, `POST /snapshots/load` |
| Case header | `GET /cases/{case_id}`, `POST /cases/{case_id}/pipeline/run?force=false`, `GET .../pipeline/status` |
| Evidence tab | `GET/POST /cases/{case_id}/files` (multipart, field name `files`, repeat it for several files), `GET .../files/{file_id}`, `PATCH .../files/{file_id}/clock-offset`, `POST /cases/{case_id}/verify-integrity` |
| File viewer | `GET .../files/{file_id}/content` (original bytes, Range supported), `GET .../files/{file_id}/text` (numbered lines for documents), `GET .../files/{file_id}/transcript` (audio) |
| Timeline tab | `GET /cases/{case_id}/timeline?include_procedural=false` |
| Graph tab | `GET /cases/{case_id}/graph`; `GET /cases/{case_id}/entities` for raw entity data |
| Contradictions & Gaps tab | `GET /cases/{case_id}/correlation` |
| Report tab | `POST /cases/{case_id}/report?force=false` (generate), `GET /cases/{case_id}/report` (latest), `GET /cases/{case_id}/report/markdown` (download) |
| Ask tab | `POST /cases/{case_id}/ask` with `{"question": "..."}`, `GET /cases/{case_id}/ask` (history) |
| Traceability panel | `GET /cases/{case_id}/findings/{finding_id}`, `POST .../findings/{finding_id}/decision`, `POST .../findings/{finding_id}/verify` |
| All findings | `GET /cases/{case_id}/findings?finding_type=&include_procedural=` |
| Audit | `GET /cases/{case_id}/audit?limit=500` |
| System | `GET /health`, `GET /system/status` (mock mode, models, today's API usage, active orchestrator: `orchestrator` is `python` or `adk`, `orchestrator_detail` is a one-line description you can show as-is) |

Other changes take effect immediately, with no pipeline re-run:
- **Clock offset:** changing it re-computes the timeline at once.
- **Incident date or timezone** (`PATCH /cases/{case_id}`): the timeline is re-computed too, because
  date-less times are placed on the incident date.

## 4. Pipeline and polling

`POST /cases/{case_id}/pipeline/run?force=false` returns **202** at once. The run continues in the
background. `force=true` bypasses the Gemini response cache, so use it only on the "force re-run" option.

**Poll `GET /cases/{case_id}/pipeline/status` every 2 s while `running` is `true`. Stop when `running` is
`false`.** Then show `status` and re-fetch the data tabs. Also start polling when a page opens and the
case's `pipeline_status` is `running`.

`stages` are the latest run's stage rows, in pipeline order:

| `stage` | Rows | What it does |
|---|---|---|
| `extract` | one per file (`file_id` set) | document / image / audio / video agent reads the file |
| `entities` | one | merges people, vehicles, phones, places across files |
| `timeline` | one | resolves every event time (no AI) |
| `correlation` | one | contradictions, gaps, possible links |
| `verification` | one | re-checks their citations |

Stage `status`:

| Value | Meaning |
|---|---|
| `pending` | Not started yet |
| `running` | In progress; `message` says what it is doing |
| `rate_limited` | Gemini asked us to slow down; it **retries automatically**. `message` is e.g. "rate limited, retrying in 12 s (attempt 2 of 6, HTTP 429 RESOURCE_EXHAUSTED)". Show it in amber; it is not an error. |
| `done` | Finished; `message` summarises (e.g. "15 findings") |
| `failed` | Failed; `error` has the reason. Other files and stages carry on. |
| `skipped` | Nothing to do (e.g. correlation needs events from at least two files) |

Failure messages you will see in `error` / `error_message` (all safe to show):
- "…temporary API error persisted after 6 retries…", "…network error persisted…", "…rate limit persisted…": Gemini
  was down, unreachable or out of quota. After one such failure, the rest of the run stops calling Gemini
  ("not attempted: Gemini was unreachable or out of quota earlier in this run… Check the internet connection or
  quota, then run the analysis again"), so a run without internet ends in seconds instead of retrying every file.
  Results that are in the response cache are still used.
- "The original file is missing from evidence storage…" / "…no longer matches its SHA-256 from upload…": the
  file was not analysed (evidence is never analysed after it changed).
- "… could not be read as a PDF (…). The file may be corrupt, encrypted or not a PDF."
- "Interrupted: the server stopped during this run. Run the analysis again.": the server was stopped or
  restarted mid-run. This is set when the server starts again, so no case stays `running` forever.

File `processing_status` (on each file, also in the status response's `files`):

| Value | Meaning |
|---|---|
| `uploaded` | Never processed |
| `queued` | Waiting in this run |
| `processing` | Being read now (`status_message` says by which agent) |
| `rate_limited` | Waiting to retry (as above) |
| `done` | Read; `status_message` e.g. "15 findings" |
| `failed` | `error_message` has the reason |
| `skipped` | No agent for this type |

Overall `status` (pipeline status) and `pipeline_status` (on a case):

| Value | Meaning |
|---|---|
| `not_run` | No run yet |
| `running` | A run is in progress |
| `done` | Last run finished with no failed stage |
| `done_with_errors` | Finished, but some stage or file failed. Show the partial results and the errors. |
| `failed` | Every file failed to extract |

## 5. Findings

Everything the AI produces is a finding (`FindingOut`).

| Field | Values |
|---|---|
| `finding_type` | `event` (something that happened), `entity` (a mention of a person/vehicle/phone/place/object/organization), `contradiction` (sources that cannot all be true), `gap` (evidence mentioned but not uploaded), `link` (a *possible* same vehicle/person/object/place; always an inference, never a merge) |
| `kind` | `observation` (stated in the source) · `inference` (deduced; show an "inference" badge) |
| `certainty` | `direct` (quoted almost verbatim) · `paraphrase` · `inferred` · `null` (not applicable) |
| `confidence` | 0–1. Mapping: direct 0.95, paraphrase 0.75, inferred 0.5. A failed citation caps it at 0.25; possible links are 0.5, or 0.4 when there are details against them. |
| `verification_status` | The worst of its citations: `verified` (the quote is in the source at that place) · `unverified` (not checked against the source: media findings until the officer asks, or the audio itself not re-heard) · `failed` (quote not found at that place; the citation's `verification_note` says why and where it actually is) · `pending` (not checked yet) |
| `officer_decision` | `pending` · `approved` · `rejected`. Every change is audited. |
| `decision` | `{decided_by, decided_at, note}` for the latest decision, or `null`. It is kept when a re-run re-creates the finding. |
| `polarity` | Events only: `affirmative` · `negative` (a statement that something did *not* happen, e.g. "did not see anyone") |
| `procedural` | `true` for record-keeping events (reading or signing a statement). Hidden on the timeline by default. |
| `raw_time` | The time exactly as written or spoken, e.g. `रात 9:30 बजे` |
| `time_basis` | Where `raw_time` came from: `wall_clock` (a clock time in a statement), `on_screen_clock` (CCTV overlay), `media_offset` (only a position in the recording) |

**Decision:** `POST .../findings/{finding_id}/decision` with `{"decision": "approved" | "rejected" | "pending", "note": "optional"}`. It returns the updated finding.

**Verify:** `POST .../findings/{finding_id}/verify?media=true` re-checks one finding's citations and returns
the updated finding.
- `media=true` re-checks each cited audio, video or image file with the AI: one Gemini request per file,
  slow, and it counts against quota.
- `media=false` checks text only, with no AI call.

### Citations: where a finding comes from

Each finding has `citations[]`; contradictions and links have two or more. A citation has:

| Field | Meaning |
|---|---|
| `file_id`, `filename`, `file_type` | The source file |
| `location` | Human-readable: `p1 L12` / `p1 L12-13` (page 1, lines 12–13), `p1` (scanned PDF: page only), `audio 00:17-00:19`, `video 00:03-00:04` (MM:SS from the start of the file), `image: centre-right` |
| `locator` | The same, parsed. `kind`: `text` → `page`, `line_start`, `line_end`; `media` → `start_seconds`, `end_seconds`; `image` → `region`; `unknown`. |
| `quoted_snippet` | The exact quote, in the source's language. Empty for images and video (there is nothing to quote). |
| `verification_status`, `verification_note` | Per citation (see above). The note explains, e.g. "Snippet found verbatim (after normalisation) [exact]". |
| `claim` | For contradictions, gaps and links: what *this* source says. Show it above the snippet on side-by-side cards. |

### Opening the source at the cited spot

| Source | How |
|---|---|
| Text or PDF document | `GET .../files/{file_id}/text` returns `pages[p-1][l-1]`, the exact numbered lines citations refer to (blank lines keep their numbers). Render them, highlight `line_start`–`line_end` on page `page`, and scroll there. For the original PDF, open `.../content#page=N` (browser PDF viewers honour `#page`). |
| Scanned PDF (`method: "pdf_scanned"`, `has_text_layer: false`) | No text lines; citations give only the page. Open `.../content#page=N`. |
| Audio | `<audio src=".../content">`, then set `currentTime = locator.start_seconds`. The transcript endpoint gives segments with `start_seconds`/`end_seconds` to highlight. |
| Video | `<video src=".../content">`, then `currentTime = locator.start_seconds`. Seeking works because the endpoint supports HTTP Range (206 Partial Content). |
| Image | `<img src=".../content">`; show `locator.region` as a caption (regions are words like "centre-right", not pixel boxes). |

`GET .../content` serves the original bytes, unchanged, with the right `Content-Type`.
- `?download=true` sends it as an attachment.
- A view is audited once per opening, not once per seek.

## 6. Timeline (`GET /cases/{case_id}/timeline`)

- `events`: timed events sorted by `local_time`. `untimed`: events with no usable time, in source order.
  `hidden_procedural`: how many procedural events were left out (`include_procedural=true` shows them, each
  with `procedural: true`).
- `display_time` is a ready-made label, e.g. `~2026-12-10 21:10 (±15 min)` or
  `2026-12-10 21:30 (AM/PM inferred)`. Build your own from these fields if you prefer:

| Field | Meaning |
|---|---|
| `local_time`, `local_end` | Case-local time (a range when `local_end` is set, e.g. an inspection 09:40 to 10:30) |
| `approximate`, `tolerance_minutes` | "around/about/लगभग/करीब" → `true`, ±15 min. Show as "≈ 9:10 PM". |
| `meridiem_inferred` | AM/PM was not stated. Say so, e.g. "PM inferred". |
| `time_basis` | How the time was decided: `explicit` (AM/PM written), `24h` (24-hour clock), `context_word` (from a word like रात/night/शाम/evening), `surrounding_events` (nearest to the other timed events; `time_reason` explains), `on_screen_clock` (CCTV overlay) |
| `untimed_reason`, `candidates` | Untimed events: why, and the possible clock times when AM/PM couldn't be decided (e.g. `["10:15", "22:15"]`) |
| `entity_ids` | Entities mentioned at the same source location (same file, overlapping lines or time range). Use them for the person/vehicle filter. Approximate: it is based on location overlap. |
| other fields | Same meaning as on findings (`finding_id` opens the traceability panel) |

## 7. Contradictions, gaps and possible links (`GET /cases/{case_id}/correlation`)

All three are findings (section 5) with extra typed fields:

- **`contradictions[]`:**
  - `aspect` is one of `time`, `place`, `presence`, `sequence`, `description`, `other`.
  - `times` holds the display time of each conflicting event, in citation order.
  - `checks` holds notes from the code checks (e.g. "time of E9 was worked out, not stated").
  - The citations are the conflicting sources: show them side by side with each `claim`.
- **`gaps[]`:**
  - `references` says what is mentioned but missing.
  - `evidence_kind` is one or more of `cctv`, `photo`, `video`, `audio`, `document`, `other`.
  - The citations show where each source mentions the evidence.
- **`links[]`:**
  - `link_type` is one of `same_vehicle`, `same_person`, `same_object`, `same_place`, `other`.
  - `items` names the items possibly linked; `entity_ids` gives their graph nodes.
  - `consistent_points` are the details for the link; `inconsistent_points` are the details against it.
    **Show the inconsistent points prominently.**
  - `kind` is always `inference`.
- **`covered_references[]`:** evidence that a source mentions and that IS uploaded, with the matching file.
  Useful as "✓ uploaded" notes.
- **`excluded_references[]`:** references that can never be gaps, e.g. "there is no camera at the shop".

People are never identified by face. Wording like "suspect" is replaced in code with neutral wording.

## 8. Graph (`GET /cases/{case_id}/graph`)

The graph is UI-neutral: no positions or colours, so lay it out yourself.

| Node field | Meaning |
|---|---|
| `id` | `file:<file_id>` or `entity:<entity_id>`; edges use these ids |
| `node_type` | `evidence` (a file) · `entity` |
| `file_type` | evidence nodes: `document` · `image` · `audio` · `video` |
| `entity_type` | entity nodes: `person` · `vehicle` · `phone` · `place` · `object` · `organization` |
| `label` | display name |
| `ref_id` | the file id or entity id |
| `attributes` | evidence: `sha256`, `processing_status`. Entity: `aliases`, `description`, `identifiers`, `mention_count`, `appearance_only` (a person known only by appearance) and other details. |
| `finding_ids` | findings for the side panel (mentions, events, contradictions/links involving it) |

| Edge `edge_type` | Between | `label` | Style suggestion |
|---|---|---|---|
| `mentioned_in` | entity → file | "mentioned in" | thin grey |
| `relation` | entity → entity | predicate: `phone_of`, `owner_of`, `located_at`, `resides_at`, `works_at`, `seen_at`, `seen_with`, `possession_of`, `related_to` | normal |
| `contradiction` | file ↔ file | the contradiction's `aspect` | **red** |
| `possible_link` | entity ↔ entity (or file ↔ file when the link is between events) | `same vehicle`, `same object`... | **dashed** |

`contradiction` and `possible_link` edges carry `finding_id` and `officer_decision`. A rejected one can be
dimmed or hidden.

## 9. Report (`/cases/{case_id}/report`)

`POST /cases/{case_id}/report` generates a new report and returns it (201).
- It makes one call to the heavy model. In real mode that takes about 30 to 90 s (longer if rate limited);
  in mock mode it returns at once. Show a spinner and disable the button meanwhile.
- `force=true` bypasses the Gemini cache.
- `GET /cases/{case_id}/report` returns the latest report (404 `not_available` if none). The report is a
  snapshot: it does not change when decisions change, so offer "Regenerate" after the officer decides more
  findings.

| Field | Meaning |
|---|---|
| `sections[]` | Always six, in order: `summary`, `timeline`, `contradictions`, `gaps`, `possible_links`, `follow_ups` (each with a ready `title`). A section may have no claims. |
| `claims[].text` | One statement, in neutral English |
| `claims[].finding_ids` | The findings it rests on. Clicking a claim opens them in the traceability panel. |
| `claims[].citations[]` | All citations of those findings, attached in code. Each has every `CitationOut` field (same names and types: `id`, `file_id`, `filename`, `file_type`, `location`, `locator`, `quoted_snippet`, `verification_status`, `verification_note`, `claim`) plus `finding_id` and `citation_id` (= `id`). So the same citation component and "Open source" code work here. The full finding is `GET /cases/{case_id}/findings/{finding_id}` (`FindingOut`). |
| `claims[].labels` | Badges to show next to the claim: `pending officer review` (a cited finding is not yet approved), `inference`, `unverified`, `citation failed` |
| `claims[].pending_review`, `inference`, `verification_status` | The same information as booleans and the worst verification status |
| `claims[].checks` | Code warnings, e.g. `time not found in the cited findings: 9:45`. Show them in amber. |
| `dropped[]`, `dropped_count` | Draft claims the code removed (no valid citation, or a statement of guilt), with the reason |
| `excluded_rejected` | Findings the officer rejected; they are never in the report |
| `pending_review_count` | Cited findings still pending review |
| `files[]` | Evidence files with SHA-256, for the report header |
| `disclaimer` | Show it at the top (and when printing) |

`GET /cases/{case_id}/report/markdown` downloads the latest report as a `.md` file (`text/markdown`,
UTF-8, attachment). Each claim carries its labels and numbered source notes (file, location, quote,
verification status). Every download is audited as an `export`. `examples/report_markdown.md` shows the
format. For print or PDF, render the JSON report with print CSS (Devanagari in quotes must print correctly).

## 10. Ask (`/cases/{case_id}/ask`)

`POST /cases/{case_id}/ask` with `{"question": "..."}` (1 to 1000 characters, Hindi or English) returns
the answer (200).
- It makes one call to the standard model: a few seconds in real mode.
- The question and answer are stored. `GET /cases/{case_id}/ask` returns the history, oldest first, for the
  chat view.

| Field | Meaning |
|---|---|
| `answer` | In the question's language (Hindi in Devanagari). Uses only this case's findings and source text. |
| `answerable` | `yes` · `partly` (some of it is missing; the answer says what) · `no` (the evidence does not answer it; the answer says so plainly). Show `no` as an honest "not in the evidence" state, not as an error. |
| `citations[]` | Same shape as report citations (`CitationOut` fields plus `finding_id`, `citation_id`). `finding_id: null` means a direct quote of the document text or transcript, re-checked in code against the source at that place before it is returned. Failed quotes are removed. One citation per place (file + location). |
| `finding_ids` | The findings the answer rests on (open them in the traceability panel) |
| `cited` | At least one citation backs the answer |
| `uncited` | **The explicit flag:** `true` when the answer claims to answer (`yes`/`partly`) but no valid citation supports it. Never present it as fact; show the warning instead. (`answerable: "no"` answers are not uncited: they make no claim.) |
| `conflicts[]` | Recorded contradictions the answer touches: `finding_id`, `text`, `both_sides_cited`. When the evidence conflicts on what was asked, the answer is instructed to say so and cite every side. If it cited only one side, code adds the other side's citations, adds the contradiction to `finding_ids`, sets `both_sides_cited: false` and adds a warning. Show conflicts prominently. |
| `warnings[]` | Show them prominently. The most important is `Uncited answer: ...`. Others: the evidence conflicts and the answer did not cite every side, quotes removed, loaded wording replaced, guilt statement replaced, a source that could not be read. |

The agent never labels anyone a suspect or thief, even when the question does, and never states guilt or
innocence. A question about guilt gets a fixed reply that this is for the officer and the court.

## 11. Demo snapshots (`/snapshots`)

A snapshot is a saved, fully analysed case (all rows, the original files and the agents' outputs, each with
its SHA-256) in `snapshots/<name>/` on the backend machine. Loading one creates a **new case** instantly, with
new ids and **no Gemini call**. Every original is checked against the snapshot's hashes before import and
re-hashed after copying.

- `GET /snapshots`: the saved snapshots, shaped like cases-list rows: `name`, `title`, `incident_date`,
  `timezone`, `created_at` (when saved), `file_count`, `finding_count`, `pipeline_status`, `has_report`,
  `ask_count`, `size_bytes`. `is_default: true` marks the demo snapshot (`DEMO_SNAPSHOT`, normally
  `market-road-demo`). `loaded_case_ids` are cases already loaded from it. A broken folder is listed with
  `ok: false` and `error`.
- `POST /snapshots/load` with `{"name": "market-road-demo", "reset": false}` (both optional; an empty body loads
  the demo snapshot) returns **201** `{case, snapshot, source_case_id, removed_case_ids, integrity}`. `case` is
  a normal `CaseOut`: refresh the cases list and highlight it. `reset: true` first deletes the cases loaded
  earlier from the same snapshot (never any other case): use it for "reset demo".
- The loaded case keeps everything: findings, officer decisions (with who/when), the report, the Ask history and
  the audit log (plus a `snapshot_import` entry). Its `created_at` is the load time, so it is at the top of the list.
- Errors: 404 `not_found` (no such snapshot), 422 (invalid name), 409 `snapshot_invalid` (a hash mismatch;
  `details` lists the files; nothing imported).

Saving a snapshot is a backend command, not an endpoint: `python scripts/snapshot.py export <case_id> <name>`.

## 12. Evidence integrity

- `sha256_hash` on every file is the SHA-256 computed at upload. Show it shortened, copyable in full.
- `POST /cases/{case_id}/verify-integrity` re-hashes every stored original. Each file gets a `status`:
  - `ok`: unchanged
  - `modified`: the hash differs
  - `missing`: the stored file is gone
- `all_ok` summarises the whole case.

## 13. Regenerating this contract (backend developer)

From `backend/` with the venv active:
```
python scripts/export_openapi.py     # docs/api/openapi.json
python scripts/make_examples.py      # docs/api/examples/*.json (mock mode, throwaway database)
python -m pytest -q                  # includes: openapi.json up to date, every example valid against it
```
