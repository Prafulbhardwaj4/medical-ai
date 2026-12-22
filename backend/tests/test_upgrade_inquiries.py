"""Upgrade inquiries: admin sends straight to the super admin; other staff go to the admin first, who sends on or dismisses."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.models.notification import Notification
from app.models.plan import Plan
from app.models.upgrade_request import UpgradeRequest
from app.routers import upgrade
from app.utils.auth import get_current_doctor
from app.utils.plan_seed import seed_plans


def _client(db, user):
    app = FastAPI()
    app.include_router(upgrade.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_doctor] = lambda: user
    return TestClient(app)


def _clinic(db, make_hospital):
    seed_plans(db)
    plan = db.query(Plan).filter_by(facility_type="clinic", code="basic").first()
    return make_hospital(facility_type="clinic", plan_id=plan.id, doctors_allowed=1)


def test_catalog_has_features_and_no_prices(db, make_hospital, make_user):
    h = _clinic(db, make_hospital)
    data = _client(db, make_user(h, "receptionist")).get("/upgrade/catalog").json()
    assert [t["facility_type"] for t in data["types"]] == ["clinic", "nursing_home", "hospital"]
    assert data["current"] == {"facility_type": "clinic", "plan_code": "basic"}
    assert "price" not in str(data).lower() and "₹" not in str(data)
    clinic = data["types"][0]
    assert {p["code"] for p in clinic["plans"]} == {"basic", "plus", "dictation", "consultation"}
    assert any("Lab portal" in f for p in clinic["plans"] for f in p["features"])


def test_admin_inquiry_goes_straight_to_super_admin(db, make_hospital, make_user):
    h = _clinic(db, make_hospital)
    admin = make_user(h, "admin")
    c = _client(db, admin)
    r = c.post("/upgrade/inquiry", json={"facility_type": "nursing_home", "plan_code": "dictation", "message": "Call us"})
    assert r.status_code == 200 and r.json()["status"] == "new"
    assert c.post("/upgrade/inquiry", json={"facility_type": "nursing_home", "plan_code": "dictation"}).status_code == 400  # duplicate
    assert c.post("/upgrade/inquiry", json={"facility_type": "nursing_home", "plan_code": "nope"}).status_code == 400
    assert c.post("/upgrade/inquiry", json={"facility_type": "enterprise"}).status_code == 200


def test_staff_inquiry_waits_for_admin_who_forwards_it(db, make_hospital, make_user):
    h = _clinic(db, make_hospital)
    admin, nurse = make_user(h, "admin"), make_user(h, "nurse")
    r = _client(db, nurse).post("/upgrade/inquiry", json={"facility_type": "clinic", "plan_code": "plus"}).json()
    assert r["status"] == "awaiting_admin"
    note = db.query(Notification).filter_by(source_key=f"upgrade_inquiry:{r['id']}").one()
    assert note.link_type == "upgrade" and note.link_id == r["id"] and note.target_doctor_id is None
    assert _client(db, nurse).get("/upgrade/pending").status_code == 403           # only the admin sees the waiting list
    ac = _client(db, admin)
    assert [p["id"] for p in ac.get("/upgrade/pending").json()] == [r["id"]]
    assert ac.post(f"/upgrade/{r['id']}/forward").status_code == 200
    req = db.query(UpgradeRequest).get(r["id"])
    assert req.status == "new" and req.forwarded_by_id == admin.id and req.requested_by_id == nurse.id
    assert ac.get("/upgrade/pending").json() == []
    assert ac.post(f"/upgrade/{r['id']}/forward").status_code == 404                # cannot be sent twice


def test_admin_can_dismiss_a_staff_inquiry(db, make_hospital, make_user):
    h = _clinic(db, make_hospital)
    admin, nurse = make_user(h, "admin"), make_user(h, "nurse")
    r = _client(db, nurse).post("/upgrade/inquiry", json={"facility_type": "hospital", "plan_code": "basic"}).json()
    assert _client(db, admin).post(f"/upgrade/{r['id']}/dismiss").status_code == 200
    assert db.query(UpgradeRequest).get(r["id"]).status == "closed"