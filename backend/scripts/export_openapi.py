"""Write docs/api/openapi.json from the app. Run from backend/: python scripts/export_openapi.py
tests/test_api_contract.py fails when the file is out of date, so re-run this after any API change."""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

OUT = BACKEND.parent / "docs" / "api" / "openapi.json"


def openapi_text() -> str:
    from main import app

    return json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(openapi_text(), encoding="utf-8", newline="\n")
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
