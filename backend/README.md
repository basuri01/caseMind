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
