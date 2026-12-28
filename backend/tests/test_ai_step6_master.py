"""Step 6: unverified schedules never show, CSV round trip, seed data is valid."""
import pytest
from fastapi import HTTPException

from app.models.hospital_medicine import HospitalMedicine
from app.models.master_medicine import MasterMedicine
from app.models.master_test import MasterTest
from app.services import master_catalog_service as svc
from app.services.master_csv import export_csv, import_csv
from app.utils.schedules import apply_schedules
from plan_helpers import plan_kwargs
from scripts.master_data_extra import EXTRA_MEDICINES, EXTRA_TESTS

HEAD = "generic_name,brand_names,strength,form,schedule,verified\n"


def test_every_seed_row_is_valid_and_unique():
    meds = [svc.clean_medicine_payload(svc.MasterMedicineIn(**m)) for m in EXTRA_MEDICINES]
    tests = [svc.clean_test_payload(svc.MasterTestIn(**t)) for t in EXTRA_TESTS]
    assert len({(m["generic_name"], m["strength"], m["dosage_form"]) for m in meds}) == len(meds) > 150
    assert len({t["name"].lower() for t in tests}) == len(tests) > 80
    assert not any("verified" in m for m in EXTRA_MEDICINES)


def test_unverified_shows_rx_verify_until_checked(db, make_hospital):
    h = make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic"))
    import_csv(db, "medicines", (HEAD + "Testol,Brando,5mg,Tablet,H1,no\n").encode(), dry_run=False)
    db.commit()
    assert apply_schedules(db, h.id, [{"name": "Testol"}])[0]["schedule"] == "rx_verify"
    master = db.query(MasterMedicine).filter_by(generic_name="Testol").one()
    db.add(HospitalMedicine(hospital_id=h.id, generic_name="Testol", schedule="h1", master_medicine_id=master.id))
    db.commit()
    assert apply_schedules(db, h.id, [{"name": "Testol"}])[0]["schedule"] == "rx_verify"  # a copy is no proof
    import_csv(db, "medicines", (HEAD + "Testol,,5mg,Tablet,H1,yes\n").encode(), dry_run=False)
    db.commit()
    assert apply_schedules(db, h.id, [{"name": "Brando"}])[0]["schedule"] == "h1"
    assert "Testol,Brando,5mg,Tablet,H1,yes" in export_csv(db, "medicines")


def test_csv_is_all_or_nothing_and_dry_run_saves_nothing(db):
    good = "name,aliases,category\nZed Test,ZT,Other\n"
    assert import_csv(db, "tests", good.encode())["to_create"] == 1
    assert not db.query(MasterTest).filter_by(name="Zed Test").first()
    with pytest.raises(HTTPException):
        import_csv(db, "tests", (good + "Chest X-Ray,,Imaging\n").encode(), dry_run=False)
    assert not db.query(MasterTest).filter_by(name="Zed Test").first()


def test_csv_routes_are_super_admin_only(client, db, make_hospital, make_user, auth_headers):
    doc = make_user(make_hospital("Clinic", **plan_kwargs(db, "clinic", "basic")), "doctor")
    assert client.get("/superadmin/master/csv/medicines", headers=auth_headers(doc)).status_code == 403