import json
from datetime import datetime as dt, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor, UserRole
from app.models.doctor_slot import DoctorSlot
from app.models.doctor_availability import DoctorAvailabilityTemplate, DoctorUnavailability
from app.schemas.portal import SaveTemplateIn, TemplateOut, SlotOut, MarkUnavailableIn
from app.utils.auth import get_current_doctor
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/doctor-slots", tags=["doctor-slots"])

MANAGER_ROLES = {UserRole.admin, UserRole.super_admin, UserRole.receptionist}
REGEN_WINDOW_DAYS = 60


def _resolve_target_doctor(body_doctor_id, current_doctor, db: Session) -> Doctor:
    if current_doctor.role == UserRole.doctor:
        return current_doctor
    if current_doctor.role not in MANAGER_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage doctor availability")
    if not body_doctor_id:
        raise HTTPException(status_code=400, detail="doctor_id is required")
    doctor = db.query(Doctor).filter(Doctor.id == body_doctor_id, Doctor.hospital_id == current_doctor.hospital_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found in your hospital")
    return doctor


def _require_slot_manager(current_doctor: Doctor) -> None:
    """Only doctors (own records) and manager roles may touch slot/leave records."""
    if current_doctor.role != UserRole.doctor and current_doctor.role not in MANAGER_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to manage doctor availability")


# ---------- Template (persistent weekly pattern) ----------

@router.get("/template", response_model=TemplateOut)
def get_template(doctor_id: int = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    target = _resolve_target_doctor(doctor_id, current_doctor, db)
    t = db.query(DoctorAvailabilityTemplate).filter(DoctorAvailabilityTemplate.doctor_id == target.id).first()
    if not t:
        return TemplateOut(
            exists=False, weekdays=[0, 1, 2, 3, 4, 5],
            morning_times=[], afternoon_times=[], evening_times=[], custom_windows={},
            capacity_mode="same", capacity_same=1, capacity_morning=1, capacity_afternoon=1, capacity_evening=1,
        )
    return TemplateOut(
        exists=True, weekdays=json.loads(t.weekdays),
        morning_times=json.loads(t.morning_times), afternoon_times=json.loads(t.afternoon_times), evening_times=json.loads(t.evening_times),
        custom_windows=json.loads(t.custom_windows or "{}"),
        capacity_mode=t.capacity_mode, capacity_same=t.capacity_same,
        capacity_morning=t.capacity_morning, capacity_afternoon=t.capacity_afternoon, capacity_evening=t.capacity_evening,
    )


@router.post("/template", response_model=list[SlotOut])
def save_template(body: SaveTemplateIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    target = _resolve_target_doctor(body.doctor_id, current_doctor, db)

    if not body.weekdays:
        raise HTTPException(status_code=400, detail="Select at least one day of the week")
    if not body.morning_times and not body.afternoon_times and not body.evening_times:
        raise HTTPException(status_code=400, detail="Select at least one time slot")

    spans = []
    for slot_time in set(body.morning_times + body.afternoon_times + body.evening_times):
        try:
            parsed = dt.strptime(slot_time, "%H:%M")
            length = int((body.custom_windows or {}).get(slot_time) or 60)
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="Times must be in HH:MM format")
        start = parsed.hour * 60 + parsed.minute
        cap = body.capacity_same
        if body.capacity_mode == "per_period":
            cap = max((c for times, c in ((body.morning_times, body.capacity_morning),
                                          (body.afternoon_times, body.capacity_afternoon),
                                          (body.evening_times, body.capacity_evening)) if slot_time in times))
        if length < cap * 4:
            raise HTTPException(status_code=400, detail=f"The {slot_time} slot is {length} minutes, so it allows at most {length // 4} patients (4 minutes each)")
        spans.append((start, start + length))
    spans.sort()
    if any(later[0] < earlier[1] for earlier, later in zip(spans, spans[1:])):
        raise HTTPException(status_code=400, detail="Time slots cannot overlap")

    t = db.query(DoctorAvailabilityTemplate).filter(DoctorAvailabilityTemplate.doctor_id == target.id).first()
    if not t:
        t = DoctorAvailabilityTemplate(doctor_id=target.id, hospital_id=target.hospital_id)
        db.add(t)

    t.weekdays = json.dumps(body.weekdays)
    t.morning_times = json.dumps(body.morning_times)
    t.afternoon_times = json.dumps(body.afternoon_times)
    t.evening_times = json.dumps(body.evening_times)
    t.custom_windows = json.dumps(body.custom_windows or {})
    t.capacity_mode = body.capacity_mode
    t.capacity_same = body.capacity_same
    t.capacity_morning = body.capacity_morning
    t.capacity_afternoon = body.capacity_afternoon
    t.capacity_evening = body.capacity_evening
    t.updated_at = now_ist_naive()
    db.commit()

    return _regenerate_from_template(db, target, body)


def _regenerate_from_template(db: Session, target: Doctor, body: SaveTemplateIn) -> list[DoctorSlot]:
    """Wipes and rebuilds future UNBOOKED slots from the template. Booked
    slots (booked_count > 0) are never touched, so existing bookings stay
    valid even if the doctor changes their pattern afterward."""
    today = now_ist_naive().date()
    window_end = today + timedelta(days=REGEN_WINDOW_DAYS)

    db.query(DoctorSlot).filter(
        DoctorSlot.doctor_id == target.id,
        DoctorSlot.slot_date >= today, DoctorSlot.slot_date <= window_end,
        DoctorSlot.booked_count == 0,
    ).delete(synchronize_session=False)
    # NOT committed here on purpose — kept in the same transaction as the
    # inserts below, so if anything fails, the delete rolls back too and we
    # never leave the doctor with slots wiped and nothing rebuilt in their place.
    db.flush()

    if not target.is_active:
        db.commit()  # an inactive doctor gets no new slots (unbooked ones were just cleared)
        return []

    unavailable_dates = {
        u.date for u in db.query(DoctorUnavailability).filter(
            DoctorUnavailability.doctor_id == target.id,
            DoctorUnavailability.date >= today, DoctorUnavailability.date <= window_end,
        ).all()
    }

    # Slots that already have real bookings were deliberately left alone by
    # the delete above. The regenerated pattern must skip these exact
    # (date, time) pairs too, or it tries to INSERT a second row into the
    # same (doctor_id, slot_date, slot_time) unique slot and crashes.
    booked_slots = {
        (s.slot_date, s.slot_time): s for s in db.query(DoctorSlot).filter(
            DoctorSlot.doctor_id == target.id,
            DoctorSlot.slot_date >= today, DoctorSlot.slot_date <= window_end,
            DoctorSlot.booked_count > 0,
        ).all()
    }
    booked_keys = set(booked_slots.keys())
    _now_hhmm = now_ist_naive().strftime("%H:%M")

    def capacity_for(period: str) -> int:
        if body.capacity_mode == "per_period":
            return {"morning": body.capacity_morning, "afternoon": body.capacity_afternoon, "evening": body.capacity_evening}[period]
        return body.capacity_same

    DEFAULT_WINDOW_MINUTES = 60  # the on-screen label of every slot is a 1-hour window (e.g. 10:00 - 11:00)

    def _minutes_between(t1: str, t2: str) -> int:
        d1 = dt.strptime(t1, "%H:%M")
        d2 = dt.strptime(t2, "%H:%M")
        return int((d2 - d1).total_seconds() // 60)

    periods = {"morning": body.morning_times, "afternoon": body.afternoon_times, "evening": body.evening_times}
    created = []
    for offset in range(REGEN_WINDOW_DAYS + 1):
        current_date = today + timedelta(days=offset)
        if current_date.weekday() not in body.weekdays or current_date in unavailable_dates:
            continue
        # slot_time is unique per (doctor, date) regardless of which period
        # it's filed under — the same HH:MM picked in two different periods
        # (e.g. a stray custom time colliding with another period's preset)
        # used to reach the INSERT twice and blow up on the unique
        # constraint. Track what's already been queued for this date and
        # skip a repeat rather than crashing the whole save.
        times_seen_today = set()
        for period, times in periods.items():
            cap = capacity_for(period)
            sorted_times = sorted(times)
            for idx, t in enumerate(sorted_times):
                if t in times_seen_today:
                    continue
                times_seen_today.add(t)
                if current_date == today and t <= _now_hhmm:
                    continue  # never recreate a slot whose start time has already passed today
                if t in (body.custom_windows or {}) and body.custom_windows[t]:
                    window = int(body.custom_windows[t])  # explicit From/To duration wins over any inferred gap
                elif idx + 1 < len(sorted_times):
                    window = _minutes_between(t, sorted_times[idx + 1])
                    if window <= 0 or window > DEFAULT_WINDOW_MINUTES:
                        window = DEFAULT_WINDOW_MINUTES  # never longer than the window shown on screen
                else:
                    window = DEFAULT_WINDOW_MINUTES
                if (current_date, t) in booked_keys:
                    # keep existing bookings, but let capacity and length follow the new template
                    _bs = booked_slots[(current_date, t)]
                    _bs.capacity = max(cap, _bs.booked_count)
                    _bs.window_minutes = max(window, _bs.capacity * 4)  # never under 4 minutes each
                    continue  # an already-booked slot occupies this exact date/time
                slot = DoctorSlot(
                    doctor_id=target.id, hospital_id=target.hospital_id,
                    slot_date=current_date, slot_time=t, period=period, capacity=cap,
                    window_minutes=window,
                )
                db.add(slot)
                created.append(slot)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Couldn't save availability — it conflicts with an existing booked slot. Please refresh and try again."
        )
    return created


@router.get("/mine", response_model=list[SlotOut])
def my_slots(date: str, doctor_id: int = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    target = _resolve_target_doctor(doctor_id, current_doctor, db)
    try:
        slot_date = dt.strptime(date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")
    return db.query(DoctorSlot).filter(
        DoctorSlot.doctor_id == target.id, DoctorSlot.slot_date == slot_date
    ).order_by(DoctorSlot.slot_time).all()


@router.get("/preview")
def preview_slots(date: str, doctor_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Slot preview for reception: one doctor of the user's own hospital, one day. A day the doctor is on leave
    shows no slots."""
    target = _resolve_target_doctor(doctor_id, current_doctor, db)
    try:
        slot_date = dt.strptime(date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")
    if db.query(DoctorUnavailability.id).filter(
        DoctorUnavailability.doctor_id == target.id, DoctorUnavailability.date == slot_date
    ).first():
        return {"on_leave": True, "message": "Doctor on leave on this day", "slots": []}
    rows = db.query(DoctorSlot).filter(
        DoctorSlot.doctor_id == target.id, DoctorSlot.hospital_id == current_doctor.hospital_id,
        DoctorSlot.slot_date == slot_date,
    ).order_by(DoctorSlot.slot_time).all()
    return {
        "on_leave": False, "message": None,
        "slots": [{
            "id": s.id, "slot_date": s.slot_date.isoformat(), "slot_time": s.slot_time, "period": s.period,
            "capacity": s.capacity, "booked_count": s.booked_count,
        } for s in rows],
    }


@router.delete("/{slot_id}")
def delete_slot(slot_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    _require_slot_manager(current_doctor)
    slot = db.query(DoctorSlot).filter(DoctorSlot.id == slot_id).first()
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    if current_doctor.role == UserRole.doctor and slot.doctor_id != current_doctor.id:
        raise HTTPException(status_code=403, detail="Not your slot")
    if current_doctor.role != UserRole.super_admin and slot.hospital_id != current_doctor.hospital_id:
        raise HTTPException(status_code=403, detail="Not your hospital")
    if slot.booked_count > 0:
        raise HTTPException(status_code=400, detail="Cannot delete a slot that already has bookings")
    db.delete(slot)
    db.commit()
    return {"message": "Slot deleted"}


# ---------- Unavailability (doctor marked absent for a date) ----------

@router.post("/unavailable")
def mark_unavailable(body: MarkUnavailableIn, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    target = _resolve_target_doctor(body.doctor_id, current_doctor, db)
    try:
        the_date = dt.strptime(body.date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")

    existing = db.query(DoctorUnavailability).filter(
        DoctorUnavailability.doctor_id == target.id, DoctorUnavailability.date == the_date
    ).first()
    if existing:
        return {"message": "Already marked unavailable for this date"}

    db.add(DoctorUnavailability(doctor_id=target.id, hospital_id=target.hospital_id, date=the_date, reason=body.reason))

    # Remove only unbooked future slots for that date — booked ones surface via /affected instead.
    db.query(DoctorSlot).filter(
        DoctorSlot.doctor_id == target.id, DoctorSlot.slot_date == the_date, DoctorSlot.booked_count == 0
    ).delete(synchronize_session=False)
    db.commit()
    return {"message": "Marked unavailable"}


@router.delete("/unavailable/{unavailability_id}")
def unmark_unavailable(unavailability_id: int, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    _require_slot_manager(current_doctor)
    row = db.query(DoctorUnavailability).filter(DoctorUnavailability.id == unavailability_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    if current_doctor.role == UserRole.doctor and row.doctor_id != current_doctor.id:
        raise HTTPException(status_code=403, detail="Not your record")
    if current_doctor.role != UserRole.super_admin and row.hospital_id != current_doctor.hospital_id:
        raise HTTPException(status_code=404, detail="Not found")
    _doc_id = row.doctor_id
    db.delete(row)
    db.commit()

    # mark_unavailable deleted that day's unbooked slots: rebuild from the saved weekly template.
    _t = db.query(DoctorAvailabilityTemplate).filter(DoctorAvailabilityTemplate.doctor_id == _doc_id).first()
    _target = db.query(Doctor).filter(Doctor.id == _doc_id).first()
    if _t and _target:
        _body = SaveTemplateIn(
            doctor_id=_target.id,
            weekdays=json.loads(_t.weekdays),
            morning_times=json.loads(_t.morning_times),
            afternoon_times=json.loads(_t.afternoon_times),
            evening_times=json.loads(_t.evening_times),
            custom_windows=json.loads(_t.custom_windows or "{}"),
            capacity_mode=_t.capacity_mode,
            capacity_same=_t.capacity_same,
            capacity_morning=_t.capacity_morning,
            capacity_afternoon=_t.capacity_afternoon,
            capacity_evening=_t.capacity_evening,
        )
        _regenerate_from_template(db, _target, _body)
    return {"message": "Unavailability removed"}


@router.get("/unavailable")
def list_unavailable(doctor_id: int = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    target = _resolve_target_doctor(doctor_id, current_doctor, db)
    today = now_ist_naive().date()
    rows = db.query(DoctorUnavailability).filter(
        DoctorUnavailability.doctor_id == target.id, DoctorUnavailability.date >= today
    ).order_by(DoctorUnavailability.date).all()
    return [{
        "id": r.id, "date": r.date.isoformat(), "reason": r.reason,
        "mass_reschedule_triggered_at": r.mass_reschedule_triggered_at.isoformat() if r.mass_reschedule_triggered_at else None,
    } for r in rows]


@router.get("/unavailable/{date}/affected-appointments")
def affected_appointments(date: str, doctor_id: int = None, current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """Paid appointments that were already booked before the doctor was
    marked unavailable — these need manual staff handling (reschedule,
    reassign, or refund), since we don't auto-cancel a paid booking."""
    from app.models.portal import Appointment, AppointmentStatus

    target = _resolve_target_doctor(doctor_id, current_doctor, db)
    try:
        the_date = dt.strptime(date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")

    start = dt.combine(the_date, dt.min.time())
    end = start + timedelta(days=1)

    appts = db.query(Appointment).filter(
        Appointment.doctor_id == target.id,
        Appointment.payment_status == "paid",
        Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed]),
        Appointment.requested_time >= start, Appointment.requested_time < end,
    ).all()

    result = []
    for a in appts:
        name = a.profile_link.patient.name if a.profile_link and a.profile_link.patient else "Unknown patient"
        result.append({"appointment_id": a.id, "patient_name": name, "requested_time": a.requested_time.isoformat()})
    return result


@router.post("/unavailable/{unavailability_id}/trigger-mass-reschedule")
def trigger_mass_reschedule(
    unavailability_id: int,
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    """Notifies every affected paid booking's patient and lets them
    self-serve a new slot with the same doctor, fee carrying over — no
    reception approval needed, since the hospital already caused this."""
    from app.models.portal import Appointment, AppointmentStatus

    _require_slot_manager(current_doctor)
    row = db.query(DoctorUnavailability).filter(DoctorUnavailability.id == unavailability_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    if current_doctor.role == UserRole.doctor and row.doctor_id != current_doctor.id:
        raise HTTPException(status_code=403, detail="Not your record")
    if current_doctor.role != UserRole.super_admin and row.hospital_id != current_doctor.hospital_id:
        raise HTTPException(status_code=404, detail="Not found")

    start = dt.combine(row.date, dt.min.time())
    end = start + timedelta(days=1)

    appts = db.query(Appointment).filter(
        Appointment.doctor_id == row.doctor_id,
        Appointment.payment_status == "paid",
        Appointment.status.in_([AppointmentStatus.booked, AppointmentStatus.confirmed]),
        Appointment.requested_time >= start, Appointment.requested_time < end,
    ).all()

    for a in appts:
        a.mass_reschedule_notice = True

    row.mass_reschedule_triggered_at = now_ist_naive()
    row.mass_reschedule_triggered_by = current_doctor.id
    db.commit()

    return {"message": f"Reschedule notice sent for {len(appts)} affected booking(s)", "count": len(appts)}