"""Online (portal) appointments: doctor slots, patient booking, arrival, payment at the desk, then the normal visit."""
from datetime import datetime

from app.models.checkin import Checkin
from app.models.doctor_slot import DoctorSlot
from app.models.portal import Appointment, PatientAccount, PatientProfileLink

from . import clock
from .client import PortalApi


def save_slot_templates(S, ctx, day):
    """Each doctor's weekly pattern (done by the doctors themselves; the admin does it for the main doctor)."""
    for i, drow in enumerate(ctx.doctor_rows):
        api = ctx.apis["admin"][0] if i == 0 else ctx.doctors[i]
        api.post("/doctor-slots/template", {
            "doctor_id": drow.id, "weekdays": [0, 1, 2, 3, 4, 5],
            "morning_times": ["10:00", "10:30", "11:00", "11:30"], "afternoon_times": ["15:00", "15:30", "16:00"], "evening_times": [],
            "capacity_mode": "same", "capacity_same": 2})


def portal_link(S, ctx, person):
    pid = person.reg.get(ctx.id)
    if not pid:
        return None, None
    link = S.db.query(PatientProfileLink).filter(PatientProfileLink.patient_id == pid).first()
    if not link:
        return None, None
    return S.db.query(PatientAccount).get(link.account_id), link


def book_and_visit(S, ctx, person, day):
    """Patient books from the portal in the morning for a slot later today, arrives, pays at reception and is seen."""
    acct, link = portal_link(S, ctx, person)
    if not acct:
        return False
    rng = S.rng
    clock.set_time(day.replace(hour=8, minute=rng.randint(5, 40)))
    slots = S.db.query(DoctorSlot).filter(DoctorSlot.hospital_id == ctx.id, DoctorSlot.slot_date == day.date(),
                                          DoctorSlot.booked_count < DoctorSlot.capacity).all()
    slots = [s for s in slots if s.doctor_id in ctx.present_ids and int(s.slot_time[:2]) >= 10]
    if not slots:
        return False
    slot = rng.choice(slots)
    slot_id, slot_time, doc_id = slot.id, slot.slot_time, slot.doctor_id
    api = PortalApi(acct)
    out = api.post("/portal/appointments", {"profile_link_id": link.id, "hospital_id": ctx.id, "slot_id": slot_id, "type": "scheduled",
                                            "notes": "Booked online", "use_saved_address": False})
    if not out:
        return False
    appt_id = out["id"]
    if rng.random() < .1:                       # patient cancels before the visit
        api.post(f"/portal/appointments/{appt_id}/cancel", {})
        return True
    hh, mm = (int(x) for x in slot_time.split(":"))
    clock.set_time(day.replace(hour=hh, minute=mm))
    clock.tick(minutes=-rng.randint(0, 8))
    rec = S.pick(ctx.apis["receptionist"])
    base = f"/portal-appointments-staff/{appt_id}"
    if not rec.post(f"{base}/arrived-before-payment"):
        return False
    clock.tick(minutes=2)
    fee = float(next(r.consultation_fee for r in ctx.doctor_rows if r.id == doc_id) or 400)
    if not rec.post(f"{base}/collect-payment", {"payment_method": rng.choice(["cash", "upi"]), "fee_amount": fee}):
        return False
    rec.post(f"{base}/mark-arrived")
    ck = S.db.query(Checkin).filter(Checkin.portal_appointment_id == appt_id).first()
    if not ck:
        return False
    cid, token = ck.id, ck.token_number
    nurse_row = next((r for r in ctx.staff.get("nurse", []) if r.id == ck.nurse_id), None)
    nurse_name = nurse_row.name if nurse_row else None
    di = next(i for i, r in enumerate(ctx.doctor_rows) if r.id == doc_id)
    if not ck.is_paid:
        rec.patch(f"/patients/checkin/{cid}/mark-paid", {"payment_method": "upi"})
    S.opd_visit(ctx, person, di, followup=rng.random() < .3, appointment_checkin=(cid, token, nurse_name))
    return True