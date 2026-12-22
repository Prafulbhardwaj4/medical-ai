"""The one gate every scribe use must pass: plan includes a scribe, the plan period is on, credits remain.
Step 2 version: checks only. Per-second deduction and the ledger arrive in Step 4 (consume_ai_scribe_credit)."""
from app.models.credits import CreditTopup, HospitalWallet
from app.models.plan import Plan
from app.utils.hospital_status import scribe_period_active
from app.utils.timezone import now_ist_naive

UNITS_PER_CREDIT = 60


def scribe_mode(db, hospital) -> str:
    plan = db.query(Plan).filter(Plan.id == hospital.plan_id).first() if hospital and hospital.plan_id else None
    return plan.scribe_mode if plan else "none"


def has_ai_scribe_at_all(db, hospital) -> bool:
    return scribe_mode(db, hospital) != "none"


def _credits(units) -> int:
    return int((units or 0) // UNITS_PER_CREDIT)


def get_ai_scribe_status(db, hospital):
    """Keys kept for existing callers: allowed, reason, message, used, cap, topup_remaining, total_remaining."""
    now = now_ist_naive()
    mode = scribe_mode(db, hospital)
    out = {"allowed": False, "reason": None, "message": None, "scribe_mode": mode,
           "used": 0, "cap": 0, "topup_remaining": 0, "total_remaining": 0}
    if mode == "none":
        out["reason"] = "not_included_in_plan"
        out["message"] = "AI scribe is not included in your hospital's plan. You can continue in manual mode."
        return out

    wallet = db.query(HospitalWallet).filter(HospitalWallet.hospital_id == hospital.id).first()
    pool = (wallet.pool_remaining_units if wallet else 0) or 0
    topup = sum(t.units_remaining or 0 for t in db.query(CreditTopup).filter(
        CreditTopup.hospital_id == hospital.id, CreditTopup.units_remaining > 0,
        (CreditTopup.expires_at == None) | (CreditTopup.expires_at > now)).all())  # noqa: E711
    total = pool + topup
    out.update(cap=_credits(wallet.pool_total_units) if wallet else 0,
               used=_credits(((wallet.pool_total_units - wallet.pool_remaining_units) if wallet else 0)),
               topup_remaining=_credits(topup), total_remaining=_credits(total))

    if not scribe_period_active(hospital, now):
        out["reason"] = "period_not_active"
        out["message"] = "Your AI scribe period is not active. Please ask your administrator. You can continue in manual mode."
    elif total <= 0:
        out["reason"] = "credits_finished"
        out["message"] = "AI scribe credits have finished. You can continue in manual mode."
    else:
        out["allowed"] = True
    return out


def consume_ai_scribe_credit(db, hospital, consultation=None):
    """Marks the consultation as scribe-paid. Credits are billed per second while recording (utils/credit_engine.py)."""
    if consultation is not None:
        consultation.ai_scribe_credit_consumed = True
        consultation.ai_scribe_credit_at = now_ist_naive()
    db.commit()