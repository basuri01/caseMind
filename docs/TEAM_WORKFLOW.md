# CaseMind AI: Team Workflow

Two people work in parallel without stepping on each other.

## 1. Ownership

| Area | Owner | Others may... |
|---|---|---|
| `backend/`, `sample_case/` | Backend developer | read only |
| `docs/api/` (API contract) | Backend developer | read only; request changes |
| `frontend/` | Frontend developer | read only |
| `docs/PROJECT_OVERVIEW.md`, `docs/TEAM_WORKFLOW.md`, `docs/FRONTEND_SPEC.md`, root `README.md`, `.gitignore` | Shared; change only after agreeing | — |

**Never edit the other person's folder.** If you need something changed there, ask.

## 2. The API contract

- The backend publishes the contract in `docs/api/`:
  - `openapi.json`: exact endpoints and schemas (generated from the running backend)
  - `API_NOTES.md`: plain-English notes on enums, statuses, polling and errors
  - `examples/*.json`: real example responses from the sample case in mock mode
  - `CHANGELOG.md`: every contract change, dated
- The frontend builds **only** against what is in `docs/api/`. It never guesses or invents an endpoint.
- Need a new endpoint or field? Write it down as an **API request** (what screen, what data, an example
  shape) and send it to the backend developer.
- Breaking changes are announced in `docs/api/CHANGELOG.md` before they're merged.

## 3. Branches

```
main            stable; only receives merges through pull requests
├── backend-dev   backend work
└── frontend-dev  frontend work
```

**One-time setup** (backend developer, after the docs are on `main`):
```bash
git checkout main
git pull
git checkout -b backend-dev
git push -u origin backend-dev
git checkout main
git checkout -b frontend-dev
git push -u origin frontend-dev
git checkout backend-dev
```

**Daily routine (both):**
```bash
git checkout <your-branch>
git pull                      # get your own latest work
git merge origin/main         # bring in the other person's merged work
# ... work, test ...
git add <your files>
git commit -m "Clear message"
git push
```

**Merging:** open a pull request on GitHub from your branch into `main`. The other person glances at it,
then merge it. Merge often (at the end of each phase), so the branches don't drift far apart.

## 4. Commit rules

- **Humans commit and push.** AI coding tools may edit files but never run `git commit`, `git push`,
  `git rebase`, `git reset` or any history rewrite.
- **No AI co-author or "generated with" lines** in commit messages. Human teammates may be added with
  `Co-authored-by: Name <email-linked-to-their-GitHub>`.
- **Never commit:** `.env`, API keys, `backend/storage/`, `*.db`, `node_modules/`, `.next/`,
  `sample_case/raw/`, or the backup bundle.
- Before every commit, run `git status` and read the list.

## 5. Running the project locally

### Backend (mock mode: no API key needed)
Follow `backend/README.md`. In short: create the Python venv, install `backend/requirements.txt`, copy
`.env.example` to `backend/.env` with `MOCK_GEMINI=true`, then start the server on port 8000.
API docs at `http://localhost:8000/docs`. A seed command (added in backend Phase 5) creates a ready demo
case from `sample_case/`.

### Frontend
```bash
cd frontend
npm install
npm run dev          # http://localhost:3000
```
`frontend/.env.local` contains `NEXT_PUBLIC_API_URL=http://localhost:8000`.

## 6. Communication

- After each phase: a short message to the other person with what changed, especially anything in `docs/api/`.
- Blocked on the other side? Say so early, with the exact screen or endpoint.
