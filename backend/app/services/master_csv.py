"""CSV export and import of the master lists. All or nothing: one bad row saves nothing."""
import csv
import io

from fastapi import HTTPException

from app.models.master_medicine import MasterMedicine
from app.models.master_test import MasterTest
from app.services.import_common import norm_strength_key
from app.services.master_catalog_service import (MasterMedicineIn, MasterTestIn, clean_medicine_payload,
                                                 clean_test_payload)
from app.utils.master_catalog import clean_text, norm_name

COLUMNS = {"medicines": ["generic_name", "brand_names", "strength", "form", "schedule", "verified", "category",
                         "gst_percent", "pack_size"],
           "tests": ["name", "aliases", "category"]}
MAX_ROWS = 5000
_FORMULA = ("=", "+", "-", "@")


def _cell(value) -> str:
    value = "" if value is None else str(value)
    return "'" + value if value.startswith(_FORMULA) else value  # never a live formula in Excel


def export_csv(db, kind: str) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS[kind])
    if kind == "tests":
        for t in db.query(MasterTest).order_by(MasterTest.name):
            w.writerow([_cell(v) for v in (t.name, t.aliases, t.category)])
    else:
        for m in db.query(MasterMedicine).order_by(MasterMedicine.display_name):
            w.writerow([_cell(v) for v in (m.generic_name, m.brand_names, m.strength, m.dosage_form,
                                           m.schedule.upper(), "yes" if m.verified else "no", m.category,
                                           int(m.gst_percent) if m.gst_percent is not None else "", m.default_pack_size)])
    return out.getvalue()


def _medicine_row(db, row, existing):
    key = (norm_name(row["generic_name"]), norm_strength_key(row["strength"]), norm_name(row["form"]))
    old = existing.get(key)
    solid = norm_name(row["form"]) in ("tablet", "capsule")

    def pick(column, attr, default):
        return row.get(column) or (getattr(old, attr) if old else default)

    verified = row.get("verified", "").lower()
    if verified not in ("", "yes", "no"):
        raise ValueError("verified must be yes or no")
    data = clean_medicine_payload(MasterMedicineIn(
        generic_name=row["generic_name"], strength=row["strength"], dosage_form=row["form"],
        schedule=pick("schedule", "schedule", "h"), brand_names=pick("brand_names", "brand_names", ""),
        category=pick("category", "category", ""), gst_percent=float(pick("gst_percent", "gst_percent", 5)),
        default_pack_size=int(pick("pack_size", "default_pack_size", 10 if solid else 1)),
        default_billing_mode=old.default_billing_mode if old else ("per_pack" if solid else "per_unit"),
        hsn_code=old.hsn_code if old else "3004"))
    if verified:
        data["verified"] = verified == "yes"
    else:  # a changed schedule has to be checked again
        data["verified"] = bool(old and old.verified and old.schedule == data["schedule"])
    return key, old, data


def _test_row(db, row, existing):
    key = norm_name(row["name"])
    old = existing.get(key)
    data = clean_test_payload(MasterTestIn(test_name=row["name"], category=row.get("category") or (old.category if old else ""),
                                           aliases=row.get("aliases") or (old.aliases if old else "")))
    return key, old, {k: data[k] for k in ("name", "category", "aliases")}


def import_csv(db, kind: str, content: bytes, dry_run: bool = True) -> dict:
    """Adds and updates. Never deletes or deactivates."""
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        rows = [{(k or "").strip().lower(): clean_text(v).lstrip("'") for k, v in r.items() if k} for r in reader]
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(status_code=400, detail="Save the file as CSV UTF-8 and upload it again.")
    required = ["name"] if kind == "tests" else ["generic_name", "strength", "form"]
    if not rows or any(c not in rows[0] for c in required):
        raise HTTPException(status_code=400, detail=f"The file needs rows and these columns: {', '.join(required)}")
    if len(rows) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"At most {MAX_ROWS} rows per file. Nothing was saved.")

    if kind == "tests":
        model, build = MasterTest, _test_row
        existing = {t.name_norm: t for t in db.query(MasterTest)}
    else:
        model, build = MasterMedicine, _medicine_row
        existing = {(norm_name(m.generic_name), norm_strength_key(m.strength), norm_name(m.dosage_form)): m
                    for m in db.query(MasterMedicine)}
    plan, errors, seen = [], [], set()
    for number, row in enumerate(rows, start=2):
        try:
            key, old, data = build(db, row, existing)
            if key in seen:
                raise ValueError("listed twice in this file")
            seen.add(key)
            plan.append((old, data))
        except HTTPException as e:
            errors.append(f"Row {number}: {e.detail}")
        except (ValueError, TypeError) as e:
            errors.append(f"Row {number}: {e}")
    if errors:
        raise HTTPException(status_code=400, detail="Nothing was saved. " + " | ".join(errors[:15]))

    counts = {"to_create": 0, "to_update": 0, "unchanged": 0}
    for old, data in plan:
        changes = data if old is None else {k: v for k, v in data.items() if (getattr(old, k) or "") != (v or "")}
        counts["to_create" if old is None else "to_update" if changes else "unchanged"] += 1
        if not dry_run:
            if old is None:
                db.add(model(is_active=True, **data))
            else:
                for field, value in changes.items():
                    setattr(old, field, value)
    return counts