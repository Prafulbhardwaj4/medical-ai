"""Step 7 check: the super admin hospital endpoints, end to end through the real API (temporary SQLite database).
Create (free trial and paid), list/filter, warnings, hospital page, change plan, extend, renew, start trial, analytics."""
import os, sys, tempfile
from datetime import timedelta

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/check.db"
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "check-superadmin-secret-key-0123456789abcdef")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from app.main import app
from app.database import Base, engine, SessionLocal
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.credits import HospitalWallet
from app.models.subscription_payment import SubscriptionPayment
from app.services import subscription_billing as sb
from app.utils.auth import get_current_doctor
from app.utils.plan_seed import seed_plans
from app.utils.timezone import now_ist_naive

Base.metadata.create_all(bind=engine)
db = SessionLocal()
seed_plans(db)
root = Doctor(name="Root", title="Mr", email="root@x.test", phone="9999999999", specialization="", clinic_name="SK",
              hashed_password="x", role=UserRole.super_admin)
db.add(root); db.commit()
actor = {"doc": root}
app.dependency_overrides[get_current_doctor] = lambda: db.get(Doctor, actor["doc"].id)
c = TestClient(app)
now = now_ist_naive()
day = lambda n: (now + timedelta(days=n)).strftime("%Y-%m-%d")


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def err(r, code=400):
    assert r.status_code == code and r.json().get("detail"), (r.status_code, r.text)
    return r.json()["detail"]


# only the super admin may use these
nurse = Doctor(name="N", title="Ms", email="n@x.test", phone="9999999998", specialization="", clinic_name="x", hashed_password="x", role=UserRole.nurse)
db.add(nurse); db.commit()
actor["doc"] = nurse
assert c.get("/admin/sa/hospitals").status_code == 403
actor["doc"] = root

# catalog comes from the plan tables
cat = ok(c.get("/admin/sa/hospitals/catalog"))
assert [t["facility_type"] for t in cat] == ["clinic", "nursing_home", "hospital"]
nh = next(t for t in cat if t["facility_type"] == "nursing_home")
assert nh["included_doctors"] == 3 and nh["max_doctors"] == 4 and nh["max_beds"] == 15
assert next(p for p in nh["plans"] if p["code"] == "consultation")["variants"][1]["price_year1"] == 194999

# 1. free trial: needs only type, state, city (and a name)
t = ok(c.post("/admin/sa/hospitals", json={"is_trial": True, "name": "Trial Clinic", "facility_type": "clinic", "state": "Haryana", "city": "Ambala"}), 201)
assert t["is_trial"] and t["document"] is None and t["code"].startswith("SK")
th = db.get(Hospital, t["id"])
assert th.plan_id and th.doctors_allowed == 1 and (th.trial_ends_at - th.trial_started_at).days == 7
w = db.query(HospitalWallet).filter_by(hospital_id=th.id).one()
assert w.pool_total_units == 1000 * 60 and w.scribe_mode == "dictation"

# 2. a paid hospital needs company details first; then a Bill of Supply is issued
body = {"name": "Paid NH", "facility_type": "nursing_home", "state": "Haryana", "city": "Panipat", "plan_code": "consultation",
        "doctors": 4, "plan_start_date": day(0), "payment_mode": "bank_transfer", "payment_reference": "UTR1"}
assert "company" in err(c.post("/admin/sa/hospitals", json=body)).lower()
assert db.query(Hospital).count() == 1                                   # nothing half-created
sb.save_company_settings(db, {"company_name": "ScribeKare", "company_address": "12 Tech Park, Ambala", "company_state": "Haryana", "company_pan": "ABCDE1234F"}, root)
err(c.post("/admin/sa/hospitals", json={**body, "doctors": 5}))          # more than included + 1
err(c.post("/admin/sa/hospitals", json={**body, "plan_start_date": None}))
p = ok(c.post("/admin/sa/hospitals", json=body), 201)
assert p["document"]["kind"] == "bill_of_supply" and p["document"]["number"].startswith("SKB/")
ph = db.get(Hospital, p["id"]); db.refresh(ph)
pay = db.query(SubscriptionPayment).filter_by(hospital_id=ph.id).one()
assert pay.amount == 194999 and pay.year_number == 1 and ph.doctors_allowed == 4
assert (ph.plan_end_date - ph.plan_start_date).days in (365, 366)
w = db.query(HospitalWallet).filter_by(hospital_id=ph.id).one()
assert w.pool_total_units == 80000 * 60 and w.scribe_mode == "consultation"

# 3. list, filters, counts
lst = ok(c.get("/admin/sa/hospitals"))
assert lst["total"] == 2 and lst["counts"] == {"trial": 1, "active": 1}
row = next(r for r in lst["items"] if r["id"] == ph.id)
assert row["plan_name"] == "Nursing Home Consultation" and row["credits_left"] == 80000 and row["doctors_allowed"] == 4 and row["status"] == "active"
assert ok(c.get("/admin/sa/hospitals", params={"status": "trial"}))["total"] == 1
assert ok(c.get("/admin/sa/hospitals", params={"facility_type": "nursing_home"}))["total"] == 1
assert ok(c.get("/admin/sa/hospitals", params={"q": "panipat"}))["total"] == 1

# 4. warnings: ending soon, low credits, top-up request
ph.plan_end_date = now + timedelta(days=10)
w.pool_remaining_units = 5000 * 60
db.commit()
from app.models.credits import TopupRequest
from app.models.plan import TopupPack
pack = db.query(TopupPack).filter_by(scribe_mode="consultation", size_key="small").one()
db.add(TopupRequest(hospital_id=ph.id, requested_by=root.id, pack_id=pack.id, credits=pack.credits, price=pack.price)); db.commit()
wr = ok(c.get("/admin/sa/hospitals/warnings"))
item = next(i for i in wr["items"] if i["id"] == ph.id)
kinds = {i["kind"] for i in item["issues"]}
assert {"plan_ending", "low_credits", "topup_request"} <= kinds

# 5. the hospital page
page = ok(c.get(f"/admin/sa/hospitals/{ph.id}"))
assert page["info"]["name"] == "Paid NH" and page["plan"]["limits"]["doctors"] == 4 and page["topup_request"]["credits"] == 2000
assert page["credits"]["included"] and page["documents"][0]["kind"] == "bill_of_supply"
assert set(page["usage"]) >= {"credits_by_day", "credits_by_doctor", "consultations_by_day", "visits_by_day", "staff_by_role"}
assert ok(c.patch(f"/admin/sa/hospitals/{ph.id}", json={"name": "Paid Nursing Home", "gstin": "06ABCDE1234F1Z5"}))["name"] == "Paid Nursing Home"
err(c.patch(f"/admin/sa/hospitals/{ph.id}", json={"gstin": "BAD"}))
assert ok(c.get(f"/admin/sa/hospitals/{ph.id}"))["info"]["gstin"] == "06ABCDE1234F1Z5"
assert c.get("/admin/sa/hospitals/9999").status_code == 404

# 6. change plan: doctors within the limits, accounts must fit
admins = [Doctor(name=f"D{i}", title="Dr", email=f"d{i}@x.test", phone=f"98000000{i:02d}", specialization="", clinic_name="x", hashed_password="x",
                 role=UserRole.doctor, hospital_id=ph.id, is_active=True) for i in range(4)]
db.add_all(admins); db.commit()
err(c.post(f"/admin/sa/hospitals/{ph.id}/change-plan", json={"doctors": 3}))       # 4 doctor accounts are active
admins[0].is_active = False; db.commit()
w_before = db.query(HospitalWallet).filter_by(hospital_id=ph.id).one().pool_total_units
ok(c.post(f"/admin/sa/hospitals/{ph.id}/change-plan", json={"doctors": 3}))
db.refresh(ph); assert ph.doctors_allowed == 3
err(c.post(f"/admin/sa/hospitals/{ph.id}/change-plan", json={"doctors": 3}))        # nothing to change
ok(c.post(f"/admin/sa/hospitals/{ph.id}/change-plan", json={"plan_code": "dictation"}))   # a new plan = a fresh pool
db.expire_all(); w = db.query(HospitalWallet).filter_by(hospital_id=ph.id).one()
assert w.scribe_mode == "dictation" and w.pool_total_units == 216000 * 60
err(c.post(f"/admin/sa/hospitals/{ph.id}/change-plan", json={"facility_type": "clinic", "plan_code": "basic"}))   # too many doctors/roles for a clinic
err(c.post(f"/admin/sa/hospitals/{th.id}/change-plan", json={"doctors": 2}))        # trial: use Renew

# 7. extend: a trial that ended and was deactivated
th.trial_ends_at = now - timedelta(days=1); th.is_active = False; th.deactivation_reason = "trial_ended"; db.commit()
err(c.post(f"/admin/sa/hospitals/{th.id}/extend", json={"days": 1, "reason": "x"}), 422)   # reason too short
assert "too short" in err(c.post(f"/admin/sa/hospitals/{th.id}/extend", json={"days": 1, "reason": "demo going well"}))
r = ok(c.post(f"/admin/sa/hospitals/{th.id}/extend", json={"to_date": day(5), "reason": "demo going well"}))
assert r["is_active"] is True
err(c.post(f"/admin/sa/hospitals/{th.id}/extend", json={"reason": "no date"}))

# 8. renew: new year from the old end date, Year 2 price by default, old credits expire, a new bill
ph.plan_end_date = now + timedelta(days=5); db.commit()
old_end = ph.plan_end_date
rn = ok(c.post(f"/admin/sa/hospitals/{ph.id}/renew", json={"payment_mode": "upi", "payment_reference": "UPI9"}))
assert rn["document"]["number"].endswith("/0002") and rn["amount"] == 113999.0
db.expire_all(); ph = db.get(Hospital, ph.id)
assert ph.plan_year_number == 2 and ph.plan_start_date.date() == old_end.date() and ph.plan_end_notice_sent_at is None
pays = db.query(SubscriptionPayment).filter_by(hospital_id=ph.id).order_by(SubscriptionPayment.id).all()
assert len(pays) == 2 and pays[1].year_number == 2
nh_dict = next(t for t in cat if t["facility_type"] == "nursing_home")
dict_variant = next(p for p in nh_dict["plans"] if p["code"] == "dictation")["variants"][0]    # 3 doctors
assert pays[1].amount == dict_variant["price_year2"] == 113999
w = db.query(HospitalWallet).filter_by(hospital_id=ph.id).one()
assert w.pool_remaining_units == 216000 * 60
big = ok(c.post(f"/admin/sa/hospitals/{ph.id}/renew", json={"year_number": 1, "amount": 100000, "start_date": day(400)}))
assert big["amount"] == 100000
err(c.post(f"/admin/sa/hospitals/{ph.id}/renew", json={"year_number": 3}))

# 9. trial hospital starts a paid plan; a hospital that paid cannot start a trial
ok(c.post(f"/admin/sa/hospitals/{th.id}/renew", json={"plan_code": "plus", "doctors": 1, "start_date": day(0), "payment_mode": "cash"}))
db.expire_all(); th = db.get(Hospital, th.id)
assert th.is_trial is False and th.is_active and th.plan_year_number == 1
assert "paid before" in err(c.post(f"/admin/sa/hospitals/{th.id}/start-trial"))
fresh = ok(c.post("/admin/sa/hospitals", json={"is_trial": True, "name": "Trial Two", "facility_type": "hospital", "state": "Punjab", "city": "Patiala"}), 201)

# 10. analytics
an = ok(c.get("/admin/sa/hospitals/analytics"))
assert len(an["revenue_by_month"]) == 12 and an["totals"]["hospitals"] == 3 and an["totals"]["collected"] > 0
assert an["hospitals_by_type"].get("nursing_home") == 1 and sum(an["hospitals_by_status"].values()) == 3
print("STEP 7 OK")