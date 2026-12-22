"""Cross-hospital patient transfers (referral -> acknowledge -> departure -> emergency intake at the other hospital) and one rejection."""
from . import clock, clinical
from .flows import Person


def transfer(S, src, dst, day, reject=False):
    """Moves one in-patient from `src` to `dst`. Returns True when something happened."""
    rng = S.rng
    stays = [s for s in src.active_admissions if (day.date() - s["start"]).days >= 1 and s["reason"][2] >= 3]
    if not stays or "referral" not in dst.roles_allowed.union({"referral"}):
        return False
    stay = rng.choice(stays)
    token, person = stay["token"], stay["person"]
    clock.set_time(day.replace(hour=14, minute=rng.randint(0, 40)))
    nurse = S.pick(src.apis["nurse"])
    note = f"{stay['reason'][0]}. Needs higher level care and specialist review. Urgency: semi-urgent."
    r = nurse.post(f"/admissions/{token}/refer", {"to_hospital_id": dst.id, "clinical_note": note})
    if not r:
        return False
    rid = r["referral_id"]
    dst_rec = S.pick(dst.apis["receptionist"])
    clock.tick(minutes=15)
    dst_rec.post(f"/referrals/{rid}/acknowledge")
    if reject:
        clock.tick(minutes=10)
        if dst_rec.post(f"/referrals/{rid}/reject", {"rejection_note": "No ICU bed available at the moment. Please try another centre."}):
            return True
        return False
    clock.tick(minutes=30)
    src_rec = S.pick(src.apis["receptionist"])
    if not src_rec.post(f"/admissions/{token}/collect-balance", {"payment_method": "upi"}):
        return False
    clock.tick(minutes=10)
    body = {"discharge_type": "referral_transfer", "discharge_summary": f"Transferred to {dst.name}. {stay['reason'][1]}",
            "discharge_diagnosis": stay["reason"][0], "condition_at_discharge": "Stable for transfer by ambulance",
            "follow_up_instructions": "Further care at the receiving hospital."}
    if not src_rec.post(f"/admissions/{token}/discharge", body):
        return False
    src.active_admissions.remove(stay)
    clock.tick(minutes=rng.randint(40, 80))
    doc_i = rng.randrange(len(dst.doctors))
    em = dst_rec.post("/admissions/emergency", {"name": person.name, "approx_age": person.age, "approx_gender": person.gender,
                                                "reason": f"Transfer from {src.name}: {stay['reason'][0]}", "doctor_id": dst.doctor_rows[doc_i].id,
                                                "deposit_amount": 8000.0, "deposit_payment_method": "upi", "referral_id": rid})
    if em:
        person.reg[dst.id] = em["patient_id"]
        dst.active_admissions.append({"token": em["admission_id"], "pid": em["patient_id"], "doc_idx": doc_i, "reason": stay["reason"], "start": clock.now().date(),
                                      "los": stay["reason"][2], "ward": "emergency", "meds": False, "tests": False, "topup": False, "person": person})
    return True