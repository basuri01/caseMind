# CaseMind backend: setup on a fresh Windows machine

These steps run the API in **mock mode**: canned AI responses, so no API key or internet connection is
needed after installing. They also create a ready-made sample case. They were checked on Windows 11 with
Python 3.14, in PowerShell.

## 1. Install the tools (once)

1. **Python 3.14** from https://www.python.org/downloads/ (or the Microsoft Store). During setup, tick
   "Add python.exe to PATH". Check it in a new PowerShell window:
   ```powershell
   python --version        # Python 3.14.x
   ```
2. **Git** from https://git-scm.com/download/win.

## 2. Get the code and create the virtual environment

```powershell
git clone <repo-url> caseMind
cd caseMind\backend
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
```

The commands below call `.venv\Scripts\python` directly, so you don't need to activate the venv. If you
prefer to activate it, run `.venv\Scripts\Activate.ps1` and then use plain `python`. If PowerShell refuses
to run scripts, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

## 3. Create `backend\.env` (mock mode, no key)

```powershell
Copy-Item .env.example .env
```

Open `backend\.env` and check these two lines:
```
MOCK_GEMINI=true
GEMINI_API_KEY=
```
Leave everything else as it is. Never commit `.env` (git already ignores it).

## 4. Create the sample case (seed)

```powershell
.venv\Scripts\python scripts\seed.py
```

This creates the case "Sample: Motorcycle theft, Market Road, Noida". It uploads the 7 files from
`sample_case\` and runs the full pipeline in mock mode, which takes a few seconds. Then it prints the case id
and each stage's status, ending with `pipeline: done`.

- Running it again reuses the existing sample case.
- `--new` creates another copy.
- The server does not need to be running. If it is, the case appears there straight away.

## 5. Run the API server

```powershell
.venv\Scripts\python -m uvicorn main:app --reload --port 8000
```

Check it in a browser:
- http://localhost:8000/health shows `{"ok": true, "mock_gemini": true}`
- http://localhost:8000/docs has the interactive API docs
- http://localhost:8000/cases lists the cases, including the sample case

The frontend at http://localhost:3000 is allowed by CORS. To allow other origins, set `CORS_ORIGINS` in
`.env` (comma-separated) and restart the server.

## 6. Run the tests

```powershell
.venv\Scripts\python -m pytest -q
```

The tests use a temporary database and always run in mock mode, so your data is not touched. They also
check that `docs/api/openapi.json` is up to date and that every example in `docs/api/examples/` matches it.

## 7. The API contract (for the frontend)

The frontend builds against `docs/api/`:
- `openapi.json`
- `API_NOTES.md`, which explains statuses, errors, polling and citations
- `examples/`
- `CHANGELOG.md`

After changing the API, regenerate the contract and run the tests:
```powershell
.venv\Scripts\python scripts\export_openapi.py
.venv\Scripts\python scripts\make_examples.py
.venv\Scripts\python -m pytest -q
```
Then add a dated entry to `docs/api/CHANGELOG.md`.

## Real Gemini mode (optional)

1. Put your key in `backend\.env`: `GEMINI_API_KEY=...`
2. Set `MOCK_GEMINI=false`.
3. Choose the models: `GEMINI_MODEL=gemini-3.5-flash-lite`, `GEMINI_MODEL_HEAVY=gemini-3.8-flash`.

`POST /system/gemini-check` makes one real request to check the key. Real runs count against the free-tier
quota. Responses are cached in `storage\gemini_cache\`, so re-runs on unchanged files are free.
`python scripts\seed.py --allow-real` seeds with real AI.

## Demo snapshots

A snapshot is a saved, fully analysed case in `snapshots\<name>\` (repo root, not in git). Loading one makes a
new case at once, with no Gemini call; every file's hash is checked. See `docs\DEMO_RUNBOOK.md` for the demo.

```powershell
.venv\Scripts\python scripts\snapshot.py export <case_id> market-road-demo   # save a case
.venv\Scripts\python scripts\snapshot.py list
.venv\Scripts\python scripts\snapshot.py verify market-road-demo
.venv\Scripts\python scripts\snapshot.py import market-road-demo             # load as a new case
.venv\Scripts\python scripts\demo_reset.py      # load the demo snapshot, removing earlier demo copies
```

## Orchestrator: plain Python or Google ADK

`ORCHESTRATOR` in `backend\.env` chooses which code runs the pipeline stages. Both run the same steps in the
same order (extract each file → entities → timeline → correlation → verification) and give the same results.

| `ORCHESTRATOR=` | What runs the stages |
|---|---|
| `python` (default) | `agents\orchestrator.py`: a thread pool extracts the files, then the other stages are called one after another. |
| `adk` | `agents\adk_orchestrator.py`: the same stage functions, run by Google's Agent Development Kit (`google-adk` 2.17.1). |

`GET /system/status` shows the active one in `orchestrator` and `orchestrator_detail`. ADK is imported only
when `ORCHESTRATOR=adk`. If it can't be imported, CaseMind uses `python` and `orchestrator_detail` says why.

**What ADK does in CaseMind**
- Each stage is a custom ADK agent (a `BaseAgent` subclass) that calls the existing stage function unchanged.
- The agents are nodes of an ADK `Workflow` graph: the extract agents fan out in parallel, at most
  `GEMINI_CONCURRENCY` at a time. A join node waits for every file, then entities, timeline, correlation and
  verification run in order.
- An ADK `Runner` with an in-memory session runs the graph. The audit log records which orchestrator ran each
  pipeline (`pipeline_complete` entry).

**What ADK does not do in CaseMind**
- It makes no Gemini calls and decides nothing. There are no LLM agents and no tools, and the model does not
  choose the routing: the graph is fixed in code.
- The AI work is done by our own agent modules (document, image, audio, video, entity, correlation,
  verification, plus report and ask, which run outside the pipeline). They call Gemini through
  `gemini_client.py` in both modes, which handles the prompts, JSON schemas, cache, retries, rate-limit status
  and usage counting.
- Status rows, error messages and carrying officer decisions over are done by the stage functions, so they
  are the same in both modes.
- Report and Ask are single requests from their own endpoints, not part of the ADK graph.
- We use ADK's `Workflow` graph because ADK 2.x marks `SequentialAgent` and `ParallelAgent` as deprecated in
  favour of it. It is just as deterministic.

**Accurate pitch wording:** "Google's Agent Development Kit orchestrates CaseMind's analysis pipeline: each
stage is an ADK agent in a deterministic ADK workflow graph, and the specialised Gemini agents do the analysis."
Avoid saying that ADK decides which agent runs, or that ADK agents talk to Gemini: neither is true.

**How it is checked.** `tests\test_adk_orchestrator.py` runs the full sample case in mock mode under both
orchestrators and requires the following to be identical:
- findings, citations and verification statuses
- entities and relations
- stage and file messages
- the Gemini calls made
- cache and force re-runs, officer decisions carried over, and "rate limited, retrying" statuses

It also checks that ADK runs no model agents, opens no network connection, honours `GEMINI_CONCURRENCY`, and is
not imported in python mode. `tests\test_error_paths.py` runs every error path under both orchestrators.

**One known difference.** If a stage function itself crashes, which its own error handling should prevent, the
run is ended and the unfinished rows are marked "Pipeline crashed: ..." in both modes. The thread pool still
finishes a file a worker had already started; the ADK workflow stops at once.

## Where things are

| Path | What |
|---|---|
| `casemind.db` | SQLite database (`DATABASE_URL` to change it) |
| `storage\originals\` | Uploaded evidence, stored read-only and never modified |
| `storage\processed\` | Agent outputs (numbered text, transcripts, correlation report) |
| `storage\gemini_cache\` | Cached Gemini responses (real mode only) |

**Start from scratch:** stop the server, then delete the database and storage:
```powershell
Remove-Item casemind.db*; Remove-Item -Recurse -Force storage
```
`-Force` is needed because the originals are read-only.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `python` opens the Microsoft Store | Install Python from python.org with "Add to PATH", or use `py -3.14` instead of `python` |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or skip activation and use `.venv\Scripts\python` |
| Port 8000 in use | `--port 8001`, and point the frontend's `NEXT_PUBLIC_API_URL` at it |
| Seed says MOCK_GEMINI is not true | Set `MOCK_GEMINI=true` in `backend\.env`. Real environment variables override the file. |
| `database is locked` | Close other tools that hold `casemind.db` open. OneDrive syncing the folder can also cause this. |
