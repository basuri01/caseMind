"""Demo snapshots from the command line (run from backend/ with the venv active).

    python scripts/snapshot.py list
    python scripts/snapshot.py export <case_id> <name> [--overwrite]
    python scripts/snapshot.py import <name> [--reset]
    python scripts/snapshot.py verify <name>

export writes snapshots/<name>/ (all rows, original files, processed outputs, SHA-256 of each).
import loads it as a new case with new ids: no Gemini call, integrity checked before and after copying.
The server does not need to be running; if it is, the case appears there at once (same database).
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
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    e = sub.add_parser("export")
    e.add_argument("case_id")
    e.add_argument("name")
    e.add_argument("--overwrite", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("name")
    i.add_argument("--reset", action="store_true", help="delete earlier cases loaded from this snapshot first")
    v = sub.add_parser("verify")
    v.add_argument("name")
    args = ap.parse_args(argv)

    import snapshot
    from config import settings
    from db import SessionLocal, init_db

    init_db()
    with SessionLocal() as db:
        try:
            if args.cmd == "list":
                items = snapshot.list_snapshots(db)
                if not items:
                    print(f"No snapshots in {settings.snapshots_dir}")
                for s in items:
                    if not s["ok"]:
                        print(f"{s['name']}: BROKEN: {s['error']}")
                        continue
                    print(f"{s['name']}{' (default)' if s['is_default'] else ''}: {s['title']} | "
                          f"{s['file_count']} files, {s['finding_count']} findings, report: {s['has_report']}, "
                          f"saved {s['created_at']}, loaded copies: {len(s['loaded_case_ids'])}")
            elif args.cmd == "export":
                m = snapshot.export_case(db, args.case_id, args.name, overwrite=args.overwrite)
                print(f"Saved snapshot '{args.name}' to {settings.snapshots_dir / args.name}: "
                      f"{len(m['files'])} files, {m['counts']['findings']} findings, "
                      f"{len(m['processed'])} processed outputs")
            elif args.cmd == "import":
                r = snapshot.load_snapshot(db, args.name, reset=args.reset)
                print(f"Loaded snapshot '{args.name}' as case {r['case_id']} "
                      f"({len(r['integrity'])} files, all hashes ok; no Gemini calls)")
                if r["removed_case_ids"]:
                    print(f"Removed earlier copies: {', '.join(r['removed_case_ids'])}")
            else:
                d, m, data = snapshot.read_snapshot(args.name)
                problems = snapshot.verify_snapshot(d, m, data)
                for p in problems:
                    print(f"PROBLEM: {p}")
                print("OK: every hash matches" if not problems else f"{len(problems)} problem(s)")
                return 1 if problems else 0
        except snapshot.SnapshotError as err:
            print(f"Error: {err.message}")
            for p in err.details or []:
                print(f"  {p}")
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
