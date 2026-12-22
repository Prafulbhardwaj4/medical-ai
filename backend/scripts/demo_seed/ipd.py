"""Wards, admissions, daily ward care and discharge (nursing homes and hospitals only)."""
from datetime import timedelta

from app.models.admission import Admission, AdmissionMedicationOrder
from app.models.hospital_medicine import HospitalMedicine
from app.models.test_order import TestOrder

from . import clock, clinical


def setup_wards(ctx):
    admin = ctx.apis["admin"][0]
    plan = {"nursing_home": ["general", "private"], "hospital": ["general", "private", "icu"]}.get(ctx.facility, [])
    ctx.wards = {}
    for key in plan:
        name, cat, daily, dep, rooms, icu = clinical.WARD_PLAN[key]
        if ctx.facility == "nursing_home":
            rooms = clinical.NH_BEDS[key]
        wt = admin.post("/admissions/ward-types", {"name": name, "daily_charge": daily, "default_deposit": dep, "is_icu": icu, "category": cat})
        if not wt:
            continue
        for rno, beds in rooms:
            admin.post(f"/admissions/ward-types/{wt['id']}/rooms", {"room_number": rno, "room_name": f"{name} {rno}",
                                                                   "room_type": "private" if cat == "private" else "general",
                                                                   "daily_charge": daily if cat == "private" else None, "beds_count": beds})
        ctx.wards[key] = {"id": wt["id"], "deposit": dep}
    em = admin.post("/admissions/ward-types", {"name": "Emergency Ward", "daily_charge": 1800.0, "default_deposit": 5000.0, "category": "general", "is_emergency_ward": True})
    if em:
        admin.post(f"/admissions/ward-types/{em['id']}/rooms", {"room_number": "ER-1", "room_name": "Emergency Ward ER-1", "room_type": "general", "beds_count": 2})
        ctx.wards["emergency"] = {"id": em["id"], "deposit": 5000.0}


def free_bed(rec, ward_id):
    beds = rec.get(f"/admissions/ward-types/{ward_id}/beds") or []
    free = [b["label"] for b in beds if not b["occupied"]]
    return free[0] if free else None


def admit(S, ctx, info, reason_row):
    """info = result of opd_visit; the doctor has already sent the patient for admission."""
    rng = S.rng
    rec = S.pick(ctx.apis["receptionist"])
    choices = [k for k in ("general", "private", "icu") if k in ctx.wards]
    weights = {"general": 70, "private": 25, "icu": 5}
    rng.shuffle(choices)
    key = rng.choices(choices, [weights[k] for k in choices])[0]
    for k in [key] + [c for c in choices if c != key]:
        bed = free_bed(rec, ctx.wards[k]["id"])
        if bed:
            key = k
            break
    else:
        return None
    clock.tick(minutes=rng.randint(10, 30))
    dep = ctx.wards[key]["deposit"]
    r = rec.post("/admissions", {"patient_id": info["patient_id"], "ward_type_id": ctx.wards[key]["id"], "bed_number": bed,
                                 "diagnosis": reason_row[0], "admitting_doctor_id": info["doctor_row"].id,
                                 "deposit_amount": dep, "deposit_payment_method": rng.choice(["cash", "upi", "card"]),
                                 "admission_type": "planned", "admission_date": clock.now().isoformat()})
    if not r:
        return None
    token = r["id"]
    rec.post(f"/admissions/{token}/consents", {"consent_type": "general", "signer_name": info["signer"], "witness_name": rng.choice(ctx.staff["receptionist"]).name})
    if rng.random() < .35:
        rec.post(f"/admissions/{token}/consents", {"consent_type": rng.choice(["procedure", "anaesthesia", "blood_transfusion"]), "signer_name": info["signer"],
                                                   "signed_by_guardian": False})
    stay = {"token": token, "pid": info["patient_id"], "doc_idx": info["doc_idx"], "reason": reason_row, "start": clock.now().date(),
            "los": reason_row[2] + rng.randint(0, 2), "ward": key, "meds": False, "tests": False, "topup": False, "person": info["person"]}
    ctx.active_admissions.append(stay)
    return stay


def _admission_row(S, token):
    return S.db.query(Admission).filter(Admission.public_token == token).first()


def ward_round(S, ctx, day, today):
    """Runs once per day for every current in-patient; discharges those whose stay has ended."""
    rng = S.rng
    nurses, rec = ctx.apis["nurse"], S.pick(ctx.apis["receptionist"])
    for stay in list(ctx.active_admissions):
        age_days = (day.date() - stay["start"]).days
        token = stay["token"]
        doc = ctx.doctors[stay["doc_idx"]]
        nurse = S.pick(nurses)
        # morning round
        clock.set_time(day.replace(hour=9, minute=rng.randint(0, 40)))
        if age_days > 0 or True:
            nurse.post(f"/admissions/{token}/vitals", {"data": clinical.vitals_for(rng, stay["person"].age, fever=age_days == 0 and rng.random() < .4)})
            doc.post(f"/admissions/{token}/progress-notes", {"note": _note(rng, stay, age_days)})
        row = _admission_row(S, token)
        if not stay["meds"]:
            _order_meds(S, ctx, doc, stay, token)
        clock.set_time(day.replace(hour=11, minute=rng.randint(0, 40)))
        _pharmacy_send(S, ctx, row.id if row else None)
        for oid in _active_med_orders(S, row.id if row else None):
            nurse.post(f"/admissions/{token}/medications/{oid}/administer", {"notes": "Given as ordered"})
        if age_days == 1 and not stay["tests"] and "lab" in ctx.apis and ctx.test_map:
            _order_test(S, ctx, doc, stay, token, row.id)
        if age_days >= 1 and rng.random() < .6:
            rec.post(f"/admissions/{token}/charges", {"charge_type": rng.choice(["procedure", "other"]), "description": rng.choice(["Dressing and nursing procedure", "Nebulisation", "Oxygen therapy", "Physiotherapy session", "Catheter care"]),
                                                      "amount": float(rng.choice([250, 400, 600, 800, 1200])), "quantity": 1})
        if age_days >= 2 and not stay["topup"] and stay["los"] > 3 and rng.random() < .5:
            tr = rec.post(f"/admissions/{token}/topup-requests", {"requested_amount": 5000.0, "reason": "Running bill is above the deposit"})
            if tr:
                rid = tr.get("id") or tr.get("request_id")
                if rid:
                    rec.post(f"/admissions/{token}/topup-requests/{rid}/collect", {"payment_method": rng.choice(["cash", "upi"])})
            stay["topup"] = True
        # evening vitals
        clock.set_time(day.replace(hour=18, minute=rng.randint(0, 40)))
        nurse.post(f"/admissions/{token}/vitals", {"data": clinical.vitals_for(rng, stay["person"].age)})
        # discharge
        if age_days >= stay["los"] and (day.date() < today.date() or rng.random() < .5):
            discharge(S, ctx, stay, day)


def _note(rng, stay, age_days):
    if age_days == 0:
        return f"Admitted with {stay['reason'][0].lower()}. Examined, investigations and treatment started."
    return rng.choice(["Stable, afebrile. Taking oral feeds. Continue current treatment.", "Improving. Vitals within normal limits. Plan to continue antibiotics.",
                       "Complaints reduced, urine output adequate. Review reports tomorrow.", "Comfortable overnight. Wound/dressing clean and dry."])


def _order_meds(S, ctx, doc, stay, token):
    rng = S.rng
    meds = S.db.query(HospitalMedicine).filter(HospitalMedicine.hospital_id == ctx.id, HospitalMedicine.is_active == True).all()  # noqa: E712
    pick = [m for m in meds if m.generic_name in ("Ceftriaxone", "Paracetamol", "Pantoprazole", "Ondansetron", "Amoxicillin + Clavulanic Acid", "Salbutamol")]
    rng.shuffle(pick)
    batch = f"b{stay['pid']}{token[:4]}"
    for m in pick[:3]:
        doc.post(f"/admissions/{token}/medications", {"medicine_id": m.id, "medicine_name": m.generic_name, "units": rng.choice([1, 2, 3]), "order_batch_id": batch})
    stay["meds"] = True


def _active_med_orders(S, admission_id):
    if not admission_id:
        return []
    return [o.id for o in S.db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.admission_id == admission_id,
                                                                      AdmissionMedicationOrder.is_active == True).all()]  # noqa: E712


def _pharmacy_send(S, ctx, admission_id):
    if not admission_id or "pharmacy" not in ctx.apis:
        return
    ph = S.pick(ctx.apis["pharmacy"])
    ids = [o.id for o in S.db.query(AdmissionMedicationOrder).filter(AdmissionMedicationOrder.admission_id == admission_id).all()
           if not getattr(o, "dispensed_at", None)]
    for oid in ids:
        ph.post(f"/pharmacy/admission-orders/{oid}/dispense", quiet=True)


def _order_test(S, ctx, doc, stay, token, admission_id):
    rng = S.rng
    names = [n for n in ("Complete Blood Count (CBC)", "Kidney Function Test (KFT)", "Blood Sugar (Random)", "Liver Function Test (LFT)") if n in ctx.test_map]
    if not names:
        return
    name = rng.choice(names)
    t = ctx.test_map[name]
    from app.models.test_catalog import TestCatalogItem
    fee = S.db.query(TestCatalogItem.fee).filter(TestCatalogItem.id == t.id).scalar() or 300
    doc.post(f"/admissions/{token}/tests", {"test_id": t.id, "test_name": name, "price": float(fee), "priority": "routine", "clinical_indication": stay["reason"][0]})
    stay["tests"] = True
    lab = S.pick(ctx.apis["lab"])
    clock.tick(minutes=25)
    orders = S.db.query(TestOrder).filter(TestOrder.admission_id == admission_id).all()
    for o in [(o.id, o.test_name) for o in orders if o.status in ("paid", "payment_pending", "ordered", "pending")]:
        lab.patch(f"/lab/orders/{o[0]}/status", {"status": "sample_collected"})
        clock.tick(minutes=45)
        res = clinical.result_for(rng, o[1], S.params.get(o[1], []), stay["person"].gender)
        if lab.post(f"/lab/orders/{o[0]}/result", {"results": res}):
            lab.patch(f"/lab/orders/{o[0]}/status", {"status": "result_entered"})


def discharge(S, ctx, stay, day):
    rng = S.rng
    token = stay["token"]
    doc = ctx.doctors[stay["doc_idx"]]
    rec = S.pick(ctx.apis["receptionist"])
    clock.set_time(day.replace(hour=11, minute=rng.randint(0, 50)))
    if not doc.post(f"/admissions/{token}/discharge-order"):
        return
    clock.tick(minutes=rng.randint(40, 120))
    rec.get(f"/admissions/{token}/discharge-preview")
    prev = rec.get(f"/admissions/{token}/discharge-preview") or {}
    refund = prev.get("refund_due", 0) or 0
    if not rec.post(f"/admissions/{token}/collect-balance", {"payment_method": rng.choice(["cash", "upi", "card"])}):
        return
    clock.tick(minutes=10)
    reason = stay["reason"]
    body = {"discharge_type": "planned", "discharge_summary": f"{reason[0]}. {reason[1]}",
            "course_in_hospital": reason[1], "discharge_diagnosis": reason[0], "condition_at_discharge": "Stable, afebrile, ambulant",
            "medications_on_discharge": "Oral antibiotics and analgesics for 5 days; pantoprazole 40 mg once daily before breakfast",
            "follow_up_instructions": "Review in OPD after 7 days with reports. Return immediately if fever, vomiting or breathlessness.",
            "discharging_doctor_id": ctx.doctor_rows[stay["doc_idx"]].id}
    if refund > 0:
        body["refund_channel"] = "cash"
    if rec.post(f"/admissions/{token}/discharge", body):
        ctx.active_admissions.remove(stay)