"""Documents are stored as frozen TEXT, never as PDF files.

Every PDF builder in pdf_service.py is wrapped with @frozen_pdf. On the first call it freezes the builder's inputs
(doctor, patient, hospital, values, prices, GST rates, date) into document_snapshots, and from then on it builds the
PDF in memory from that text, so later edits to a doctor, a hospital or a price never change an old document.
The PDF is returned as bytes and nothing is written to disk or the database. The hospital logo is the one thing read live."""
import contextvars
import functools
import hashlib
import inspect
import json
import logging
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from types import SimpleNamespace

from sqlalchemy import inspect as sa_inspect

from app.utils.timezone import now_ist

log = logging.getLogger(__name__)

_issued_at = contextvars.ContextVar("document_issued_at", default=None)
_room = contextvars.ContextVar("document_room", default=None)
LIVE_KWARGS = {"is_duplicate"}                      # the "DUPLICATE" stamp comes from how it is opened, not from the freeze
_SKIP_COLUMNS = ("password", "otp", "token_hash", "logo")  # never frozen (logo is read live at export time)


def issued_at_now():
    """What generators use instead of now_ist(): the date the document was issued."""
    return _issued_at.get() or now_ist()


def document_room():
    """The doctor's room as it was when the document was issued (frozen with it), or None."""
    return _room.get()


def _room_for(db, name, args):
    """Room the doctor sat in for this visit. Fixed on the check-in once the consultation is done; before that, the live room."""
    if name != "generate_prescription_pdf":
        return None
    try:
        from app.models.checkin import Checkin
        from app.routers.patients import get_doctor_current_room
        c, p = args["consultation"], args["patient"]
        day = (c.created_at or now_ist()).date()
        ci = db.query(Checkin).filter(Checkin.patient_id == p.id, Checkin.doctor_id == c.doctor_id,
                                      Checkin.visit_date == day).order_by(Checkin.id.desc()).first()
        if ci is not None and ci.consult_finished_at is not None:
            return ci.doctor_room or None
        return get_doctor_current_room(db, c.doctor_id, p.hospital_id)
    except Exception:
        log.exception("Could not work out the doctor room for %s", name)
        return None


# ---------- freeze / thaw ----------
def _freeze(v, depth=0):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, datetime):
        return {"__dt": v.isoformat()}
    if isinstance(v, date):
        return {"__d": v.isoformat()}
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, dict):
        return {str(k): _freeze(x, depth) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_freeze(x, depth) for x in v]
    if hasattr(v, "__table__"):
        out = {"__obj": True}
        for c in v.__table__.columns:
            if any(bad in c.name for bad in _SKIP_COLUMNS):
                continue
            out[c.key] = _freeze(getattr(v, c.key, None), depth + 1)
        if depth == 0:                              # doctor.hospital is read by the prescription builder
            try:
                if "hospital" in sa_inspect(v).mapper.relationships:
                    h = getattr(v, "hospital", None)
                    if h is not None:
                        out["hospital"] = _freeze(h, depth + 1)
            except Exception:
                pass
        return out
    return str(v)


def _thaw(v):
    if isinstance(v, dict):
        if "__dt" in v:
            return datetime.fromisoformat(v["__dt"])
        if "__d" in v:
            return date.fromisoformat(v["__d"])
        d = {k: _thaw(x) for k, x in v.items() if k != "__obj"}
        return SimpleNamespace(**d) if v.get("__obj") else d
    if isinstance(v, list):
        return [_thaw(x) for x in v]
    return v


def _walk_objects(v):
    if isinstance(v, SimpleNamespace):
        yield v
        for x in vars(v).values():
            yield from _walk_objects(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from _walk_objects(x)
    elif isinstance(v, list):
        for x in v:
            yield from _walk_objects(x)


def _restore_logo(db, thawed):
    """Hospital details stay frozen; only the logo picture is read from the hospital record now."""
    from app.models.hospital import Hospital
    logos = {}
    for o in _walk_objects(thawed):
        if hasattr(o, "hospital_code") and getattr(o, "id", None):
            if o.id not in logos:
                h = db.query(Hospital).filter(Hospital.id == o.id).first()
                logos[o.id] = h.logo_base64 if h else None
            o.logo_base64 = logos[o.id]


# ---------- what each builder is called for ----------
def _h(sha_src) -> str:
    return hashlib.sha1(json.dumps(sha_src, sort_keys=True, default=str).encode()).hexdigest()[:8]


def _spec(name, a):
    """(doc_type, ref_key, number, hospital_id, patient_id) for a builder call. a = bound arguments."""
    if name == "generate_prescription_pdf":
        c, p = a["consultation"], a["patient"]
        return "prescription", f"rx:{c.id}", a.get("token_number"), p.hospital_id, p.id
    if name == "generate_test_report_pdf":
        o, p = a["order"], a["patient"]
        fp = _h([o.result_data, str(o.amended_at), str(o.verified_at), o.sample_condition_caveat])
        return "test_report", f"lab:{o.id}:{fp}", getattr(o, "report_reference", None), p.hospital_id, p.id
    if name == "generate_combined_test_report_pdf":
        p = a["patient"]
        fp = _h([[t.get("test_name"), t.get("rows"), t.get("notes"), str(t.get("amended_at"))] for t in a["tests_payload"]])
        return "combined_test_report", f"labc:{a['order_id_key']}:{fp}", a.get("token_number"), p.hospital_id, p.id
    if name == "generate_radiology_report_pdf":
        o, p = a["order"], a["patient"]
        return "radiology_report", f"rad:{o.id}:{_h([str(o.verified_at), o.impression])}", None, p.hospital_id, p.id
    if name == "generate_invoice_pdf":
        p = a["patient"]
        return "invoice", f"inv:{a['invoice_id']}", a.get("receipt_number"), a["hospital"].id, getattr(p, "id", None)
    if name == "generate_credit_debit_note_pdf":
        n = a["note"]
        return "credit_debit_note", f"note:{n.id}", n.note_number, n.hospital_id, getattr(a.get("patient"), "id", None)
    raise KeyError(name)


def frozen_pdf(fn):
    """Decorator for the PDF builders (see module docstring). The builder itself returns a BytesIO."""
    name = fn.__name__
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        from app.database import SessionLocal
        from app.models.document_snapshot import DocumentSnapshot
        from sqlalchemy.exc import IntegrityError

        def build(call_args, call_kwargs):
            out = fn(*call_args, **call_kwargs)
            return out.getvalue() if hasattr(out, "getvalue") else out

        try:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            doc_type, ref_key, number, hospital_id, patient_id = _spec(name, bound.arguments)
        except Exception:
            log.exception("Could not work out what document %s is; building it from live data", name)
            return build(args, kwargs)

        live = {k: v for k, v in bound.arguments.items() if k in LIVE_KWARGS}
        db = SessionLocal()
        try:
            snap = db.query(DocumentSnapshot).filter(DocumentSnapshot.doc_type == doc_type,
                                                     DocumentSnapshot.ref_key == ref_key).first()
            if snap is None or snap.stale:
                issued = now_ist()
                payload = {"args": {k: _freeze(v) for k, v in bound.arguments.items()}, "issued_at": issued.isoformat(),
                           "room": _room_for(db, name, bound.arguments)}
                if snap is None:
                    snap = DocumentSnapshot(hospital_id=hospital_id, patient_id=patient_id, doc_type=doc_type,
                                            ref_key=ref_key, number=number, issued_at=issued.replace(tzinfo=None),
                                            data=json.dumps(payload))
                    db.add(snap)
                else:
                    snap.data, snap.version, snap.stale = json.dumps(payload), (snap.version or 1) + 1, False
                    snap.number = number or snap.number
                db.commit()
            payload = json.loads(snap.data)
            bound_args = {k: _thaw(v) for k, v in payload["args"].items()}
            _restore_logo(db, bound_args)
            bound_args.update(live)
            token = _issued_at.set(datetime.fromisoformat(payload["issued_at"]))
            room_token = _room.set(payload.get("room"))
            try:
                return build((), bound_args)
            finally:
                _issued_at.reset(token)
                _room.reset(room_token)
        except IntegrityError:                       # two requests froze it at the same moment: use live data once
            db.rollback()
            return build(args, kwargs)
        except Exception:
            db.rollback()
            log.exception("Frozen document %s failed; building it from live data", ref_key)
            return build(args, kwargs)
        finally:
            db.close()
    return wrapper


def mark_stale(ref_key: str, doc_type: str = None):
    """The document legitimately changed (prescription edited, same-visit bill regenerated, ...): the next use re-freezes it."""
    from app.database import SessionLocal
    from app.models.document_snapshot import DocumentSnapshot
    db = SessionLocal()
    try:
        q = db.query(DocumentSnapshot).filter(DocumentSnapshot.ref_key == ref_key)
        if doc_type:
            q = q.filter(DocumentSnapshot.doc_type == doc_type)
        q.update({DocumentSnapshot.stale: True}, synchronize_session=False)
        db.commit()
    finally:
        db.close()