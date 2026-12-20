# CaseMind demo runbook

How to run the CaseMind demo for judges, reset it between runs, and keep going if the internet or the AI
service fails. All commands are for PowerShell on Windows. Run the backend commands from `caseMind\backend`.

The demo case is a saved snapshot called **`market-road-demo`**: the sample motorcycle-theft case, fully
analysed with the real AI models, including its report and answers. Loading it takes under a second and
needs **no internet and no AI calls**.

---

## 1. The day before

1. **Check the snapshot is on the demo laptop and intact.** Snapshots live in `caseMind\snapshots\` and are
   not in git. If the demo laptop is not the machine that made the snapshot, copy the whole
   `snapshots\market-road-demo` folder across (USB stick or shared drive), into `caseMind\snapshots\`.
   ```powershell
   .venv\Scripts\python scripts\snapshot.py verify market-road-demo   # expect: OK: every hash matches
   .venv\Scripts\python scripts\snapshot.py list
   ```
2. **Set up the backend** as described in `backend\README.md` (virtual environment, `backend\.env`).
   - For a live demo with AI: set `MOCK_GEMINI=false` and `GEMINI_API_KEY` in `backend\.env`.
   - Check the key and models still work. This uses 2 AI requests:
     open `http://localhost:8000/docs`, run `POST /system/gemini-check` with `tier=standard`, then with
     `tier=heavy`.
3. **Set up the frontend** (once): in `caseMind\frontend`, run `npm install`. Create
   `frontend\.env.local` with:
   ```
   NEXT_PUBLIC_API_URL=http://localhost:8000
   NEXT_PUBLIC_USE_FIXTURES=false
   ```
4. **Do one full rehearsal** with sections 2 to 4, on the same laptop, network and power settings as on the day.
5. Turn off automatic updates and sleep. Keep the laptop charger with you.

## 2. Start everything (about 2 minutes)

Open two PowerShell windows.

**Window 1: backend**
```powershell
cd caseMind\backend
.venv\Scripts\python -m uvicorn main:app --port 8000
```
Wait for `Application startup complete`. Check `http://localhost:8000/health` shows `"ok": true`.

**Window 2: frontend**
```powershell
cd caseMind\frontend
npm run dev
```
Open `http://localhost:3000`.

## 3. Load the demo case

Either:
- in the app, on the cases list, click **Load demo snapshot**, or
- in a third PowerShell window (backend folder):
  ```powershell
  .venv\Scripts\python scripts\demo_reset.py
  ```
  It prints the new case id and its link. Refresh the browser.

The case opens with everything ready: evidence with hashes, timeline, graph, contradictions and gaps, the
report and earlier questions. Every file's hash was checked during loading.

## 4. Reset between demo runs

```powershell
.venv\Scripts\python scripts\demo_reset.py
```
This removes the demo copies loaded earlier (only those; no other case is touched), loads a fresh copy and
prints its link. Approvals, rejections and questions from the previous run are gone. Refresh the browser.
The backend can stay running.

## 5. What needs the internet

| Works offline (from the snapshot or this laptop) | Needs the internet and the AI service |
|---|---|
| Opening the case, evidence viewer, hashes, integrity check | Analysing **newly uploaded** files |
| Timeline, graph, contradictions, gaps, possible links | **Regenerating** the report |
| The saved report, Markdown download, print view | **New** questions in Ask |
| Earlier questions and answers (Ask history) | "Verify" with media re-check |
| Approve / reject, audit log | |
| **Run analysis** again on the demo case (served from this laptop's AI response cache; only on the laptop that made the snapshot) | |

Tip: in the rehearsal, load the demo case with `demo_reset.py` and ask the questions you plan to ask live.
Their answers are then in this laptop's cache: on any freshly loaded demo case, the same question in exactly
the same words is answered without the internet (checked on 20 Dec 2026). Do it after the last time the
snapshot was re-saved, because a new snapshot needs new rehearsal questions.

## 6. If something fails during judging

**The internet or the AI service is down (or out of quota).**
- Keep demonstrating from the loaded case: everything in the left column above still works.
- If you click Run analysis or upload a new file, the run stops quickly with a clear message ("Gemini was
  unreachable or out of quota... Check the internet connection"). It does not hang. Explain it and move on.
- Report and Ask show an error message after a few seconds. Show the saved report and the Ask history instead.
- To show Ask live without the internet, use only the questions you asked during the rehearsal (section 5
  tip): asked again in exactly the same words on a freshly loaded demo case, they are answered from this
  laptop's cache with no internet. Keep that list of questions next to the laptop.
- Do not switch to mock mode for the demo case: mock mode's canned answers belong to the mock sample data and
  would point at the wrong findings of the real snapshot.

**The AI is slow ("rate limited, retrying" in amber).** This is normal on the free tier. It retries on its
own; keep talking about another tab. A report can take a minute or more.

**The backend window closed or crashed.** Start it again (section 2). A run that was in progress is marked
"Interrupted: the server stopped during this run" (it does not stay "running"). Run `demo_reset.py` for a
clean case.

**The page shows errors or stays empty.**
1. Check window 1 is still running and `http://localhost:8000/health` answers.
2. Refresh the browser.
3. Run `demo_reset.py` and open the link it prints.

**The frontend will not start.** As a last resort, show the backend's own pages at
`http://localhost:8000/docs` (every endpoint can be called from there), or run the frontend in fixtures mode:
set `NEXT_PUBLIC_USE_FIXTURES=true` in `frontend\.env.local` and restart `npm run dev`. It then shows the
saved example data and needs no backend.

**"Snapshot failed its integrity check".** A file in the snapshot folder was changed or damaged. Copy the
`market-road-demo` folder again from the machine that made it (section 1), then run `demo_reset.py`.

**Port already in use.** Another copy is still running. Close the other PowerShell windows, or start the
backend on another port (`--port 8001`) and change `NEXT_PUBLIC_API_URL` to match.

## 7. Making a new demo snapshot (backend developer)

After a good real run on a case (pipeline, report, the questions you want to show):
```powershell
.venv\Scripts\python scripts\snapshot.py list                                    # see existing snapshots
.venv\Scripts\python scripts\snapshot.py export <case_id> market-road-demo --overwrite
.venv\Scripts\python scripts\snapshot.py verify market-road-demo
```
The case id is in the browser's address bar. Exporting refuses a case whose analysis is still running or
whose original files fail their hash check.

Remember: every screen shows "Investigative assistance only. Findings require officer verification."
CaseMind assists the officer; it never identifies people by face and never decides guilt.
