"""Create the sample case from sample_case/ and run the full pipeline, so the frontend has a ready case.

Run from backend/ with the venv active:
    python scripts/seed.py            # reuses the sample case if it already exists
    python scripts/seed.py --new      # always creates another copy
Mock mode only by default (MOCK_GEMINI=true in backend/.env); --allow-real uses the real Gemini API
(costs requests; the disk cache is used). The server does not need to be running; if it is, the new case
shows up there straight away (same database).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SAMPLE_DIR = BACKEND.parent / "sample_case"
SAMPLE_TITLE = "Sample: Motorcycle theft, Market Road, Noida"
SAMPLE_INCIDENT_DATE = "2026-12-10"
# fir.txt is the source text of fir.pdf, so only the PDF is uploaded.
SAMPLE_FILES = ["fir.pdf", "witness_1_statement_en.txt", "witness_2_shopkeeper_hi.txt", "inspection_report.txt",
                "owner_photo_motorcycle.jpg", "call_recording.mp3", "cctv_market_road.mp4"]


def _check(r, what: str):
    if r.status_code >= 400:
        raise SystemExit(f"{what} failed: HTTP {r.status_code} {r.text}")
    return r.json()


def seed_sample(client, *, new: bool = False) -> dict:
    """Using an API client (FastAPI TestClient or httpx.Client on the server): create the case, upload the
    sample files, run the pipeline and return {case, status}. Reuses an existing sample case unless new=True."""
    if not new:
        for c in _check(client.get("/cases"), "List cases"):
            if c["title"] == SAMPLE_TITLE and c["pipeline_status"] in ("done", "done_with_errors"):
                return {"case": c, "status": _check(client.get(f"/cases/{c['id']}/pipeline/status"), "Status"),
                        "reused": True}
    case = _check(client.post("/cases", json={"title": SAMPLE_TITLE, "incident_date": SAMPLE_INCIDENT_DATE,
                                              "timezone": "Asia/Kolkata"}), "Create case")
    files = [("files", (n, (SAMPLE_DIR / n).read_bytes(), "application/octet-stream")) for n in SAMPLE_FILES]
    _check(client.post(f"/cases/{case['id']}/files", files=files), "Upload")
    _check(client.post(f"/cases/{case['id']}/pipeline/run"), "Start pipeline")
    # TestClient runs the background task before returning; a live server may still be running it.
    import time

    for _ in range(600):
        status = _check(client.get(f"/cases/{case['id']}/pipeline/status"), "Pipeline status")
        if not status["running"]:
            break
        time.sleep(2)
    case = _check(client.get(f"/cases/{case['id']}"), "Get case")
    return {"case": case, "status": status, "reused": False}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new", action="store_true", help="create a new copy even if the sample case exists")
    ap.add_argument("--allow-real", action="store_true", help="allow running with MOCK_GEMINI=false")
    args = ap.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    from config import settings

    if not settings.mock_gemini and not args.allow_real:
        print("MOCK_GEMINI is not true. Set MOCK_GEMINI=true in backend/.env, or pass --allow-real to use the "
              "real Gemini API.")
        return 2
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as client:
        out = seed_sample(client, new=args.new)
    case, status = out["case"], out["status"]
    print(("Reused" if out["reused"] else "Created") + f" case {case['id']}: {case['title']}")
    print(f"  files: {case['file_count']}  findings: {case['finding_count']}  pipeline: {case['pipeline_status']}"
          f"  (mock={settings.mock_gemini})")
    for s in status["stages"]:
        name = s["stage"] if not s["file_id"] else "extract " + next(
            (f["filename"] for f in status["files"] if f["id"] == s["file_id"]), s["file_id"])
        print(f"  {name:<42} {s['status']:<8} {s['message'] or ''}{(' ERROR: ' + s['error']) if s['error'] else ''}")
    print(f"\nOpen http://localhost:8000/cases/{case['id']} (API) or the frontend at http://localhost:3000")
    return 0 if case["pipeline_status"] == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
