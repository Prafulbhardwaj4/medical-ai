"""One real-world flow per function. Every step goes through the app's own endpoints."""
import random
from datetime import timedelta

from app.models.checkin import Checkin
from app.models.hospital import Hospital
from app.models.test_catalog import TestCatalogItem
from app.utils import credit_engine

from . import clock, clinical
from .client import Api, FAILS
from .people import People

MASTER_PARAMS = {}


def _master_params():
    if not MASTER_PARAMS:
        from scripts.master_data_tests import MASTER_TESTS
        for t in MASTER_TESTS:
            MASTER_PARAMS[t["test_name"]] = t.get("parameters", [])
    return MASTER_PARAMS


class Person:
    """A real individual. The same person can be registered at several hospitals; each hospital only holds its own record."""
    def __init__(self, name, gender, age, phone, blood):
        self.name, self.gender, self.age, self.phone, self.blood = name, gender, age, phone, blood
        self.reg = {}            # hospital_id -> patient_id
        self.portal_account = None
        self.last_visit = {}     # hospital_id -> date


class Sim:
    def __init__(self, db, people, seed):
        self.db = db
        self.pe = people
        self.rng = random.Random(seed)
        self.persons = []
        self.params = _master_params()

    # ---------- people ----------
    def new_person(self, min_age=1, max_age=85):
        g = self.rng.choice(["Male", "Female"])
        age = self.rng.choices([self.rng.randint(1, 12), self.rng.randint(13, 30), self.rng.randint(31, 55), self.rng.randint(56, 82)], [12, 24, 40, 24])[0]
        age = min(max(age, min_age), max_age)
        p = Person(self.pe.name(g), g, age, self.pe.phone(), self.pe.blood_group())
        self.persons.append(p)
        return p

    def family_member(self, base):
        """Same phone number as an existing person (spouse / child / parent)."""
        g = self.rng.choice(["Male", "Female"])
        age = self.rng.randint(2, 14) if base.age > 28 else self.rng.randint(50, 75)
        p = Person(self.pe.name(g), g, age, base.phone, self.pe.blood_group())
        p.name = p.name.split()[0] + " " + base.name.split()[-1]
        self.persons.append(p)
        return p

    def register(self, ctx, person):
        if ctx.id in person.reg:
            return person.reg[ctx.id]
        rec = self.pick(ctx.apis["receptionist"])
        body = {"name": person.name, "phone": person.phone, "age": person.age, "gender": person.gender,
                "blood_group": person.blood, "address": f"{self.rng.randint(1, 480)}, {self.rng.choice(['Sector 12', 'Model Town', 'Civil Lines', 'Green Park', 'Ashok Nagar', 'Rajendra Nagar'])}, {ctx.city}",
                "force": True}
        r = rec.post("/patients/", body)
        if not r:
            return None
        person.reg[ctx.id] = r["id"]
        return r["id"]

    def pick(self, seq):
        return self.rng.choice(seq)

    # ---------- OPD ----------
    def choose_case(self, ctx, person, followup):
        pool = [c for c in clinical.CASES
                if (person.age < 14) == (c[0] == "Child fever") and not (person.age < 30 and c[0] in ("Diabetes follow-up", "Blood pressure"))]
        if person.age < 14:
            pool = [c for c in clinical.CASES if c[0] in ("Child fever", "Cough and cold", "Fever", "Loose motions", "Skin rash")]
        case = clinical.FOLLOWUP_CASE if followup else self.rng.choice(pool)
        meds = [m for m in case[3]]
        tests = [t for t in case[4]] if ("lab" in ctx.roles_allowed) else []
        return case, meds, tests

    def opd_visit(self, ctx, person, doc_idx, followup=False, appointment_checkin=None, admit_reason=None, skip_vitals=False, refer_to_idx=None):
        rng = self.rng
        pid = self.register(ctx, person)
        if not pid:
            return None
        doc, drow = ctx.doctors[doc_idx], ctx.doctor_rows[doc_idx]
        rec = self.pick(ctx.apis["receptionist"])
        case, meds, tests = self.choose_case(ctx, person, followup)
        fee = float(drow.consultation_fee or 400)

        if appointment_checkin:
            cid, token, nurse_name = appointment_checkin
        else:
            c = rec.post(f"/patients/{pid}/checkin", {"issue_category": case[0], "doctor_id": drow.id, "consultation_fee": fee, "test_fee": 0}, quiet=False)
            if not c:
                return None
            cid, token, nurse_name = c["checkin_id"], c["token_number"], c.get("nurse_name")
            clock.tick(minutes=1)
            rec.patch(f"/patients/checkin/{cid}/mark-paid", {"payment_method": rng.choice(["cash", "upi", "upi", "card"])})
        clock.tick(minutes=rng.randint(3, 12))

        nurse = self.nurse_for(ctx, nurse_name)
        if nurse and not skip_vitals:
            nurse.post(f"/nurses/vitals/{cid}", {"data": clinical.vitals_for(rng, person.age, fever=case[0] in ("Fever", "Child fever"))})
        clock.tick(minutes=rng.randint(5, 25))

        doc.post(f"/consultations/start/{pid}")
        d = doc.post(f"/consultations/draft/{pid}")
        if not d:
            return None
        cons = d["consultation_id"]
        med_items = [{"name": g, "brand_name": "", "dosage": s, "frequency": f, "duration": f"{days} days", "schedule": "otc" if g in ("Paracetamol", "Cetirizine", "Ibuprofen") else "controlled",
                      "times_per_day": float(tpd), "duration_days": days} for (g, s, f, tpd, days) in meds]
        if not med_items:   # the app needs at least one medicine line to confirm; a mild supportive one
            med_items = [{"name": "Paracetamol", "brand_name": "", "dosage": "500mg", "frequency": "Only if needed", "duration": "2 days", "schedule": "otc", "times_per_day": 1.0, "duration_days": 2}]
        test_rows = [ctx.test_map[t] for t in tests if t in ctx.test_map]
        update = {"chief_complaint": case[1], "diagnosis": case[2], "vitals": {}, "medicines": med_items,
                  "tests": [t.name for t in test_rows], "advice": case[5], "followup": case[6]}
        doc.patch(f"/consultations/update/{cons}", update)
        clock.tick(minutes=rng.randint(4, 12))
        conf = doc.post(f"/consultations/confirm/{cons}", {"recommended_test_ids": [t.id for t in test_rows],
                                                          "test_priorities": {t.id: "routine" for t in test_rows}})
        if not conf:
            return None
        self.bill_scribe(ctx, drow, cons)

        if admit_reason:
            doc.post("/admissions/referrals", {"patient_id": pid, "reason": admit_reason})
        if refer_to_idx is not None:
            r = doc.post(f"/patients/{pid}/refer?to_doctor_id={ctx.doctor_rows[refer_to_idx].id}", {"note": f"Please review for {case[2].lower()}; needs {ctx.doctor_rows[refer_to_idx].specialization} opinion."})
            if r:
                new = self.db.query(Checkin).filter(Checkin.token_number == r["token_number"]).first()
                if new:
                    clock.tick(minutes=self.rng.randint(8, 25))
                    self.opd_visit(ctx, person, refer_to_idx, followup=False, appointment_checkin=(new.id, new.token_number, None), skip_vitals=True)

        clock.tick(minutes=rng.randint(3, 10))
        if test_rows:
            rec.post(f"/patients/{pid}/collect-test-payment", {"payment_method": rng.choice(["cash", "upi"])})
            self.run_lab(ctx, pid, person)
        if "pharmacy" in ctx.roles_allowed and rng.random() < .88 and not admit_reason:
            ph = self.pick(ctx.apis["pharmacy"])
            clock.tick(minutes=rng.randint(2, 8))
            if ph.post(f"/pharmacy/prescription/{conf['token_number']}/collect-payment", {"payment_method": rng.choice(["cash", "upi", "card"])}):
                clock.tick(minutes=2)
                ph.post(f"/pharmacy/prescription/{conf['token_number']}/dispense")
        if not admit_reason:
            clock.tick(minutes=2)
            rec.post(f"/billing/checkins/{cid}/finalize-invoice", quiet=True)
        person.last_visit[ctx.id] = clock.now().date()
        return {"checkin_id": cid, "consultation_id": cons, "patient_id": pid, "token": token, "doctor_row": drow,
                "doc_idx": doc_idx, "person": person, "signer": person.name if person.age >= 18 else "Parent / guardian of " + person.name}

    def nurse_for(self, ctx, nurse_name):
        if not ctx.apis.get("nurse"):
            return None
        if nurse_name:
            for api, row in zip(ctx.apis["nurse"], ctx.staff["nurse"]):
                if nurse_name.endswith(row.name):
                    return api
        return ctx.apis["nurse"][0]

    def run_lab(self, ctx, pid, person):
        from app.models.test_order import TestOrder
        lab = self.pick(ctx.apis["lab"])
        orders = self.db.query(TestOrder).filter(TestOrder.patient_id == pid, TestOrder.hospital_id == ctx.id, TestOrder.status == "paid").all()
        ids = [(o.id, o.test_name) for o in orders]
        for oid, name in ids:
            clock.tick(minutes=self.rng.randint(5, 20))
            lab.patch(f"/lab/orders/{oid}/status", {"status": "sample_collected"})
        clock.tick(minutes=self.rng.randint(30, 90))
        for oid, name in ids:
            res = clinical.result_for(self.rng, name, self.params.get(name, []), person.gender)
            if lab.post(f"/lab/orders/{oid}/result", {"results": res}):
                lab.patch(f"/lab/orders/{oid}/status", {"status": "result_entered"})
                clock.tick(minutes=self.rng.randint(2, 10))   # entering the result also releases it

    def bill_scribe(self, ctx, drow, cons_id):
        if ctx.scribe_mode == "none":
            return
        secs = self.rng.randint(40, credit_engine.DICTATION_CAP_SECONDS) if ctx.scribe_mode == "dictation" else self.rng.randint(240, 720)
        h = self.db.query(Hospital).get(ctx.id)
        credit_engine.bill_seconds(self.db, h, secs, doctor_id=drow.id, consultation_id=cons_id, reason="recording", now=clock.now())
        self.db.commit()