"""Import the customer's Google Sheets ERP export.

Usage (dry run, rolls back):  python -m scripts.import_gsheet path/to/export.xlsx --as-user admin
Write to the database:        python -m scripts.import_gsheet path/to/export.xlsx --as-user admin --commit
"""

import argparse
import json
import sys

import openpyxl
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import User
from app.services.erp.gsheet_import import Importer


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("xlsx")
    parser.add_argument("--as-user", required=True, help="username recorded as creator of imported rows")
    parser.add_argument("--commit", action="store_true", help="write changes; default is a dry run")
    args = parser.parse_args()
    wb = openpyxl.load_workbook(args.xlsx, data_only=True, read_only=True)
    db = SessionLocal()
    try:
        actor = db.scalar(select(User).where(User.username == args.as_user))
        if actor is None:
            print(f"User {args.as_user!r} not found.", file=sys.stderr)
            return 2
        result = Importer(db, wb, actor).run()
        if args.commit:
            db.commit()
        else:
            db.rollback()
        result["mode"] = "committed" if args.commit else "dry run (rolled back)"
        print(json.dumps(result, indent=2, default=str))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
