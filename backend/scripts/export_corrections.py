"""Prints the doctors' corrections as JSON lines, to turn into golden cases:  python scripts/export_corrections.py
Names and phone numbers are masked, but free text can still hold personal details. Read before sharing."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal  # noqa: E402  (not app.main: this script must not change the database)

db = SessionLocal()
for r in db.execute(text("SELECT mode, field, ai_value, doctor_value FROM ai_corrections ORDER BY id")):
    print(json.dumps({"mode": r.mode, "field": r.field, "ai": r.ai_value, "doctor": r.doctor_value}, ensure_ascii=False))
db.close()