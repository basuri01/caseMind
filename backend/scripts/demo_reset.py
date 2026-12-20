"""Reset the demo: load the demo snapshot as a fresh case, removing the copies loaded from it before.

    python scripts/demo_reset.py                 # snapshot DEMO_SNAPSHOT (default market-road-demo)
    python scripts/demo_reset.py other-name      # another snapshot
    python scripts/demo_reset.py --keep-old      # keep earlier copies

Only cases loaded from that snapshot are deleted; no other case is touched. No Gemini calls. Works with the
server running or stopped (same database); refresh the browser afterwards.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?", default=None)
    ap.add_argument("--keep-old", action="store_true", help="do not delete earlier copies")
    args = ap.parse_args(argv)

    import snapshot
    from config import settings
    from db import SessionLocal, init_db

    init_db()
    name = args.name or settings.demo_snapshot
    with SessionLocal() as db:
        try:
            r = snapshot.load_snapshot(db, name, reset=not args.keep_old)
        except snapshot.SnapshotError as e:
            print(f"Demo reset failed: {e.message}")
            for p in e.details or []:
                print(f"  {p}")
            return 2
    print(f"Demo ready: snapshot '{name}' loaded as case {r['case_id']} "
          f"({len(r['integrity'])} files, hashes ok, no Gemini calls).")
    if r["removed_case_ids"]:
        print(f"Removed {len(r['removed_case_ids'])} earlier demo copies.")
    print(f"Open http://localhost:3000/cases/{r['case_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
