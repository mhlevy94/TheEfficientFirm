"""Create the schema and load the seed data (the Google Sheet export and default settings).

Usage:
    DATABASE_URL="postgresql://..." python scripts/import_seed.py
    DATABASE_URL="postgresql://..." python scripts/import_seed.py --firms ~/firms.csv
    DATABASE_URL="postgresql://..." python scripts/import_seed.py --reset   # wipe and reload

Safe to re-run: firms already in the database (matched by name) are skipped.
The app also runs this on first launch when the database is empty.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.seed import seed  # noqa: E402


def url() -> str:
    u = os.environ["DATABASE_URL"]
    for prefix in ("postgres://", "postgresql://"):
        if u.startswith(prefix):
            return "postgresql+psycopg://" + u[len(prefix):]
    return u


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="drop all tables first")
    ap.add_argument("--firms", help="path to a firms CSV to import (kept outside the repo)")
    args = ap.parse_args()
    csv_text = Path(args.firms).read_text(encoding="utf-8-sig") if args.firms else None
    added = seed(sa.create_engine(url()), reset=args.reset, firms_csv=csv_text)
    print(f"Schema ready. Added {added} firms.")


if __name__ == "__main__":
    main()
