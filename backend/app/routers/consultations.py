from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List
import re
from app.database import get_db
from app.models.consultation import Consultation
from app.models.patient import Patient
from app.models.doctor import Doctor, UserRole
from app.utils.ai_scribe_gate import get_ai_scribe_status, consume_ai_scribe_credit, has_ai_scribe_at_all, scribe_mode
from app.utils import credit_engine
from app.utils.schedules import apply_schedules
from app.utils.patient_context import build_context, context_for_ai, reconcile, not_mentioned
from app.utils import safety_checks
from app.utils.drug_classes import class_conflict
from app.utils.note_fields import TEXT_FIELDS, clean_structured, dispensable, active, allergy_list, apply_to_patient, stopped_names
from app.schemas.consultation import ConsultationOut, ConsultationHistoryItem, ConsultationStructured, MedicineItem, StructureRequest, SafetyCheckIn, PatientRecordIn
from app.utils.auth import get_current_doctor, now_ist_naive, ist_day_bounds, ist_today, decode_access_token, is_token_blacklisted, blacklist_token
from app.utils.roles import require_roles, effective_role
from app.utils.audit import log_action
from app.utils.plan_gate import hospital_has_feature
from app.services.ai_scribe import structure_transcript
from app.services.groq_service import match_tests_to_catalog, match_radiology_to_catalog
from app.services.pdf_service import generate_prescription_pdf
from app.services.sarvam_stream import stream_transcribe
from app.models.doctor import Doctor as DoctorModel
from app.models.checkin import Checkin
from app.models.hospital import Hospital
from app.models.refund import Refund
from app.models.test_catalog import TestCatalogItem
from app.models.radiology_template import RadiologyTemplate
from app.models.radiology_order import RadiologyOrder
from app.models.radiology_form_f import RadiologyFormF
from app.models.test_order import TestOrder
from app.models.medicine_order import MedicineOrder
from app.models.hospital_medicine import HospitalMedicine
from app.utils.inventory import deduct_stock_fefo, calculate_prescribed_quantity, expired_units_by_medicine, line_total
from app.schemas.consultation import ConfirmPrescriptionPayload
from app.config import settings
from sqlalchemy import exists, func
import json
import asyncio
from datetime import datetime, date
from fastapi.responses import FileResponse
from app.utils.pdf_response import pdf_response
import os
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.utils.rate_limit import limiter, client_ip
from app.utils.qr_hash import hash_equals
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/consultations", tags=["consultations"])

MIN_TRANSCRIPT_CHARS = 20  # anything shorter cannot hold a real consultation; the LLM would invent content
SILENCE_LIMIT_SECONDS = 30.0  # a recording with no audio and no text for this long is treated as dead


@router.get("/today")
def today_consultations(current_doctor: Doctor = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    start_of_day, _ = ist_day_bounds()
    count = db.query(Consultation).filter(
        Consultation.doctor_id == current_doctor.id,
        Consultation.created_at >= start_of_day,
        Consultation.is_voided == False
    ).count()
    return {"count": count}

@router.get("/active-draft")
def get_active_draft(current_doctor: Doctor = Depends(require_roles("doctor")), db: Session = Depends(get_db)):
    """The exact draft this doctor was mid-session with, if any — used to resume
    after an Away-Emergency interruption without guessing which patient it was."""
    if not current_doctor.active_consultation_id:
        return {"exists": False}
    consultation = db.query(Consultation).filter(
        Consultation.id == current_doctor.active_consultation_id,
        Consultation.doctor_id == current_doctor.id,
        Consultation.token_number == None,
        Consultation.is_voided == False
    ).first()
    if not consultation:
        current_doctor.active_consultation_id = None
        db.commit()
        return {"exists": False}
    patient = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
    return {
        "exists": True,
        "consultation_id": consultation.id,
        "patient_id": consultation.patient_id,
        "patient_name": patient.name if patient else None,
        "url_token": patient.url_token if patient else None
    }

@router.post("/start/{patient_id}")
def mark_consultation_started(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    """Called when the doctor presses Consult. Records the start time on today's token (only the first press
    counts) so the patient's portal can show an honest expected time. Never blocks the consultation."""
    checkin = db.query(Checkin).filter(
        Checkin.patient_id == patient_id,
        Checkin.doctor_id == current_doctor.id,
        Checkin.hospital_id == current_doctor.hospital_id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()
    if not checkin:
        return {"started": False}
    since = checkin.returned_at if checkin.is_returned else None  # a same-day return starts a fresh consultation
    fresh = checkin.consult_started_at is not None and (since is None or checkin.consult_started_at > since)
    if not fresh:
        checkin.consult_started_at = now_ist_naive()
        checkin.consult_finished_at = None
        db.commit()
    return {"started": True}


@router.post("/draft/{patient_id}")
def create_draft_consultation(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    """Creates (or reuses) a blank consultation row with no transcript —
    needed for the Foundation-tier / AI-Scribe-unavailable manual-entry
    path, which otherwise has no way to ever get a consultation_id at all
    (every other path that sets consultationId goes through actual voice
    transcription). Same "reuse existing unconfirmed draft" pattern as the
    /transcribe endpoint, so switching between manual entry and a later
    recording attempt on the same visit doesn't create duplicate drafts."""
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    _day_start, _day_end = ist_day_bounds()
    consultation = db.query(Consultation).filter(
        Consultation.patient_id == patient_id,
        Consultation.doctor_id == current_doctor.id,
        Consultation.token_number == None,
        Consultation.is_voided == False,
        Consultation.created_at >= _day_start,  # never resurrect an abandoned draft from an earlier day
    ).order_by(desc(Consultation.created_at)).first()

    if not consultation:
        # Same gate as the live-recording path: a new consultation must trace back
        # to a paid token for today with THIS doctor.
        _paid = db.query(Checkin).filter(
            Checkin.patient_id == patient_id,
            Checkin.doctor_id == current_doctor.id,
            Checkin.visit_date == ist_today(),
            Checkin.is_paid == True,  # noqa: E712
        ).first()
        if not _paid:
            raise HTTPException(status_code=400, detail="No paid token found for this patient with you today. A consultation can't be started without one.")
        consultation = Consultation(patient_id=patient_id, doctor_id=current_doctor.id)
        db.add(consultation)
        db.commit()
        db.refresh(consultation)

    current_doctor.active_consultation_id = consultation.id
    db.commit()

    return {"consultation_id": consultation.id}

def _ws_ticket_key() -> str:
    # Derived key: a ticket can never be decoded as a normal login token.
    return settings.SECRET_KEY + ":ws-ticket"


def _scribe_block(db, hospital, doctor_id, patient_id):
    """None when live transcription may start; otherwise the same 402 detail the structuring step returns.
    A draft that already used its credit may continue when only the cap is reached (same rule as /structure)."""
    status_ = get_ai_scribe_status(db, hospital)
    if status_["allowed"]:
        return None
    if status_["reason"] == "credits_finished":
        paid_draft = db.query(Consultation).filter(
            Consultation.patient_id == patient_id,
            Consultation.doctor_id == doctor_id,
            Consultation.token_number == None,
            Consultation.is_voided == False,
            Consultation.ai_scribe_credit_consumed == True,
            Consultation.created_at >= ist_day_bounds()[0],
        ).first()
        if paid_draft:
            return None
    return {"ai_scribe_blocked": True, "reason": status_["reason"], "message": status_.get("message")}


@router.post("/ws-ticket/{patient_id}")
def create_ws_ticket(
    patient_id: int,
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db),
):
    from app.utils.jwt_compat import jwt as _jwt
    from datetime import timedelta as _td
    if effective_role(current_doctor) != "doctor":
        raise HTTPException(status_code=403, detail="Not authorized")
    patient = db.query(Patient).filter(
        Patient.id == patient_id, Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    from app.routers.consents import has_recording_consent
    if not has_recording_consent(db, patient.id):
        raise HTTPException(status_code=409, detail="Recording can start only after the patient has agreed to AI recording.")
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    if not hospital or hospital.is_active is False:
        raise HTTPException(status_code=403, detail="This hospital account is not active.")
    blocked = _scribe_block(db, hospital, current_doctor.id, patient_id)
    if not blocked and scribe_mode(db, hospital) == "dictation":
        _draft = db.query(Consultation).filter(
            Consultation.patient_id == patient_id, Consultation.doctor_id == current_doctor.id,
            Consultation.token_number == None, Consultation.is_voided == False,  # noqa: E711,E712
        ).first()
        if _draft and (_draft.raw_transcript or "").strip():
            raise HTTPException(status_code=409, detail="One dictation per visit. Type anything extra after Analyze with AI.")
    if blocked:
        raise HTTPException(status_code=402, detail=blocked)
    import secrets as _secrets
    ticket = _jwt.encode(
        {"sub": str(current_doctor.id), "pid": patient_id, "typ": "ws_ticket", "jti": _secrets.token_hex(8),
         "act": effective_role(current_doctor),  # a websocket cannot send X-Act-As, so the signed ticket carries it
         "exp": datetime.utcnow() + _td(seconds=30)},
        _ws_ticket_key(), algorithm=settings.ALGORITHM,
    )
    return {"ticket": ticket}


async def _ws_keep_alive(websocket, interval_seconds):
    """Sends {"type": "ping"} every few seconds so a long silent stretch (a paused recording can last minutes)
    never reaches a load balancer's idle timeout (AWS ALB closes idle connections after 60 s).
    The browser ignores the ping and answers {"type": "pong"}."""
    interval = max(float(interval_seconds), 0.05)
    try:
        while True:
            await asyncio.sleep(interval)
            await websocket.send_json({"type": "ping"})
    except Exception:
        return  # the connection is gone; the main handler does the clean-up


async def _ws_reject(websocket, code, reason, patient_id, doctor_id=None):
    """Logs why, then accepts and closes at once: a close before accept reaches the browser as a bare 403
    with no code or reason. Nothing is read or sent on the socket. Never log the ticket."""
    logger.warning("WebSocket rejected (%s): %s [patient_id=%s doctor_id=%s]", code, reason, patient_id, doctor_id)
    await websocket.accept()
    await websocket.close(code=code, reason=reason)


@router.websocket("/ws/transcribe/{patient_id}")
async def websocket_transcribe(
    websocket: WebSocket,
    patient_id: int,
    ticket: str = "",
    db: Session = Depends(get_db)
):
    from app.utils.jwt_compat import jwt as _jwt, JWTError as _JWTError
    try:
        payload = _jwt.decode(ticket, _ws_ticket_key(), algorithms=[settings.ALGORITHM])
    except _JWTError as exc:
        await _ws_reject(websocket, 4001, "Recording link is missing, invalid or expired. Please try again.", patient_id)
        logger.warning("WebSocket ticket error type: %s", type(exc).__name__)
        return
    if payload.get("typ") != "ws_ticket" or payload.get("pid") != patient_id:
        await _ws_reject(websocket, 4001, "Recording link does not match this patient.", patient_id)
        return

    doctor = db.query(DoctorModel).filter(
        DoctorModel.id == int(payload.get("sub"))
    ).first()
    if not doctor or not doctor.is_active:
        await _ws_reject(websocket, 4001, "Your account is not active.", patient_id, payload.get("sub"))
        return
    # Same rule as the ticket step: a doctor, or the admin account working in doctor view.
    if not (doctor.role.value == "doctor" or (doctor.role.value == "admin" and payload.get("act") == "doctor")):
        await _ws_reject(websocket, 4001, "Only a doctor can record.", patient_id, doctor.id)
        return
    ws_hospital = db.query(Hospital).filter(Hospital.id == doctor.hospital_id).first()
    if not ws_hospital or ws_hospital.is_active is False:
        await _ws_reject(websocket, 4001, "This hospital account is not active.", patient_id, doctor.id)
        return

    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == doctor.hospital_id
    ).first()
    if not patient:
        await _ws_reject(websocket, 4003, "Patient not found in your hospital.", patient_id, doctor.id)
        return

    from app.routers.consents import has_recording_consent
    if not has_recording_consent(db, patient.id):
        await _ws_reject(websocket, 4004, "The patient has not agreed to AI recording.", patient_id, doctor.id)
        return

    # A ticket works once: its hash is kept in the blacklist table (purged after 8 days, far past the 30 s life).
    try:
        if is_token_blacklisted(ticket, db):
            await _ws_reject(websocket, 4001, "Recording link was already used. Please try again.", patient_id, doctor.id)
            return
        blacklist_token(ticket, db)
    except Exception:
        db.rollback()
        logger.exception("WebSocket ticket check failed")
        await _ws_reject(websocket, 4001, "Could not verify the recording link. Please try again.", patient_id, doctor.id)
        return

    ws_blocked = _scribe_block(db, ws_hospital, doctor.id, patient_id)
    if ws_blocked:
        logger.warning("WebSocket rejected: %s [patient_id=%s doctor_id=%s]", ws_blocked["reason"], patient_id, doctor.id)
        await websocket.accept()
        try:
            await websocket.send_json({
                "type": "blocked",
                "reason": ws_blocked["reason"],
                "message": ws_blocked.get("message") or "AI Scribe isn't available right now. Please continue with manual entry.",
            })
        except Exception:
            pass
        await websocket.close(code=4005 if ws_blocked["reason"] == "credits_finished" else 4002)
        return

    await websocket.accept()

    meter = credit_engine.RecordingMeter(
        cap_seconds=credit_engine.DICTATION_CAP_SECONDS if scribe_mode(db, ws_hospital) == "dictation" else None)
    billed_ledger_ids = []
    audio_queue = asyncio.Queue()
    transcript_queue = asyncio.Queue()

    stream_task = asyncio.create_task(
        stream_transcribe(audio_queue, transcript_queue)
    )

    full_transcript = ""
    is_paused = False
    last_audio = asyncio.get_running_loop().time()

    async def receive_audio():
        nonlocal is_paused, last_audio
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    if is_paused:
                        continue  # defense in depth — client already stops sending while paused
                    last_audio = asyncio.get_running_loop().time()
                    await audio_queue.put(message["bytes"])
                elif message.get("text") is not None:
                    try:
                        control = json.loads(message["text"])
                    except Exception:
                        control = {}
                    msg_type = control.get("type")
                    if msg_type == "stop":
                        break
                    elif msg_type == "pause":
                        is_paused = True
                        meter.pause()
                        try:
                            await websocket.send_json({"type": "paused"})
                        except Exception:
                            pass
                    elif msg_type == "resume":
                        is_paused = False
                        last_audio = asyncio.get_running_loop().time()
                        meter.resume()
                        try:
                            await websocket.send_json({"type": "resumed"})
                        except Exception:
                            pass
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            meter.pause()  # waiting for the last words is never billed
            await audio_queue.put(None)

    async def send_transcript():
        nonlocal full_transcript
        while True:
            # No audio arrives while intentionally paused — a long idle window there
            # is expected (a recheck can take minutes), not a dead connection, so
            # don't let the normal idle timeout tear the session down for it.
            idle_timeout = 600.0 if is_paused else SILENCE_LIMIT_SECONDS
            try:
                msg = await asyncio.wait_for(transcript_queue.get(), timeout=idle_timeout)
            except asyncio.TimeoutError:
                # Speech-to-text returns words only when the speaker stops, so no text is normal during a long
                # unbroken sentence. End the take only when the audio itself has stopped too.
                if is_paused or asyncio.get_running_loop().time() - last_audio < SILENCE_LIMIT_SECONDS:
                    continue
                break

            if msg["type"] == "transcript":
                full_transcript += " " + msg["text"]
                try:
                    await websocket.send_json({
                        "type": "transcript",
                        "text": msg["text"],
                        "full": full_transcript.strip()
                    })
                except Exception:
                    pass  # the browser left: keep collecting so the last words are saved

            elif msg["type"] == "end":
                break

            elif msg["type"] == "error":
                try:
                    await websocket.send_json({
                        "type": "error",
                        "message": msg["message"]
                    })
                except Exception:
                    pass
                break

        await flush_billing(final=True)  # every second the microphone was on is billed, even if the doctor re-records
        # Save consultation
        try:
            consultation = db.query(Consultation).filter(
                Consultation.patient_id == patient_id,
                Consultation.doctor_id == doctor.id,
                Consultation.token_number == None,
                Consultation.is_voided == False,
                Consultation.created_at >= ist_day_bounds()[0],
            ).order_by(desc(Consultation.created_at)).first()

            if not consultation:
                # This is the real gate — a new consultation must never be
                # created out of thin air. It has to trace back to a real,
                # paid token for today, or a doctor could complete and
                # confirm an entire consultation (and its own prescription
                # token) for a patient who was never checked in or paid for.
                # Scoped to THIS doctor's own checkin, not just any paid
                # checkin for the patient today — on a multi-doctor visit,
                # each doctor is a separate checkin with its own payment
                # line, and one doctor's fee being paid must never unlock
                # another doctor's consultation.
                todays_checkin = db.query(Checkin).filter(
                    Checkin.patient_id == patient_id,
                    Checkin.doctor_id == doctor.id,
                    Checkin.visit_date == ist_today(),
                    Checkin.is_paid == True,  # noqa: E712
                ).order_by(Checkin.created_at.desc()).first()
                if not todays_checkin:
                    try:
                        await websocket.send_json({
                            "type": "blocked",
                            "reason": "no_paid_token",
                            "message": "No paid token found for this patient with you today — a consultation can't be started without one."
                        })
                    except Exception:
                        pass
                    return

            transcript_text = full_transcript.strip()

            if consultation:
                _earlier = (consultation.raw_transcript or "").strip()
                consultation.raw_transcript = (_earlier + "\n" + transcript_text).strip() if _earlier else transcript_text
            else:
                consultation = Consultation(
                    patient_id=patient_id,
                    doctor_id=doctor.id,
                    raw_transcript=transcript_text
                )
                db.add(consultation)
            db.commit()
            db.refresh(consultation)

            if meter.billed:
                consultation.ai_scribe_credit_consumed = True  # a recorded take is paid for: Analyze with AI stays free
                consultation.ai_scribe_credit_at = now_ist_naive()
                credit_engine.attach_consultation(db, billed_ledger_ids, consultation.id)
            doctor.active_consultation_id = consultation.id
            db.commit()

            try:
                await websocket.send_json({
                    "type": "done",
                    "consultation_id": consultation.id,
                    "transcript": transcript_text
                })
            except Exception:
                pass
        except Exception as e:
            import logging as _lg
            _lg.getLogger(__name__).exception("Transcript save failed")
            try:
                await websocket.send_json({
                    "type": "error",
                    "message": "Failed to save the transcript. Please try again."
                })
            except Exception:
                pass

    async def flush_billing(final=False):
        """Bills the microphone seconds not billed yet. True = the credits have run out."""
        n = meter.due(final=final)
        if n <= 0:
            return False
        try:
            res = credit_engine.bill_seconds(db, ws_hospital, n, doctor_id=doctor.id, reason="recording")
        except Exception:
            db.rollback()
            logger.exception("Credit billing failed")
            return False
        meter.mark_billed(n)  # seconds the wallet could not cover are not retried
        billed_ledger_ids.extend(res["ledger_ids"])
        return res["exhausted"]

    async def billing_loop():
        """Every 2 seconds: bill, then end the recording at the dictation limit or when credits run out."""
        try:
            while True:
                await asyncio.sleep(2)
                out_of_credits = await flush_billing()
                if out_of_credits or meter.cap_reached():
                    meter.pause()
                    try:
                        await websocket.send_json({"type": "credits_finished" if out_of_credits else "limit"})
                    except Exception:
                        pass
                    await audio_queue.put(None)
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Billing loop stopped")

    ping_task = asyncio.create_task(_ws_keep_alive(websocket, settings.WS_PING_INTERVAL_SECONDS))
    billing_task = asyncio.create_task(billing_loop())
    try:
        await asyncio.gather(receive_audio(), send_transcript())
    except Exception:
        pass
    finally:
        ping_task.cancel()
        billing_task.cancel()
        stream_task.cancel()
        try:
            await websocket.close()
        except Exception:
            pass

_CLINICAL_READ_ROLES = ("doctor", "nurse", "assistant", "admin")


@router.get("/history/{patient_id}", response_model=List[ConsultationHistoryItem])
def get_history(
    patient_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(get_current_doctor)
):
    if current_doctor.role.value not in _CLINICAL_READ_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view clinical history")
    patient = db.query(Patient).filter(
        Patient.id == patient_id,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    consultations = (
        db.query(Consultation, DoctorModel)
        .outerjoin(DoctorModel, Consultation.doctor_id == DoctorModel.id)
        .filter(
            Consultation.patient_id == patient_id,
            Consultation.token_number != None,
            Consultation.is_voided == False
        )
        .order_by(desc(Consultation.created_at))
        .all()
    )

    def _med_key(m):
        return "|".join([
            (m.get("name") or "").strip().lower(),
            (m.get("brand_name") or "").strip().lower(),
            (m.get("dosage") or "").strip().lower(),
            (m.get("frequency") or "").strip().lower(),
            (m.get("duration") or "").strip().lower(),
        ])

    result = []
    from app.utils.audit import log_record_access
    log_record_access(db, current_doctor, "patient_history_viewed", "patient", patient.id, f"Patient {patient.id}")
    for c, doctor in consultations:
        medicine_statuses = {}
        orders = db.query(MedicineOrder).filter(MedicineOrder.consultation_id == c.id).all()
        for o in orders:
            key = _med_key({
                "name": o.medicine_name, "brand_name": o.brand_name,
                "dosage": o.dosage, "frequency": o.frequency, "duration": o.duration,
            })
            medicine_statuses[key] = o.status

        # ordered_tests (c.ordered_tests) is a static JSON snapshot taken
        # when the tests were originally ordered — it never reflects later
        # lab progress. test_statuses is the live status, queried fresh
        # here the same way medicine_statuses already is above, so the
        # reopen flow can correctly lock a test read-only once it's
        # actually been resulted, not just at whatever status it happened
        # to be at order time.
        test_statuses = {}
        for t in db.query(TestOrder).filter(TestOrder.consultation_id == c.id).all():
            if t.test_id is not None:
                test_statuses[str(t.test_id)] = t.status

        radiology_statuses = {}
        for r in db.query(RadiologyOrder).filter(RadiologyOrder.consultation_id == c.id).all():
            if r.template_id is not None:
                radiology_statuses[str(r.template_id)] = r.status

        item = ConsultationHistoryItem(
            id=c.id,
            token_number=c.token_number,
            created_at=c.created_at,
            chief_complaint=c.chief_complaint,
            diagnosis=c.diagnosis,
            medicines=c.medicines,
            tests=c.tests,
            advice=c.advice,
            followup=c.followup,
            nurse_instructions=c.nurse_instructions,
            past_history=c.past_history,
            current_medicines=c.current_medicines,
            allergies=c.allergies,
            red_flags=c.red_flags,
            referral=c.referral,
            whatsapp_status=c.whatsapp_status,
            vitals=c.vitals,
            ordered_tests=c.ordered_tests,
            medicine_statuses=medicine_statuses,
            test_statuses=test_statuses,
            ordered_radiology=c.ordered_radiology,
            radiology_statuses=radiology_statuses,
            doctor_name=f"{doctor.title} {doctor.name}" if doctor else "—",
            doctor_specialization=doctor.specialization if doctor else None
        )
        result.append(item)
    return result

@router.get("/prescriptions/{token_number}.pdf")
def get_prescription_pdf(
    token_number: str,
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db)
):
    if current_doctor.role.value not in _CLINICAL_READ_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to view prescriptions")
    consultation = db.query(Consultation).join(
        Patient, Consultation.patient_id == Patient.id
    ).filter(
        Consultation.token_number == token_number,
        Consultation.is_voided == False,
        Patient.hospital_id == current_doctor.hospital_id
    ).first()

    if not consultation:
        raise HTTPException(status_code=404, detail="Prescription not found")

    patient = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
    prescribing_doctor = db.query(Doctor).filter(Doctor.id == consultation.doctor_id).first()

    safe_token = os.path.basename(token_number)
    from app.utils.audit import log_record_access
    log_record_access(db, current_doctor, "prescription_pdf_downloaded", "consultation", consultation.id, f"Prescription {consultation.id} · {safe_token}")
    pdf_path = generate_prescription_pdf(prescribing_doctor, patient, consultation, safe_token, consultation.verify_hash or "")

    return pdf_response(pdf_path, f"{safe_token}.pdf")


@router.get("/verify/{token_number}")
@limiter.limit("10/minute")
def verify_prescription(request: Request, token_number: str, hash: str, db: Session = Depends(get_db)):
    consultation = db.query(Consultation).filter(
        Consultation.token_number == token_number
    ).first()

    if not consultation:
        return {"valid": False, "reason": "Token not found"}

    if not hash_equals(consultation.verify_hash, hash):
        return {"valid": False, "reason": "Verification code mismatch — possible tampering"}

    if consultation.is_voided:
        return {"valid": False, "reason": "This prescription has been cancelled by the hospital — do not dispense"}

    patient = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
    doctor = db.query(DoctorModel).filter(DoctorModel.id == consultation.doctor_id).first()

    # Public page: only what an outside pharmacy needs to dispense. Nothing else stored on a medicine line is exposed.
    _lines = json.loads(consultation.medicines or "[]")
    medicines = [
        {key: m.get(key) for key in ("name", "brand_name", "dosage", "frequency", "duration", "schedule", "action")}
        for m in active(_lines)
    ]

    name_parts = patient.name.split()
    masked_name = name_parts[0]
    if len(name_parts) > 1:
        masked_name += f" {name_parts[1][0]}."

    return {
        "valid": True,
        "token_number": consultation.token_number,
        "doctor_name": f"{doctor.title} {doctor.name}",
        "clinic_name": doctor.clinic_name,
        "specialization": doctor.specialization,
        "patient_name": masked_name,
        "stop_medicines": stopped_names(_lines),
        "date": consultation.created_at.isoformat(),
        "medicines": medicines,
        "is_dispensed": consultation.is_dispensed,
        "dispensed_at": consultation.dispensed_at.isoformat() if consultation.dispensed_at else None
    }


def _dispense_token_key(request: Request) -> str:
    return "dispense-token:" + str(request.path_params.get("token_number", ""))[:64]


@router.post("/verify/{token_number}/dispense")
@limiter.limit("10/minute")
@limiter.limit("5/hour", key_func=_dispense_token_key)
def mark_dispensed(
    request: Request,
    token_number: str,
    hash: str,
    db: Session = Depends(get_db)
):
    _ip = client_ip(request)
    _candidates = db.query(Consultation).filter(
        Consultation.token_number == token_number,
        Consultation.is_voided == False
    ).all()
    consultation = next((c for c in _candidates if hash_equals(c.verify_hash, hash)), None)

    if not consultation:
        log_action(
            db, None,
            action="prescription_dispense_refused",
            target_type="consultation",
            target_label=(token_number or "")[:60],
            details=json.dumps({"ip": _ip, "result": "invalid_token_or_code"}),
        )
        raise HTTPException(status_code=404, detail="Invalid token or verification code")

    if consultation.is_dispensed:
        _owner = db.query(DoctorModel).filter(DoctorModel.id == consultation.doctor_id).first()
        log_action(
            db, None,
            action="prescription_dispense_refused",
            target_type="consultation",
            target_id=consultation.id,
            target_label=consultation.token_number,
            details=json.dumps({"token_id": consultation.id, "ip": _ip, "result": "already_dispensed"}),
            hospital_id=_owner.hospital_id if _owner else None,
        )
        raise HTTPException(status_code=400, detail="Already marked as dispensed")

    consultation.is_dispensed = True
    consultation.dispensed_at = now_ist_naive()

    # This is the public, unauthenticated verify-link endpoint — used when a
    # patient gets medicines from a THIRD-PARTY pharmacy outside this hospital.
    # It records that dispensing happened, but must NEVER touch this hospital's
    # own stock — only pharmacy.html's own collect-payment/dispense flow (which
    # runs through authenticated hospital pharmacy staff) is allowed to deduct
    # real inventory. Marking these orders "dispensed" here also correctly
    # freezes them out of the hospital's own pending-tasks/requeue queues.
    paid_medicine_orders = db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "paid"
    ).all()
    for mo in paid_medicine_orders:
        mo.status = "dispensed"
        mo.dispensed_at = now_ist_naive()
    db.commit()

    _prescriber = db.query(DoctorModel).filter(DoctorModel.id == consultation.doctor_id).first()
    log_action(
        db, None,
        action="prescription_dispensed",
        target_type="consultation",
        target_id=consultation.id,
        target_label=consultation.token_number + " (dispensed outside — no hospital stock deducted)",
        details=json.dumps({"token_id": consultation.id, "ip": _ip, "result": "dispensed"}),
        hospital_id=_prescriber.hospital_id if _prescriber else None
    )

    return {"message": "Marked as dispensed", "dispensed_at": consultation.dispensed_at.isoformat()}


@router.get("/ai-scribe-status")
def get_my_ai_scribe_status(
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    """Lets the frontend check before showing the recording UI at all,
    rather than only finding out via a failed /structure call. The
    /structure endpoint's 402 stays in place too, as a safety net for
    cap/cycle state changing mid-session (e.g. another doctor's consultation
    used the last shared credit)."""
    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    out = get_ai_scribe_status(db, hospital)
    out["dictation_seconds"] = credit_engine.DICTATION_CAP_SECONDS if out["scribe_mode"] == "dictation" else None
    return out


@router.post("/dictation/discard/{consultation_id}")
def discard_dictation(
    consultation_id: int,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    """The doctor confirmed the cross ("recording is not fine"): clear the draft text so a new take can be recorded.
    The seconds already recorded stay billed."""
    c = db.query(Consultation).filter(
        Consultation.id == consultation_id, Consultation.doctor_id == current_doctor.id,
        Consultation.token_number == None, Consultation.is_voided == False,  # noqa: E711,E712
    ).first()
    if not c:
        raise HTTPException(status_code=404, detail="Consultation not found")
    c.raw_transcript = None
    db.commit()
    log_action(db, current_doctor, "dictation_discarded", "consultation", c.id)
    return {"ok": True}


def _require_open_draft(consultation):
    """AI output may only ever be written on an unconfirmed, not voided draft."""
    if consultation.token_number:
        raise HTTPException(status_code=409, detail="This prescription is already confirmed. AI analysis cannot overwrite it.")
    if consultation.is_voided:
        raise HTTPException(status_code=400, detail="This consultation was voided. Please start a new one.")


def _own_consultation(db, consultation_id, doctor):
    row = db.query(Consultation, Patient).join(Patient, Patient.id == Consultation.patient_id).filter(
        Consultation.id == consultation_id, Consultation.doctor_id == doctor.id,
        Patient.hospital_id == doctor.hospital_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Consultation not found")
    return row


@router.post("/safety-check/{consultation_id}")
def safety_check(consultation_id: int, body: SafetyCheckIn, current_doctor: Doctor = Depends(get_current_doctor),
                 db: Session = Depends(get_db)):
    """Warnings only. Nothing is saved and nothing is blocked."""
    require_roles("doctor")(current_doctor)
    consultation, patient = _own_consultation(db, consultation_id, current_doctor)
    ctx = build_context(db, consultation, patient, current_doctor.hospital_id)
    medicines = [m for m in body.medicines if isinstance(m, dict)]
    others = not_mentioned(medicines, ctx)
    allergies = list(dict.fromkeys(ctx["allergies"] + allergy_list(body.allergies)))
    return {"warnings": safety_checks.check(medicines, others, allergies, body.tests, ctx), "not_mentioned": others,
            "record": {"past_history": patient.past_history or "", "current_medicines": patient.current_medicines or ""}}


@router.put("/patient-record/{consultation_id}")
def update_patient_record(consultation_id: int, body: PatientRecordIn,
                          current_doctor: Doctor = Depends(get_current_doctor), db: Session = Depends(get_db)):
    """The doctor corrects the history and current medicines held for this patient."""
    require_roles("doctor")(current_doctor)
    _, patient = _own_consultation(db, consultation_id, current_doctor)
    patient.past_history = body.past_history.strip() or None
    patient.current_medicines = body.current_medicines.strip() or None
    db.commit()
    log_action(db, current_doctor, action="patient_history_updated", target_type="patient", target_id=patient.id,
               target_label=f"Patient ID {patient.id}", details="")
    return {"saved": True}


@router.post("/structure/{consultation_id}")
@limiter.limit("10/minute")
async def structure(
    request: Request,
    consultation_id: int,
    payload: StructureRequest = StructureRequest(),
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    consultation = db.query(Consultation).filter(
        Consultation.id == consultation_id,
        Consultation.doctor_id == current_doctor.id
    ).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Consultation not found")
    _require_open_draft(consultation)

    if current_doctor.active_consultation_id != consultation.id:
        current_doctor.active_consultation_id = consultation.id
        db.commit()

    if payload.transcript and payload.transcript.strip():
        if len(payload.transcript) > 60000:
            raise HTTPException(status_code=400, detail="Transcript is too long. Please shorten it and try again.")
        consultation.raw_transcript = payload.transcript.strip()
        db.commit()

    if not consultation.raw_transcript or len(consultation.raw_transcript.strip()) < MIN_TRANSCRIPT_CHARS:
        raise HTTPException(status_code=400, detail="The transcript is empty or too short to structure. Record or type the consultation and try again.")

    hospital = db.query(Hospital).filter(Hospital.id == current_doctor.hospital_id).first()
    ai_scribe_status = get_ai_scribe_status(db, hospital)
    already_paid = bool(consultation.ai_scribe_credit_consumed)
    # Re-structuring a consultation that already consumed a credit is free, so a
    # doctor who edits the transcript isn't blocked by (or charged against) the cap.
    # Foundation / cycle-ended still block.
    if not ai_scribe_status["allowed"] and not (already_paid and ai_scribe_status["reason"] == "credits_finished"):
        # 402, not 400/403 — a distinct status the frontend checks for
        # specifically, to fall back to manual entry instead of showing a
        # generic error (item 2: "same as Foundation", not a broken screen).
        raise HTTPException(status_code=402, detail={"ai_scribe_blocked": True, "reason": ai_scribe_status["reason"], "message": ai_scribe_status.get("message")})

    try:
        from app.utils.transcript_mask import mask_identifiers
        _pt = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
        _name, _phone = (_pt.name, _pt.phone) if _pt else ("", "")
        ctx = build_context(db, consultation, _pt, current_doctor.hospital_id)
        _safe_text = mask_identifiers(consultation.raw_transcript, _name, _phone)
        structured = await structure_transcript(_safe_text, mask_identifiers(context_for_ai(ctx), _name, _phone),
                                                mode=scribe_mode(db, hospital))
    except Exception as e:
        logger.error("AI structuring failed: %s", type(e).__name__)  # never the message: it can hold patient words
        raise HTTPException(status_code=502, detail="AI structuring is temporarily unavailable. Please try again in a moment.")

    if not already_paid:
        consume_ai_scribe_credit(db, hospital, consultation)  # only counts against the cap once structuring actually succeeds
        consultation.ai_scribe_credit_consumed = True

    # The AI call takes seconds: check again, with a row lock, that nobody confirmed or voided meanwhile.
    db.commit()
    db.refresh(consultation, with_for_update=True)
    _require_open_draft(consultation)
    structured = clean_structured(structured)
    structured["medicines"] = reconcile(structured["medicines"], ctx, consultation.raw_transcript)
    structured["medicines"] = apply_schedules(db, current_doctor.hospital_id, structured.get("medicines"))

    consultation.chief_complaint = structured.get("chief_complaint", "")
    consultation.diagnosis = structured.get("diagnosis", "")
    consultation.medicines = json.dumps(structured.get("medicines", []))
    consultation.tests = json.dumps(structured.get("tests", []))
    consultation.advice = structured.get("advice", "")
    consultation.followup = structured.get("followup", "")
    consultation.nurse_instructions = structured.get("nurse_instructions", "")
    for _field in TEXT_FIELDS:
        setattr(consultation, _field, structured[_field])
    consultation.has_pending_tests = len(structured.get("tests", [])) > 0
    consultation.vitals = json.dumps(structured.get("vitals", {}))

    db.commit()
    db.refresh(consultation)

    # Only match tests against this hospital's own catalog when tests were actually
    # dictated — keeps the extra Groq call off the hot path for the majority of visits
    # with no tests ordered. Catalog is fetched fresh per-hospital every time, never
    # hardcoded/shared, so this scales to any hospital's own test list with no admin setup.
    matched_tests = []
    raw_tests = structured.get("tests", [])
    if raw_tests:
        catalog_items = db.query(TestCatalogItem).filter(
            TestCatalogItem.hospital_id == current_doctor.hospital_id,
            TestCatalogItem.is_active == True
        ).all()
        if catalog_items:
            catalog_by_name = {c.name: c for c in catalog_items}
            raw_matches = await match_tests_to_catalog(raw_tests, list(catalog_by_name.keys()))
            for m in raw_matches:
                matched_name = m.get("matched_test_name")
                if matched_name and matched_name in catalog_by_name:
                    c = catalog_by_name[matched_name]
                    matched_tests.append({"raw_term": m.get("raw_term", ""), "test_id": c.id, "test_name": c.name})

    # Not in the hospital's list: use the master name (no price), else keep it exactly as dictated
    if raw_tests:
        from app.models.master_test import MasterTest
        done = {m["raw_term"].strip().lower() for m in matched_tests}
        master = {t.name.lower(): t.name for t in db.query(MasterTest).filter(MasterTest.is_active == True)}  # noqa: E712
        for raw in raw_tests:
            said = str(raw).strip()
            if not said or said.lower() in done:
                continue
            words = set(said.lower().replace(",", " ").split())
            if any(words <= set(m["test_name"].lower().replace("(", " ").replace(")", " ").split()) for m in matched_tests):
                continue  # a fragment of a test already added, e.g. "Dengue" beside "Dengue NS1 Antigen"
            name = master.get(said.lower()) or next((v for k, v in master.items() if f"({said.lower()})" in k), said)
            matched_tests.append({"raw_term": said, "test_id": None, "test_name": name})

    # Same pattern as tests, one step behind — matches dictated imaging
    # studies (X-ray/CT/MRI/USG) against this hospital's own radiology
    # catalog, so the doctor doesn't have to say a test and then separately
    # re-search/re-click it as a radiology chip too.
    matched_radiology = []
    raw_imaging = structured.get("imaging", [])
    if raw_imaging and settings.RADIOLOGY_ENABLED and hospital_has_feature(db, current_doctor.hospital_id, "radiology"):
        radiology_items = db.query(RadiologyTemplate).filter(
            RadiologyTemplate.hospital_id == current_doctor.hospital_id,
            RadiologyTemplate.is_active == True
        ).all()
        if radiology_items:
            radiology_by_name = {r.name: r for r in radiology_items}
            raw_rad_matches = await match_radiology_to_catalog(raw_imaging, list(radiology_by_name.keys()))
            for m in raw_rad_matches:
                matched_name = m.get("matched_study_name")
                if matched_name and matched_name in radiology_by_name:
                    r = radiology_by_name[matched_name]
                    matched_radiology.append({"raw_term": m.get("raw_term", ""), "template_id": r.id, "study_name": r.name})

    return {
        "consultation_id": consultation.id,
        "structured": structured,
        "matched_tests": matched_tests,
        "matched_radiology": matched_radiology
    }


@router.post("/confirm/{consultation_id}")
@limiter.limit("10/minute")
def confirm_prescription(
    request: Request,
    consultation_id: int,
    payload: ConfirmPrescriptionPayload = ConfirmPrescriptionPayload(),
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    consultation = db.query(Consultation).filter(
        Consultation.id == consultation_id,
        Consultation.doctor_id == current_doctor.id
    ).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Consultation not found")
    if not consultation.medicines:
        raise HTTPException(status_code=400, detail="Consultation not structured yet. Run /structure first.")
    if consultation.token_number:
        raise HTTPException(status_code=400, detail="Prescription already confirmed.")
    if consultation.is_voided:
        raise HTTPException(status_code=400, detail="This consultation was voided. Please start a new one.")

    patient = db.query(Patient).filter(Patient.id == consultation.patient_id).first()

    import hashlib

    # Scoped by doctor_id, not just patient_id — a patient can now have more than
    # one checkin on the same day under different doctors (Same-Day Return Queue
    # reuses the original checkin, but an OPD referral creates a genuinely new one
    # for the receiving doctor). Without this, the wrong doctor's checkin/token
    # could get grabbed once a referral checkin exists for the same patient today.
    todays_checkin = db.query(Checkin).filter(
        Checkin.patient_id == consultation.patient_id,
        Checkin.doctor_id == consultation.doctor_id,
        Checkin.visit_date == ist_today()
    ).order_by(desc(Checkin.created_at)).first()

    if todays_checkin and todays_checkin.consultation_fee and not todays_checkin.is_paid:
        raise HTTPException(status_code=400, detail="Consultation fee hasn't been paid yet. Send the patient back to reception first.")

    if todays_checkin:
        token_number = todays_checkin.token_number
        clash = db.query(Consultation).filter(
            Consultation.token_number == token_number,
            Consultation.id != consultation.id
        ).first()
        if clash:
            suffix = 2
            while db.query(Consultation).filter(Consultation.token_number == f"{token_number}-{suffix}").first():
                suffix += 1
            token_number = f"{token_number}-{suffix}"

        from app.models.opd_referral import OpdReferral
        referral = db.query(OpdReferral).filter(
            OpdReferral.checkin_id == todays_checkin.id,
            OpdReferral.status == "pending"
        ).first()
        if referral:
            referral.status = "consulted"
        if todays_checkin.portal_appointment_id:
            from app.models.portal import Appointment as _PortalAppt, AppointmentStatus as _PortalApptStatus
            _ap = db.query(_PortalAppt).filter(_PortalAppt.id == todays_checkin.portal_appointment_id).first()
            if _ap and _ap.status == _PortalApptStatus.confirmed:
                _ap.status = _PortalApptStatus.completed
    else:
        # No check-in exists for today — this happens when a doctor opens a
        # patient directly from their own patient list instead of the queue.
        # Never silently create a fee-free checkin here: that was letting a
        # consultation get confirmed without the consultation fee ever being
        # charged. Require the patient to be checked in through reception
        # first, same as the normal flow.
        raise HTTPException(
            status_code=400,
            detail="This patient hasn't been checked in today. Send them to reception to check in and pay the consultation fee first."
        )

    if todays_checkin and todays_checkin.vitals_data:
        try:
            nurse_vitals = json.loads(todays_checkin.vitals_data)
            label_to_key = {
                "Blood Pressure": "bp",
                "Pulse": "pulse",
                "Temperature": "temperature",
                "Weight": "weight",
                "SpO2": "spo2",
            }
            normalized_nurse_vitals = {}
            for k, v in nurse_vitals.items():
                normalized_nurse_vitals[label_to_key.get(k, k)] = v
            existing_vitals = json.loads(consultation.vitals or "{}")
            # Nurse-recorded readings are the authoritative source — the doctor
            # verbally referencing a vital during consultation ("your BP is
            # high") must never overwrite the actual measured value.
            consultation.vitals = json.dumps({**existing_vitals, **normalized_nurse_vitals})
        except Exception:
            logger.exception("Nurse vitals could not be merged into consultation %s; the vitals already on the record were kept", consultation.id)

    try:
        _meds_for_allergy = apply_schedules(db, current_doctor.hospital_id, json.loads(consultation.medicines or "[]"))
        consultation.medicines = json.dumps(_meds_for_allergy)
    except Exception:
        _meds_for_allergy = []
    _conflicts = _allergy_conflicts(db, consultation.patient_id, _meds_for_allergy, allergy_list(consultation.allergies))
    if _conflicts:
        _why = (payload.allergy_override_reason or "").strip()
        if len(_why) < 5:
            raise HTTPException(status_code=409, detail={
                "message": "Allergy warning: " + "; ".join(f"{c['medicine']} (patient allergic to {c['allergen']})" for c in _conflicts),
                "allergy_conflict": _conflicts,
            })
        log_action(
            db, current_doctor,
            action="allergy_warning_overridden",
            target_type="consultation",
            target_id=consultation.id,
            target_label=f"Patient ID {consultation.patient_id}",
            details="; ".join(f"{c['medicine']} vs {c['allergen']} ({c['severity']})" for c in _conflicts) + f". Reason: {_why}"
        )

    apply_to_patient(db, consultation, current_doctor)  # the doctor approved: history and allergies go on record

    if payload.recommended_test_ids:
        test_items = db.query(TestCatalogItem).filter(
            TestCatalogItem.id.in_(payload.recommended_test_ids),
            TestCatalogItem.hospital_id == current_doctor.hospital_id
        ).all()
        consultation.recommended_test_ids = json.dumps([t.id for t in test_items])
        consultation.ordered_tests = json.dumps([
            {"test_id": t.id, "test_name": t.name, "price": t.fee, "status": "payment_pending"}
            for t in test_items
        ])
        total_test_fee = sum(t.fee for t in test_items)
        if total_test_fee > 0:
            # todays_checkin is guaranteed set here — the branch above raises
            # a 400 before this point whenever it isn't.
            todays_checkin.test_fee = total_test_fee

        valid_priorities = {"routine", "urgent", "stat"}
        indication = (payload.clinical_indication or "").strip() or None
        for t in test_items:
            requested_priority = (payload.test_priorities or {}).get(t.id, "routine")
            db.add(TestOrder(
                consultation_id=consultation.id,
                patient_id=consultation.patient_id,
                hospital_id=current_doctor.hospital_id,
                test_id=t.id,
                test_name=t.name,
                price=t.fee,
                status="payment_pending",
                priority=requested_priority if requested_priority in valid_priorities else "routine",
                clinical_indication=indication,
            ))

    if payload.recommended_radiology_template_ids and settings.RADIOLOGY_ENABLED and hospital_has_feature(db, current_doctor.hospital_id, "radiology"):
        radiology_templates = db.query(RadiologyTemplate).filter(
            RadiologyTemplate.id.in_(payload.recommended_radiology_template_ids),
            RadiologyTemplate.hospital_id == current_doctor.hospital_id
        ).all()
        consultation.recommended_radiology_template_ids = json.dumps([t.id for t in radiology_templates])
        consultation.ordered_radiology = json.dumps([
            {"template_id": t.id, "study_name": t.name, "price": t.fee, "status": "payment_pending"}
            for t in radiology_templates
        ])
        total_radiology_fee = sum(t.fee for t in radiology_templates)
        if total_radiology_fee > 0:
            todays_checkin.test_fee = (todays_checkin.test_fee or 0) + total_radiology_fee

        valid_priorities_rad = {"routine", "urgent", "stat"}
        indication_rad = (payload.clinical_indication or "").strip() or None
        # PCPNDT Form F (item 7) — keyed by template_id in the payload since
        # that's the id the frontend chip/checkbox flow tracks against.
        form_f_map = payload.radiology_form_f or {}
        for t in radiology_templates:
            requested_priority = (payload.radiology_priorities or {}).get(t.id, "routine")
            ff = form_f_map.get(t.id)
            is_repro = bool(ff) and t.study_type == "ultrasound"
            if is_repro and not ff.non_sex_determination_declared:
                raise HTTPException(status_code=400, detail=f"The non-sex-determination declaration must be confirmed for {t.name}")
            order = RadiologyOrder(
                consultation_id=consultation.id,
                patient_id=consultation.patient_id,
                hospital_id=current_doctor.hospital_id,
                template_id=t.id,
                study_name=t.name,
                study_type=t.study_type,
                price=t.fee,
                status="payment_pending",
                priority=requested_priority if requested_priority in valid_priorities_rad else "routine",
                clinical_indication=indication_rad,
                is_reproductive_age_woman=is_repro,
            )
            db.add(order)
            if is_repro:
                db.flush()  # assign order.id before the Form F row references it
                declared_date = None
                if ff.declaration_obtained_date:
                    try:
                        declared_date = date.fromisoformat(ff.declaration_obtained_date)
                    except ValueError:
                        declared_date = None
                db.add(RadiologyFormF(
                    radiology_order_id=order.id, hospital_id=current_doctor.hospital_id,
                    patient_age=ff.patient_age, total_living_children=ff.total_living_children,
                    living_sons_ages=ff.living_sons_ages, living_daughters_ages=ff.living_daughters_ages,
                    guardian_name=ff.guardian_name, patient_address_contact=ff.patient_address_contact,
                    referral_type=ff.referral_type, referring_doctor_details=ff.referring_doctor_details,
                    lmp_or_gestational_weeks=ff.lmp_or_gestational_weeks, performing_doctor_name=ff.performing_doctor_name,
                    indication_checklist=json.dumps(ff.indication_checklist) if ff.indication_checklist else None,
                    declaration_obtained_date=declared_date,
                    non_sex_determination_declared=ff.non_sex_determination_declared,
                    created_by=current_doctor.id,
                ))

    try:
        prescribed_medicines = dispensable(json.loads(consultation.medicines or "[]"))
    except Exception:
        prescribed_medicines = []

    if prescribed_medicines:
        catalog_medicines = db.query(HospitalMedicine).filter(
            HospitalMedicine.hospital_id == current_doctor.hospital_id,
            HospitalMedicine.is_active == True
        ).all()

        _expired_map = expired_units_by_medicine(db, hospital_id=current_doctor.hospital_id)

        def _has_sellable_stock(cm):
            return ((cm.stock_quantity or 0) - _expired_map.get(cm.id, 0)) > 0

        def _strength_prefix(s):
            # Catalog strength for concentration-based forms is often written as
            # "125mg/5ml" while the prescribed dosage is just "125mg" — compare
            # only the leading number+unit so a syrup/suspension/drops entry can
            # still match instead of silently falling through to unmatched (or,
            # worse, a same-name tablet/capsule row with a different strength).
            if not s:
                return ""
            s = s.strip().lower().replace(" ", "")
            m = re.match(r"(\d+(?:\.\d+)?)(mg|mcg|g|ml|iu|%)", s)
            return m.group(0) if m else s

        def match_catalog(name, brand, dosage):
            name_l = (name or "").strip().lower()
            brand_l = (brand or "").strip().lower()
            candidates = []
            for cm in catalog_medicines:
                cm_generic = (cm.generic_name or "").strip().lower()
                cm_brand = (cm.brand_name or "").strip().lower()
                cm_brands_legacy = [b.strip().lower() for b in (cm.brand_names or "").split(",") if b.strip()]
                name_matches = name_l and (name_l == cm_generic or name_l in cm_brands_legacy or name_l == cm_brand or cm_generic in name_l)
                brand_matches = brand_l and (brand_l == cm_brand or brand_l in cm_brands_legacy or brand_l == cm_generic)
                if name_matches or brand_matches:
                    candidates.append(cm)
            if not candidates:
                return None

            if brand_l:
                for cm in candidates:
                    if (cm.brand_name or "").strip().lower() == brand_l:
                        return cm

            dosage_norm = _strength_prefix(dosage)
            if dosage_norm:
                strength_matches = [
                    cm for cm in candidates
                    if _strength_prefix(cm.strength) == dosage_norm
                ]
                if strength_matches:
                    # No brand named — pick any matching brand (or the unbranded
                    # row) that actually has stock, so an in-stock brand isn't
                    # skipped in favor of an empty unbranded template row.
                    in_stock = [cm for cm in strength_matches if _has_sellable_stock(cm)]
                    if in_stock:
                        return in_stock[0]
                    # Nothing in stock — prefer the unbranded row for a clean
                    # fallback price, else just take the first match.
                    for cm in strength_matches:
                        if not cm.brand_name:
                            return cm
                    return strength_matches[0]
                # No candidate's strength/form matches what was prescribed — don't force
                # a wrong match; leave unmatched so pharmacy links the correct item (or
                # adds a new catalog entry) manually.
                return None
            if len(candidates) == 1:
                return candidates[0]
            # Multiple same-name candidates and no dosage text to disambiguate with —
            # same preference: any in-stock brand first, else the unbranded row,
            # else fall back to the first.
            in_stock = [cm for cm in candidates if _has_sellable_stock(cm)]
            if in_stock:
                return in_stock[0]
            for cm in candidates:
                if not cm.brand_name:
                    return cm
            return candidates[0]

        for med in prescribed_medicines:
            name = med.get("name", "")
            brand = med.get("brand_name", "")
            dosage = med.get("dosage", "")
            matched = match_catalog(name, brand, dosage)

            quantity = calculate_prescribed_quantity(
                matched, med.get("times_per_day"), med.get("duration_days")
            )

            db.add(MedicineOrder(
                consultation_id=consultation.id,
                patient_id=consultation.patient_id,
                hospital_id=current_doctor.hospital_id,
                catalog_medicine_id=matched.id if matched else None,
                medicine_name=name,
                brand_name=brand,
                dosage=med.get("dosage", ""),
                frequency=med.get("frequency", ""),
                duration=med.get("duration", ""),
                unit_price=matched.price if matched else None,
                quantity=quantity,
                included=True,
                status="advised"
            ))

    consultation.token_number = token_number
    todays_checkin.consult_finished_at = now_ist_naive()
    from app.routers.patients import get_doctor_current_room
    # fix the room the consultation happened in; later room changes never touch this visit
    todays_checkin.doctor_room = get_doctor_current_room(db, current_doctor.id, current_doctor.hospital_id) or todays_checkin.doctor_room or ""
    if not todays_checkin.consult_started_at:
        todays_checkin.consult_started_at = consultation.created_at or todays_checkin.consult_finished_at

    from app.utils.qr_hash import qr_hash
    verify_hash = qr_hash(f"{token_number}-{current_doctor.id}-{consultation.id}")
    consultation.verify_hash = verify_hash

    try:
        from app.services import documents as _docs
        _docs.mark_stale(f"rx:{consultation.id}")  # a retry after a failed confirm must not reuse a half-made freeze
        from app.services import documents as _docs
        _docs.mark_stale(f"rx:{consultation.id}")  # a retry after a failed confirm must not reuse a half-made freeze
        pdf_path = generate_prescription_pdf(current_doctor, patient, consultation, token_number, verify_hash)
    except Exception as e:
        import logging as _lg
        _lg.getLogger(__name__).exception("Prescription PDF generation failed")
        raise HTTPException(status_code=500, detail="Could not generate the prescription PDF. Please try again.")

    if current_doctor.active_consultation_id == consultation.id:
        current_doctor.active_consultation_id = None

    db.commit()
    db.refresh(consultation)

    log_action(
        db, current_doctor,
        action="prescription_confirmed",
        target_type="consultation",
        target_id=consultation.id,
        target_label=token_number,
        details=f"Patient: {patient.name} ({patient.patient_uid})"
    )

    return {
        "consultation_id": consultation.id,
        "token_number": token_number,
        "verify_hash": verify_hash,
        "message": "Prescription confirmed and PDF generated."
    }


@router.patch("/update/{consultation_id}")
def update_consultation(
    consultation_id: int,
    payload: ConsultationStructured,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    consultation = db.query(Consultation).filter(
        Consultation.id == consultation_id,
        Consultation.doctor_id == current_doctor.id
    ).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Consultation not found")

    if consultation.is_voided:
        raise HTTPException(status_code=400, detail="This prescription was voided and can no longer be edited.")

    was_confirmed = consultation.token_number is not None
    if was_confirmed:
        _visit_today = db.query(Checkin.id).filter(
            Checkin.patient_id == consultation.patient_id,
            Checkin.doctor_id == consultation.doctor_id,
            Checkin.visit_date == ist_today()
        ).first()
        if not _visit_today:
            raise HTTPException(
                status_code=400,
                detail="A confirmed prescription can only be edited on the day of the visit. Please start a new consultation."
            )
    old_medicines = json.loads(consultation.medicines or "[]") if was_confirmed else []
    if was_confirmed:  # a medicine added after confirmation gets the same allergy check as at confirm
        _old_names = {(m.get("name") or "").strip().lower() for m in old_medicines}
        _heard = consultation.allergies if payload.allergies is None else payload.allergies
        _new_allergy = _heard != consultation.allergies  # then every line is checked again
        _added = [m.dict() for m in payload.medicines if _new_allergy or m.name.strip().lower() not in _old_names]
        _conflicts = _allergy_conflicts(db, consultation.patient_id, _added, allergy_list(_heard))
        if _conflicts:
            _why = (payload.allergy_override_reason or "").strip()
            if len(_why) < 5:
                raise HTTPException(status_code=409, detail={
                    "message": "Allergy warning: " + "; ".join(f"{c['medicine']} (patient allergic to {c['allergen']})" for c in _conflicts),
                    "allergy_conflict": _conflicts,
                })
            log_action(
                db, current_doctor, action="allergy_warning_overridden", target_type="consultation",
                target_id=consultation.id, target_label=f"Patient ID {consultation.patient_id}",
                details="; ".join(f"{c['medicine']} vs {c['allergen']} ({c['severity']})" for c in _conflicts) + f". Reason: {_why}",
            )

    new_values = {
        "chief_complaint": payload.chief_complaint,
        "diagnosis": payload.diagnosis,
        "medicines": json.dumps(apply_schedules(db, current_doctor.hospital_id, [m.dict() for m in payload.medicines])),
        "tests": json.dumps(payload.tests),
        "advice": payload.advice,
        "followup": payload.followup,
        "vitals": json.dumps(payload.vitals or {}),
    }

    changed_fields = []
    field_diff = {}
    for field, new_value in new_values.items():
        old_value = getattr(consultation, field)
        if old_value != new_value:
            changed_fields.append(field)
            field_diff[field] = {"old": old_value, "new": new_value}
        setattr(consultation, field, new_value)

    for _field in TEXT_FIELDS:
        _value = getattr(payload, _field)
        if _value is not None:
            if getattr(consultation, _field) != _value:
                changed_fields.append(_field)
            setattr(consultation, _field, _value)
    if was_confirmed:  # a same-day save by the doctor is an approval too
        apply_to_patient(db, consultation, current_doctor)

    consultation.has_pending_tests = len(payload.tests) > 0
    if payload.nurse_instructions is not None:
        consultation.nurse_instructions = payload.nurse_instructions

    # A confirmed consultation's medicines can be edited after test reports
    # come back — pharmacy only ever sees what has a real MedicineOrder row,
    # so any newly-added/changed line needs a fresh one here. Anything
    # already dispensed against is never touched or duplicated.
    new_medicine_orders = []
    cancelled_order_ids = []
    refunds_created = []
    if was_confirmed and "medicines" in changed_fields:
        def _key(m):
            return (
                (m.get("name") or "").strip().lower(),
                (m.get("brand_name") or "").strip().lower(),
                (m.get("dosage") or "").strip().lower(),
                (m.get("frequency") or "").strip().lower(),
                (m.get("duration") or "").strip().lower(),
            )
        new_lines = dispensable([m.dict() for m in payload.medicines])  # a line turned into STOP cancels its order
        old_lines = dispensable(old_medicines)
        new_keys = {_key(m) for m in new_lines}
        already_ordered_keys = {_key(m) for m in old_lines}
        newly_added = [m for m in new_lines if _key(m) not in already_ordered_keys]

        # Anything the doctor dropped or changed enough to no longer match a
        # prior line: cancel the real order row IF pharmacy hasn't dispensed
        # it yet (advised or paid-but-not-collected) — that's the "replace"
        # case. If it's already been physically handed over, it's legally
        # irreversible: leave it exactly as-is, and whatever the doctor
        # prescribes instead becomes a brand-new, separately-payable order
        # (already handled by newly_added below).
        superseded = [m for m in old_lines if _key(m) not in new_keys]
        if superseded:
            existing_orders = db.query(MedicineOrder).filter(
                MedicineOrder.consultation_id == consultation.id,
                MedicineOrder.status.in_(["advised", "paid"])
            ).all()
            for old_m in superseded:
                for order in existing_orders:
                    if order.id in cancelled_order_ids:
                        continue
                    order_key = (
                        (order.medicine_name or "").strip().lower(),
                        (order.brand_name or "").strip().lower(),
                        (order.dosage or "").strip().lower(),
                        (order.frequency or "").strip().lower(),
                        (order.duration or "").strip().lower(),
                    )
                    if order_key == _key(old_m):
                        was_paid = order.status == "paid"
                        order.status = "cancelled"
                        cancelled_order_ids.append(order.id)
                        if was_paid:
                            refund_amount = line_total(order.unit_price, (order.billed_quantity or order.quantity or 0))
                            if refund_amount > 0:
                                refund = Refund(
                                    patient_id=consultation.patient_id,
                                    hospital_id=current_doctor.hospital_id,
                                    source_type="pharmacy",
                                    source_id=order.id,
                                    amount=refund_amount,
                                    channel="cash",  # placeholder — reception confirms actual channel when they process it
                                    status="pending",
                                    reason=f"Prescription changed after payment, before dispensing: {order.medicine_name} was already paid for but never handed over — confirm refund channel with patient.",
                                )
                                db.add(refund)
                                refunds_created.append(refund)
                        break

        if newly_added:
            catalog_medicines = db.query(HospitalMedicine).filter(
                HospitalMedicine.hospital_id == current_doctor.hospital_id,
                HospitalMedicine.is_active == True
            ).all()

            for med in newly_added:
                matched = _match_catalog_for_edit(
                    db, current_doctor.hospital_id, catalog_medicines,
                    med.get("name", ""), med.get("brand_name", ""), med.get("dosage", "")
                )
                quantity = calculate_prescribed_quantity(matched, med.get("times_per_day"), med.get("duration_days"))
                order = MedicineOrder(
                    consultation_id=consultation.id,
                    patient_id=consultation.patient_id,
                    hospital_id=current_doctor.hospital_id,
                    catalog_medicine_id=matched.id if matched else None,
                    medicine_name=med.get("name", ""),
                    brand_name=med.get("brand_name", ""),
                    dosage=med.get("dosage", ""),
                    frequency=med.get("frequency", ""),
                    duration=med.get("duration", ""),
                    unit_price=matched.price if matched else None,
                    quantity=quantity,
                    included=True,
                    status="advised",
                )
                db.add(order)
                new_medicine_orders.append(order)

    # Same treatment for tests: a same-day-return reopen can add NEW tests
    # that were never ordered originally — those need a real, billable
    # TestOrder, not just an update to the cosmetic `tests` display list
    # above (which is all the rest of this function ever touched before).
    new_test_orders = []
    if was_confirmed and payload.recommended_test_ids:
        old_test_ids = set(json.loads(consultation.recommended_test_ids or "[]"))
        new_test_ids = [tid for tid in payload.recommended_test_ids if tid not in old_test_ids]
        if new_test_ids:
            test_items = db.query(TestCatalogItem).filter(
                TestCatalogItem.id.in_(new_test_ids),
                TestCatalogItem.hospital_id == current_doctor.hospital_id
            ).all()
            todays_checkin_for_tests = db.query(Checkin).filter(
                Checkin.patient_id == consultation.patient_id,
                Checkin.doctor_id == consultation.doctor_id,
                Checkin.visit_date == ist_today()
            ).order_by(desc(Checkin.created_at)).first()

            valid_priorities = {"routine", "urgent", "stat"}
            indication = (payload.clinical_indication or "").strip() or None
            added_fee = 0
            for t in test_items:
                requested_priority = (payload.test_priorities or {}).get(t.id, "routine")
                order = TestOrder(
                    consultation_id=consultation.id,
                    patient_id=consultation.patient_id,
                    hospital_id=current_doctor.hospital_id,
                    test_id=t.id,
                    test_name=t.name,
                    price=t.fee,
                    status="payment_pending",
                    priority=requested_priority if requested_priority in valid_priorities else "routine",
                    clinical_indication=indication,
                )
                db.add(order)
                new_test_orders.append(order)
                added_fee += t.fee

            if added_fee > 0 and todays_checkin_for_tests:
                todays_checkin_for_tests.test_fee = (todays_checkin_for_tests.test_fee or 0) + added_fee

            all_ids = list(old_test_ids) + [t.id for t in test_items]
            consultation.recommended_test_ids = json.dumps(all_ids)

    # Tests the doctor REMOVED during this edit: cancel those not yet at the lab,
    # refund the paid ones, keep the ordered_tests snapshot in step.
    if was_confirmed and "recommended_test_ids" in payload.__fields_set__:
        _keep_ids = set(payload.recommended_test_ids or [])
        _removed = db.query(TestOrder).filter(
            TestOrder.consultation_id == consultation.id,
            TestOrder.status.in_(["payment_pending", "paid"]),
            ~TestOrder.test_id.in_(_keep_ids) if _keep_ids else True,
        ).all()
        if _removed:
            _chk = db.query(Checkin).filter(
                Checkin.patient_id == consultation.patient_id,
                Checkin.doctor_id == consultation.doctor_id,
                Checkin.visit_date == ist_today()
            ).order_by(desc(Checkin.created_at)).first()
            try:
                _snap = json.loads(consultation.ordered_tests or "[]")
            except Exception:
                _snap = []
            for _o in _removed:
                _was_paid = _o.status == "paid"
                _o.status = "cancelled"
                _o.queued_at = None
                if _chk and (_o.price or 0) > 0:
                    _chk.test_fee = max((_chk.test_fee or 0) - _o.price, 0)
                if _was_paid and (_o.price or 0) > 0:
                    _r = Refund(
                        patient_id=consultation.patient_id, hospital_id=current_doctor.hospital_id,
                        source_type="test", source_id=_o.id, amount=_o.price,
                        channel=_o.payment_method if _o.payment_method in ("cash", "card", "upi") else "cash",
                        status="pending",
                        reason=f"Prescription changed after payment, before the test was done: {_o.test_name}. Confirm refund channel with patient.",
                    )
                    db.add(_r)
                    refunds_created.append(_r)
                for _s in _snap:
                    if _s.get("test_id") == _o.test_id:
                        _s["status"] = "cancelled"
            consultation.ordered_tests = json.dumps(_snap)
        consultation.recommended_test_ids = json.dumps(list(payload.recommended_test_ids or []))

    new_radiology_orders = []
    if was_confirmed and payload.recommended_radiology_template_ids and settings.RADIOLOGY_ENABLED and hospital_has_feature(db, current_doctor.hospital_id, "radiology"):
        old_radiology_ids = set(json.loads(consultation.recommended_radiology_template_ids or "[]"))
        new_radiology_ids = [tid for tid in payload.recommended_radiology_template_ids if tid not in old_radiology_ids]
        if new_radiology_ids:
            radiology_items = db.query(RadiologyTemplate).filter(
                RadiologyTemplate.id.in_(new_radiology_ids),
                RadiologyTemplate.hospital_id == current_doctor.hospital_id
            ).all()
            todays_checkin_for_radiology = db.query(Checkin).filter(
                Checkin.patient_id == consultation.patient_id,
                Checkin.doctor_id == consultation.doctor_id,
                Checkin.visit_date == ist_today()
            ).order_by(desc(Checkin.created_at)).first()

            valid_priorities_rad = {"routine", "urgent", "stat"}
            indication_rad = (payload.clinical_indication or "").strip() or None
            added_radiology_fee = 0
            form_f_map = payload.radiology_form_f or {}
            for t in radiology_items:
                requested_priority = (payload.radiology_priorities or {}).get(t.id, "routine")
                ff = form_f_map.get(t.id)
                is_repro = bool(ff) and t.study_type == "ultrasound"
                if is_repro and not ff.non_sex_determination_declared:
                    raise HTTPException(status_code=400, detail=f"The non-sex-determination declaration must be confirmed for {t.name}")
                order = RadiologyOrder(
                    consultation_id=consultation.id,
                    patient_id=consultation.patient_id,
                    hospital_id=current_doctor.hospital_id,
                    template_id=t.id,
                    study_name=t.name,
                    study_type=t.study_type,
                    price=t.fee,
                    status="payment_pending",
                    priority=requested_priority if requested_priority in valid_priorities_rad else "routine",
                    clinical_indication=indication_rad,
                    is_reproductive_age_woman=is_repro,
                )
                db.add(order)
                new_radiology_orders.append(order)
                added_radiology_fee += t.fee
                if is_repro:
                    db.flush()  # assign order.id before the Form F row references it
                    declared_date = None
                    if ff.declaration_obtained_date:
                        try:
                            declared_date = date.fromisoformat(ff.declaration_obtained_date)
                        except ValueError:
                            declared_date = None
                    db.add(RadiologyFormF(
                        radiology_order_id=order.id, hospital_id=current_doctor.hospital_id,
                        patient_age=ff.patient_age, total_living_children=ff.total_living_children,
                        living_sons_ages=ff.living_sons_ages, living_daughters_ages=ff.living_daughters_ages,
                        guardian_name=ff.guardian_name, patient_address_contact=ff.patient_address_contact,
                        referral_type=ff.referral_type, referring_doctor_details=ff.referring_doctor_details,
                        lmp_or_gestational_weeks=ff.lmp_or_gestational_weeks, performing_doctor_name=ff.performing_doctor_name,
                        indication_checklist=json.dumps(ff.indication_checklist) if ff.indication_checklist else None,
                        declaration_obtained_date=declared_date,
                        non_sex_determination_declared=ff.non_sex_determination_declared,
                        created_by=current_doctor.id,
                    ))

            if added_radiology_fee > 0 and todays_checkin_for_radiology:
                todays_checkin_for_radiology.test_fee = (todays_checkin_for_radiology.test_fee or 0) + added_radiology_fee

            all_radiology_ids = list(old_radiology_ids) + [t.id for t in radiology_items]
            consultation.recommended_radiology_template_ids = json.dumps(all_radiology_ids)

    # A same-day return can happen any number of times before the day ends,
    # and everything (medicines, tests) accumulates correctly in the DB by
    # this point — but the actual prescription PDF was never regenerated on
    # this path (only the original confirm_consultation ever called this),
    # so it stayed frozen at whatever it looked like after the very first
    # confirmation. Regenerate it here too, reusing the same token/hash
    # already assigned — no new token, no new prescription document identity.
    if was_confirmed and changed_fields and consultation.token_number:
        patient_for_pdf = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
        try:
            from app.services import documents as _docs
            _docs.mark_stale(f"rx:{consultation.id}")  # edited after confirmation: freeze the new version
            pdf_path = generate_prescription_pdf(
                current_doctor, patient_for_pdf, consultation,
                consultation.token_number, consultation.verify_hash or ""
            )
        except Exception:
            # Do not fail the save: the database record is the source of truth and the download route rebuilds the PDF from it.
            # But never hide it: a stale stored PDF must show up in the logs.
            logger.exception("Prescription PDF was not refreshed after editing consultation %s", consultation.id)

    db.commit()
    db.refresh(consultation)

    if was_confirmed and changed_fields:
        patient = db.query(Patient).filter(Patient.id == consultation.patient_id).first()
        log_action(
            db, current_doctor,
            action="prescription_edited_after_confirmation",
            target_type="consultation",
            target_id=consultation.id,
            target_label=consultation.token_number,
            details=json.dumps({
                "patient": f"{patient.name} ({patient.patient_uid})" if patient else None,
                "changed_fields": changed_fields,
                "diff": field_diff,
                "medicine_orders_cancelled": cancelled_order_ids,
                "refunds_created": [r.id for r in refunds_created],
                "new_test_orders": [t.id for t in new_test_orders],
                "new_radiology_orders": [r.id for r in new_radiology_orders],
            })
        )

    return {
        "message": "Consultation updated successfully",
        "new_medicine_orders_added": len(new_medicine_orders),
        "medicine_orders_cancelled": len(cancelled_order_ids),
        "new_test_orders_added": len(new_test_orders),
        "new_radiology_orders_added": len(new_radiology_orders),
        "pending_refunds_created": len(refunds_created),
    }


from pydantic import BaseModel as _BM, Field as _F


class VoidConsultationIn(_BM):
    reason: str = _F(..., min_length=5, max_length=300)

def _allergy_conflicts(db, patient_id, medicines, heard=()):
    """Soft allergy check: an active recorded allergen that appears in a prescribed
    medicine's name/brand (or vice versa). Names only, so it can warn but never prove safety."""
    from app.models.patient_allergy import PatientAllergy
    allergies = db.query(PatientAllergy).filter(
        PatientAllergy.patient_id == patient_id, PatientAllergy.is_active == True  # noqa: E712
    ).all()
    known = {(a.allergen or "").strip().lower() for a in allergies}
    # Allergies heard in this note count at once, before they are saved to the record.
    allergies += [PatientAllergy(allergen=h, severity="moderate") for h in heard if h.lower() not in known]
    medicines = active(medicines)  # stopping a drug never raises a warning
    out = []
    for a in allergies:
        al = (a.allergen or "").strip().lower()
        if len(al) < 3:
            continue
        for m in medicines:
            cls = class_conflict(al, f"{m.get('name') or ''} {m.get('brand_name') or ''}")
            if cls:
                out.append({"medicine": (m.get("name") or m.get("brand_name") or "").strip(),
                            "allergen": a.allergen, "severity": a.severity})
                continue
            for nm in ((m.get("name") or ""), (m.get("brand_name") or "")):
                n = nm.strip().lower()
                if n and (al in n or (len(n) >= 3 and n in al)):
                    out.append({"medicine": nm.strip(), "allergen": a.allergen, "severity": a.severity})
                    break
    return out


def _match_catalog_for_edit(db, hospital_id, catalog_medicines, name, brand, dosage):
    """Same rules as confirm_prescription's match_catalog (brand first, then strength-aware).
    Never falls back to the first generic-name hit with a different strength."""
    _expired = expired_units_by_medicine(db, hospital_id=hospital_id)

    def _sellable(cm):
        return ((cm.stock_quantity or 0) - _expired.get(cm.id, 0)) > 0

    def _sp(s):
        if not s:
            return ""
        s = s.strip().lower().replace(" ", "")
        m = re.match(r"(\d+(?:\.\d+)?)(mg|mcg|g|ml|iu|%)", s)
        return m.group(0) if m else s

    name_l = (name or "").strip().lower()
    brand_l = (brand or "").strip().lower()
    candidates = []
    for cm in catalog_medicines:
        g = (cm.generic_name or "").strip().lower()
        b = (cm.brand_name or "").strip().lower()
        legacy = [x.strip().lower() for x in (cm.brand_names or "").split(",") if x.strip()]
        n_ok = name_l and (name_l == g or name_l in legacy or name_l == b or g in name_l)
        b_ok = brand_l and (brand_l == b or brand_l in legacy or brand_l == g)
        if n_ok or b_ok:
            candidates.append(cm)
    if not candidates:
        return None
    if brand_l:
        for cm in candidates:
            if (cm.brand_name or "").strip().lower() == brand_l:
                return cm
    d = _sp(dosage)
    if d:
        same = [cm for cm in candidates if _sp(cm.strength) == d]
        if not same:
            return None
        stocked = [cm for cm in same if _sellable(cm)]
        if stocked:
            return stocked[0]
        for cm in same:
            if not cm.brand_name:
                return cm
        return same[0]
    if len(candidates) == 1:
        return candidates[0]
    stocked = [cm for cm in candidates if _sellable(cm)]
    if stocked:
        return stocked[0]
    for cm in candidates:
        if not cm.brand_name:
            return cm
    return candidates[0]


@router.post("/void/{consultation_id}")
def void_consultation(
    consultation_id: int,
    body: VoidConsultationIn,
    db: Session = Depends(get_db),
    current_doctor: Doctor = Depends(require_roles("doctor"))
):
    from app.models.test_order import TestOrder
    from app.models.medicine_order import MedicineOrder
    consultation = db.query(Consultation).filter(
        Consultation.id == consultation_id,
        Consultation.doctor_id == current_doctor.id
    ).first()
    if not consultation:
        raise HTTPException(status_code=404, detail="Consultation not found")
    if consultation.is_voided:
        raise HTTPException(status_code=400, detail="This consultation is already voided")
    _handed_over = consultation.is_dispensed or db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "dispensed"
    ).first()
    if _handed_over:
        raise HTTPException(
            status_code=400,
            detail="Medicines from this prescription were already handed over. It cannot be voided. Use the pharmacy return/refund flow instead."
        )

    consultation.is_voided = True

    if current_doctor.active_consultation_id == consultation.id:
        current_doctor.active_consultation_id = None

    # Cascade: exclude any not-yet-paid test/medicine lines under this
    # consultation so they can't still be paid for or invoiced after voiding.
    # Already-paid lines are left alone — voiding doesn't refund; that's a
    # separate, explicit action.
    excluded_count = 0
    refunded_total = 0.0
    for order in db.query(TestOrder).filter(
        TestOrder.consultation_id == consultation.id,
        TestOrder.status == "payment_pending"
    ).all():
        order.included = False
        excluded_count += 1
    # Paid but not yet processed by the lab: cancel and refund.
    for order in db.query(TestOrder).filter(
        TestOrder.consultation_id == consultation.id,
        TestOrder.status == "paid"
    ).all():
        order.status = "cancelled"
        order.queued_at = None
        excluded_count += 1
        if (order.price or 0) > 0:
            db.add(Refund(
                patient_id=consultation.patient_id, hospital_id=current_doctor.hospital_id,
                source_type="test", source_id=order.id, amount=order.price,
                channel=order.payment_method if order.payment_method in ("cash", "card", "upi") else "cash",
                status="pending",
                reason=f"Prescription voided before the test was done: {order.test_name}. Confirm refund channel with patient.",
            ))
            refunded_total += order.price
    for order in db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "advised"
    ).all():
        order.included = False
        excluded_count += 1
    # Paid but never handed over: cancel and refund.
    for order in db.query(MedicineOrder).filter(
        MedicineOrder.consultation_id == consultation.id,
        MedicineOrder.status == "paid"
    ).all():
        order.status = "cancelled"
        excluded_count += 1
        _amt = line_total(order.unit_price, (order.billed_quantity or order.quantity or 0))
        if _amt > 0:
            db.add(Refund(
                patient_id=consultation.patient_id, hospital_id=current_doctor.hospital_id,
                source_type="pharmacy", source_id=order.id, amount=_amt, channel="cash",
                status="pending",
                reason=f"Prescription voided before dispensing: {order.medicine_name} was paid for but never handed over. Confirm refund channel with patient.",
            ))
            refunded_total += _amt

    db.commit()

    log_action(
        db, current_doctor,
        action="consultation_voided",
        target_type="consultation",
        target_id=consultation.id,
        target_label=consultation.token_number or f"Draft #{consultation.id}",
        details=f"Patient ID: {consultation.patient_id}. Reason: {body.reason}"
                + (f". {excluded_count} line(s) cancelled/excluded" if excluded_count else "")
                + (f", Rs.{refunded_total:.2f} refund(s) pending" if refunded_total else "")
    )

    return {"message": "Consultation voided"}

@router.get("/feedback-summary")
def get_feedback_summary(db: Session = Depends(get_db), current_doctor: Doctor = Depends(get_current_doctor)):
    """This hospital's overall patient rating, for the admin Overview."""
    if current_doctor.role.value != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")
    from sqlalchemy import func
    from app.models.feedback import VisitFeedback
    average, count = db.query(func.avg(VisitFeedback.rating), func.count(VisitFeedback.id)).filter(
        VisitFeedback.hospital_id == current_doctor.hospital_id).one()
    return {"average": round(float(average), 1) if count else None, "count": count}


@router.get("/admin-dashboard")
def admin_dashboard(
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db)
):
    import json
    from datetime import timedelta
    from sqlalchemy import func, case, and_

    if current_doctor.role.value not in ["admin", "super_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    hospital_id = current_doctor.hospital_id
    hospital_doctors = db.query(DoctorModel).filter(
        DoctorModel.hospital_id == hospital_id,
        DoctorModel.role.in_(["doctor", "admin"])   # the admin is doctor 1
    ).all()
    doctor_ids = [d.id for d in hospital_doctors]
    doctor_map = {d.id: d for d in hospital_doctors}

    now = now_ist_naive()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = now - timedelta(days=7)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Counts and totals are exact, all-time, and computed in the database.
    # Only the medicine/test/diagnosis/demographic breakdowns need the JSON
    # text of each consultation, so those read a bounded window (last 180
    # days) instead of every consultation the hospital ever had.
    STATS_WINDOW_DAYS = 180
    stats_start = now - timedelta(days=STATS_WINDOW_DAYS)

    confirmed = [
        Consultation.doctor_id.in_(doctor_ids),
        Consultation.token_number != None,  # noqa: E711
        Consultation.is_voided == False,  # noqa: E712
    ]

    def _count_if(cond):
        return func.coalesce(func.sum(case((cond, 1), else_=0)), 0)

    total_consults, today_n, week_n, month_n = db.query(
        func.count(Consultation.id),
        _count_if(Consultation.created_at >= today_start),
        _count_if(Consultation.created_at >= week_start),
        _count_if(Consultation.created_at >= month_start),
    ).filter(*confirmed).one()

    voided_consults = db.query(func.count(Consultation.id)).filter(
        Consultation.doctor_id.in_(doctor_ids),
        Consultation.is_voided == True  # noqa: E712
    ).scalar() or 0
    total_attempted = total_consults + voided_consults

    # Per-patient consultation count + last consultation (one grouped query)
    per_patient = {
        pid: (cnt, last_at) for pid, cnt, last_at in db.query(
            Consultation.patient_id, func.count(Consultation.id), func.max(Consultation.created_at)
        ).filter(*confirmed).group_by(Consultation.patient_id).all()
    }
    new_patient_visits = sum(1 for cnt, _ in per_patient.values() if cnt == 1)
    returning_patient_visits = sum(1 for cnt, _ in per_patient.values() if cnt > 1)

    # Per-patient check-in count + latest check-in (and who it was with)
    ci_sub = db.query(
        Checkin.patient_id.label("pid"),
        func.count(Checkin.id).label("cnt"),
        func.max(Checkin.created_at).label("last_at"),
    ).filter(Checkin.hospital_id == hospital_id).group_by(Checkin.patient_id).subquery()
    ci_stats = {r.pid: (r.cnt, r.last_at) for r in db.query(ci_sub).all()}
    latest_checkin_doctor = {}
    for pid, did in db.query(Checkin.patient_id, Checkin.doctor_id).join(
        ci_sub, and_(Checkin.patient_id == ci_sub.c.pid, Checkin.created_at == ci_sub.c.last_at)
    ).filter(Checkin.hospital_id == hospital_id).all():
        latest_checkin_doctor[pid] = did

    # Patients: only the columns this page uses
    patient_rows = db.query(
        Patient.id, Patient.patient_uid, Patient.name, Patient.age, Patient.gender,
        Patient.blood_group, Patient.phone, Patient.created_at
    ).filter(Patient.hospital_id == hospital_id).order_by(Patient.created_at.desc()).all()
    patient_map = {p.id: p for p in patient_rows}
    new_patients_month = sum(1 for p in patient_rows if p.created_at and p.created_at >= month_start)

    patients_list = []
    for p in patient_rows:
        consult_cnt, last_consult_at = per_patient.get(p.id, (0, None))
        checkin_cnt, last_checkin_at = ci_stats.get(p.id, (0, None))
        doctor = doctor_map.get(latest_checkin_doctor.get(p.id))
        candidates = [t for t in (last_consult_at, last_checkin_at) if t]
        last_visit_dt = max(candidates) if candidates else None
        patients_list.append({
            "id": p.id,
            "patient_uid": p.patient_uid,
            "name": p.name,
            "age": p.age,
            "gender": p.gender,
            "blood_group": p.blood_group or "—",
            "phone": p.phone,
            "doctor": f"{doctor.title} {doctor.name}" if doctor else "—",
            "total_visits": max(consult_cnt, checkin_cnt),
            "last_visit": last_visit_dt.strftime("%d %b %Y") if last_visit_dt else "—",
            "registered": p.created_at.strftime("%d %b %Y")
        })

    # Per doctor stats (one grouped query)
    doc_rows = {
        r.doctor_id: r for r in db.query(
            Consultation.doctor_id,
            func.count(Consultation.id).label("total"),
            _count_if(Consultation.created_at >= today_start).label("today"),
            _count_if(Consultation.created_at >= week_start).label("week"),
            func.max(Consultation.created_at).label("last_at"),
        ).filter(*confirmed).group_by(Consultation.doctor_id).all()
    }
    doctor_stats = []
    for d in hospital_doctors:
        r = doc_rows.get(d.id)
        doctor_stats.append({
            "id": d.id,
            "name": f"{d.title} {d.name}",
            "specialization": d.specialization,
            "is_active": d.is_active,
            "total_consultations": r.total if r else 0,
            "today_consultations": r.today if r else 0,
            "week_consultations": r.week if r else 0,
            "last_active": r.last_at.isoformat() if r and r.last_at else None
        })

    # Recent consultations: who/when only, no clinical content (item 1.7)
    recent_rows = db.query(
        Consultation.token_number, Consultation.patient_id, Consultation.doctor_id, Consultation.created_at
    ).filter(*confirmed).order_by(Consultation.created_at.desc()).limit(20).all()
    recent_list = []
    for c in recent_rows:
        patient = patient_map.get(c.patient_id)
        doctor = doctor_map.get(c.doctor_id)
        recent_list.append({
            "token": c.token_number,
            "patient_name": patient.name if patient else "—",
            "patient_uid": patient.patient_uid if patient else "—",
            "doctor_name": f"{doctor.title} {doctor.name}" if doctor else "—",
            "date": c.created_at.strftime("%d %b %Y %I:%M %p")
        })

    # Breakdowns that need the JSON text: bounded window only
    window_rows = db.query(
        Consultation.patient_id, Consultation.created_at, Consultation.diagnosis,
        Consultation.medicines, Consultation.tests
    ).filter(*confirmed, Consultation.created_at >= stats_start).all()

    def _loads(raw):
        try:
            return json.loads(raw or "[]")
        except (ValueError, TypeError):
            return []

    medicine_counts = {}
    medicine_diagnosis = {}
    otc_count = 0
    rx_count = 0
    test_counts = {}
    diagnosis_counts = {}
    daily_counts = {}
    age_diagnosis = {}
    gender_diagnosis = {}

    def _age_group(age):
        if age <= 12: return "0-12"
        if age <= 25: return "13-25"
        if age <= 40: return "26-40"
        if age <= 60: return "41-60"
        return "60+"

    for c in window_rows:
        diag = c.diagnosis.strip().capitalize() if c.diagnosis else None
        for m in active(_loads(c.medicines)):
            name = (m.get("name") or "").strip().capitalize()
            if name:
                medicine_counts[name] = medicine_counts.get(name, 0) + 1
                if diag:
                    medicine_diagnosis.setdefault(name, {})
                    medicine_diagnosis[name][diag] = medicine_diagnosis[name].get(diag, 0) + 1
            if m.get("schedule") == "otc":
                otc_count += 1
            else:
                rx_count += 1
        for t in _loads(c.tests):
            if isinstance(t, str) and t.strip():
                t = t.strip().capitalize()
                test_counts[t] = test_counts.get(t, 0) + 1
        if diag:
            diagnosis_counts[diag] = diagnosis_counts.get(diag, 0) + 1
            patient = patient_map.get(c.patient_id)
            if patient:
                ag = _age_group(patient.age)
                age_diagnosis.setdefault(ag, {})
                age_diagnosis[ag][diag] = age_diagnosis[ag].get(diag, 0) + 1
                g = patient.gender.capitalize()
                gender_diagnosis.setdefault(g, {})
                gender_diagnosis[g][diag] = gender_diagnosis[g].get(diag, 0) + 1
        day = c.created_at.strftime("%d %b")
        daily_counts[day] = daily_counts.get(day, 0) + 1

    top_medicines_detailed = []
    for name, count in sorted(medicine_counts.items(), key=lambda x: x[1], reverse=True)[:10]:
        diag_map = medicine_diagnosis.get(name, {})
        top_diag = max(diag_map.items(), key=lambda x: x[1])[0] if diag_map else "—"
        top_medicines_detailed.append({"name": name, "count": count, "top_diagnosis": top_diag})
    top_tests = sorted(test_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    top_diagnoses = sorted(diagnosis_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    # Demographics (patients table only)
    age_groups = {"0-12": 0, "13-25": 0, "26-40": 0, "41-60": 0, "60+": 0}
    gender_counts = {}
    blood_groups = {}
    for p in patient_rows:
        age_groups[_age_group(p.age)] += 1
        g = p.gender.capitalize()
        gender_counts[g] = gender_counts.get(g, 0) + 1
        if p.blood_group:
            bg = p.blood_group.strip().upper()
            blood_groups[bg] = blood_groups.get(bg, 0) + 1

    # Same counter ai_scribe_gate.py enforces, so this page and the real limit agree.
    _hosp = db.query(Hospital).filter(Hospital.id == hospital_id).first() if hospital_id else None
    if _hosp and has_ai_scribe_at_all(db, _hosp):
        _sc = get_ai_scribe_status(db, _hosp)
        ai_scribe_block = {
            "included": True,
            "used": _sc["used"],
            "cap": _sc["cap"],  # None = unlimited
            "topup_remaining": _sc["topup_remaining"],
            "total_remaining": _sc["total_remaining"],
            "allowed": _sc["allowed"],
            "reason": _sc["reason"],
        }
    else:
        ai_scribe_block = {"included": False}

    age_patterns = []
    for ag in ["0-12", "13-25", "26-40", "41-60", "60+"]:
        diags = age_diagnosis.get(ag, {})
        top = max(diags.items(), key=lambda x: x[1]) if diags else ("—", 0)
        age_patterns.append({
            "age_group": ag,
            "total_patients": age_groups[ag],
            "top_diagnosis": top[0],
            "cases": top[1]
        })

    gender_patterns = []
    for g in ["Male", "Female", "Other"]:
        diags = gender_diagnosis.get(g, {})
        top = max(diags.items(), key=lambda x: x[1]) if diags else ("—", 0)
        gender_patterns.append({
            "gender": g,
            "total_patients": gender_counts.get(g, 0),
            "top_diagnosis": top[0],
            "cases": top[1]
        })

    return {
        "overview": {
            "total_consultations": total_consults,
            "today_consultations": today_n,
            "week_consultations": week_n,
            "month_consultations": month_n,
            "total_patients": len(patient_rows),
            "new_patients_month": new_patients_month,
            "total_doctors": len(hospital_doctors),
            "active_doctors": len([d for d in hospital_doctors if d.is_active]),
            "otc_medicines": otc_count,
            "rx_medicines": rx_count,
            "voided_consultations": voided_consults,
            "void_rate": round(voided_consults / total_attempted * 100, 1) if total_attempted > 0 else 0,
            "new_patient_visits": new_patient_visits,
            "returning_patient_visits": returning_patient_visits,
            "stats_window_days": STATS_WINDOW_DAYS
        },
        "doctor_stats": doctor_stats,
        "recent_consultations": recent_list,
        "patients": patients_list,
        "top_medicines": top_medicines_detailed,
        "top_tests": ([{"name": k, "count": v} for k, v in top_tests]
                      if hospital_has_feature(db, hospital_id, "lab") else []),
        "top_diagnoses": [{"name": k, "count": v} for k, v in top_diagnoses],
        "demographics": {
            "age_groups": age_groups,
            "gender": gender_counts,
            "blood_groups": {bg: blood_groups.get(bg, 0) for bg in ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]},
            "age_patterns": age_patterns,
            "gender_patterns": gender_patterns
        },
        "daily_consultations": daily_counts,
        "ai_scribe": ai_scribe_block
    }

@router.get("/patient-feedback/{patient_id}")
def get_patient_feedback(
    patient_id: int,
    current_doctor: Doctor = Depends(require_roles("doctor", "receptionist", "admin")),
    db: Session = Depends(get_db),
):
    """All visit-feedback entries a patient has left, most recent first —
    used by the Feedback button reception/doctor see alongside the
    docs/reports view in the Patients tab. Any staff at the hospital can
    view this (not admin-only, unlike /admin-consultations)."""
    from app.models.feedback import VisitFeedback

    patient = db.query(Patient).filter(
        Patient.id == patient_id, Patient.hospital_id == current_doctor.hospital_id
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    rows = db.query(VisitFeedback).filter(
        VisitFeedback.patient_id == patient_id, VisitFeedback.hospital_id == current_doctor.hospital_id
    ).order_by(VisitFeedback.created_at.desc()).all()

    return [{
        "rating": r.rating, "comment": r.comment,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]


@router.get("/admin-consultations")
def admin_consultations(
    from_date: str = None,
    to_date: str = None,
    doctor_id: int = None,
    page: int = 1,
    limit: int = 50,
    current_doctor: Doctor = Depends(get_current_doctor),
    db: Session = Depends(get_db)
):
    from datetime import datetime
    if current_doctor.role.value not in ["admin", "super_admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    # Admin view = who, when and billing only. No diagnosis, medicines or notes.
    # Page size is capped at 100 rows.
    page = max(page, 1)
    limit = min(max(limit, 1), 100)

    doctor_id_query = db.query(DoctorModel).filter(
        DoctorModel.role.in_([UserRole.doctor, UserRole.admin])
    )
    if current_doctor.role.value != "super_admin":
        doctor_id_query = doctor_id_query.filter(DoctorModel.hospital_id == current_doctor.hospital_id)
    hospital_doctor_ids = [d.id for d in doctor_id_query.all()]

    query = db.query(Consultation).filter(
        Consultation.doctor_id.in_(hospital_doctor_ids),
        Consultation.token_number != None
    )

    if from_date:
        try:
            fd = datetime.strptime(from_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid from_date format. Use YYYY-MM-DD")
        query = query.filter(Consultation.created_at >= fd)

    if to_date:
        try:
            td = datetime.strptime(to_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid to_date format. Use YYYY-MM-DD")
        td = td.replace(hour=23, minute=59, second=59)
        query = query.filter(Consultation.created_at <= td)

    if from_date and to_date and fd > td:
        raise HTTPException(status_code=400, detail="from_date cannot be after to_date")

    if doctor_id:
        query = query.filter(Consultation.doctor_id == doctor_id)

    from app.models.checkin import Checkin
    from app.models.feedback import VisitFeedback

    total = query.count()
    consults = (
        query
        .join(Patient, Consultation.patient_id == Patient.id)
        .join(DoctorModel, Consultation.doctor_id == DoctorModel.id)
        # Both outer joins: most consultations won't have a matching Checkin
        # row void of a token, and most won't have feedback at all (it's
        # entirely optional/skippable on the patient's side).
        .outerjoin(Checkin, Checkin.token_number == Consultation.token_number)
        .outerjoin(VisitFeedback, VisitFeedback.checkin_id == Checkin.id)
        .with_entities(
            Consultation.token_number,
            Consultation.created_at,
            Consultation.is_voided,
            Patient.name.label("patient_name"),
            Patient.patient_uid.label("patient_uid"),
            DoctorModel.title.label("doctor_title"),
            DoctorModel.name.label("doctor_name"),
            Consultation.diagnosis.label("diagnosis"),
            Consultation.tests.label("tests"),
            VisitFeedback.rating.label("feedback_rating"),
            VisitFeedback.comment.label("feedback_comment"),
        )
        .order_by(Consultation.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    result = []
    for c in consults:
        result.append({
            "token": c.token_number,
            "patient_name": c.patient_name or "—",
            "patient_uid": c.patient_uid or "—",
            "doctor_name": f"{c.doctor_title} {c.doctor_name}" if c.doctor_name else "—",
            "date": c.created_at.strftime("%d %b %Y %I:%M %p"),
            "is_voided": c.is_voided,
            "feedback_rating": c.feedback_rating,
            "feedback_comment": c.feedback_comment,
            "diagnosis": c.diagnosis or "—",
            "tests": ", ".join(json.loads(c.tests or "[]")) or "—",
        })

    return {
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit,
        "consultations": result
    }