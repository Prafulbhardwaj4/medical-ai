"""Scribe credit engine. One yearly pool per hospital, plus a monthly allowance counter (Dictation only).

All balances are integer "units": 1 credit = 60 units.
  Dictation    5 units per recorded second (= 5 credits/min); 7 units per second once the month's allowance is used up.
  Consultation 1 unit per recorded second (= 1 credit/min).
Every change is written to credit_ledger with a reason, so every rule below can be tested from the ledger.
Callers: the recording websocket (bill_seconds), the credits router, and the nightly sweep (expire_ended_wallets)."""
import math
import time

from app.models.credits import CreditLedger, CreditTopup, HospitalWallet, TopupRequest
from app.models.notification import Notification
from app.models.plan import FacilityLimit, Plan, PlanVariant, TopupPack
from app.utils.audit import stage_action
from app.utils.hospital_status import ensure_hospital_status, scribe_period_active
from app.utils.superadmin_events import record_superadmin_event
from app.utils.timezone import now_ist_naive

U = 60                       # units per credit
DICTATION_CAP_SECONDS = 120   # one dictation = at most 2 minutes (billed per second actually recorded)
LOW_BALANCE_FRACTION = 0.10  # warning on the admin dashboard at 10% left


# ---------- small helpers ----------
def _plan(db, hospital):
    return db.query(Plan).filter(Plan.id == hospital.plan_id).first() if hospital and hospital.plan_id else None


def _doctors(db, hospital) -> int:
    if hospital.doctors_allowed:
        return hospital.doctors_allowed
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == hospital.facility_type).first()
    return lim.included_doctors if lim else 1


def _variant(db, plan, doctors):
    return db.query(PlanVariant).filter(PlanVariant.plan_id == plan.id, PlanVariant.doctors == doctors).first()


def _ym(dt) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def _next_ym(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) + 1
    if m > 12:
        y, m = y + 1, 1
    return f"{y:04d}-{m:02d}"


def yearly_units(db, hospital, plan=None, doctors=None) -> int:
    plan = plan or _plan(db, hospital)
    if plan is None or plan.scribe_mode == "none":
        return 0
    if hospital.is_trial:
        return (hospital.trial_credits or plan.trial_credits or 0) * U
    doctors = doctors or _doctors(db, hospital)
    v = _variant(db, plan, doctors)
    if v and v.yearly_credits:
        return v.yearly_credits * U
    return (plan.yearly_credits_per_doctor or 0) * doctors * U


def get_wallet(db, hospital, lock=False) -> HospitalWallet:
    q = db.query(HospitalWallet).filter(HospitalWallet.hospital_id == hospital.id)
    if lock:
        q = q.with_for_update()          # Postgres row lock; ignored by SQLite
    w = q.first()
    if w is None:
        plan = _plan(db, hospital)
        w = HospitalWallet(hospital_id=hospital.id, scribe_mode=plan.scribe_mode if plan else "none")
        db.add(w)
        db.flush()
    return w


def _log(db, hospital, wallet, kind, delta, bucket=None, seconds=None, doctor_id=None,
         consultation_id=None, reason=None, now=None):
    row = CreditLedger(hospital_id=hospital.id, created_at=now or now_ist_naive(), kind=kind, bucket=bucket,
                       units_delta=int(delta), pool_after=wallet.pool_remaining_units,
                       allowance_after=wallet.allowance_units, seconds=seconds, doctor_id=doctor_id,
                       consultation_id=consultation_id, reason=reason)
    db.add(row)
    return row


def _live_topups(db, hospital, now, only_with_balance=True):
    q = db.query(CreditTopup).filter(CreditTopup.hospital_id == hospital.id,
                                     (CreditTopup.expires_at == None) | (CreditTopup.expires_at > now))  # noqa: E711
    if only_with_balance:
        q = q.filter(CreditTopup.units_remaining > 0)
    return q.order_by(CreditTopup.created_at, CreditTopup.id).all()


# ---------- monthly allowance, expiry ----------
def roll_month(db, hospital, wallet, now=None) -> bool:
    """Dictation: add the monthly allowance for every calendar month not yet credited (rollover keeps the unused part).
    A plan that starts mid-month gets the full month straight away. Never more than what is left in the pool."""
    now = now or now_ist_naive()
    cur = _ym(now)
    if wallet.allowance_month == cur:
        return False
    if wallet.allowance_month is None:
        first = _ym(wallet.plan_year_start) if wallet.plan_year_start else cur
    else:
        first = _next_ym(wallet.allowance_month)
    months = []
    m = first
    while m <= cur and len(months) < 14:
        months.append(m)
        m = _next_ym(m)
    if not months:
        return False
    wallet.month_used_units = 0
    plan = _plan(db, hospital)
    if wallet.scribe_mode == "dictation" and not hospital.is_trial and plan:
        per = (plan.monthly_credits_per_doctor or 0) * _doctors(db, hospital) * U
        before = wallet.allowance_units
        wallet.allowance_units = min(before + per * len(months), wallet.pool_remaining_units)
        _log(db, hospital, wallet, "monthly_allowance", wallet.allowance_units - before, bucket="allowance",
             reason=f"allowance for {', '.join(months)}", now=now)
    wallet.allowance_month = cur
    return True


def _expire_all(db, hospital, wallet, now, reason) -> bool:
    changed = False
    if wallet.pool_remaining_units or wallet.allowance_units:
        gone = wallet.pool_remaining_units or 0
        wallet.pool_remaining_units = 0
        wallet.allowance_units = 0
        _log(db, hospital, wallet, "expiry", -gone, bucket="pool", reason=reason, now=now)
        changed = True
    for t in db.query(CreditTopup).filter(CreditTopup.hospital_id == hospital.id, CreditTopup.units_remaining > 0).all():
        _log(db, hospital, wallet, "expiry", -t.units_remaining, bucket="topup", reason=f"top-up {t.id}: {reason}", now=now)
        t.units_remaining = 0
        changed = True
    return changed


def expire_wallet(db, hospital, wallet, now=None) -> bool:
    """At plan-year end (or trial end) everything left expires: pool, allowance and top-ups."""
    now = now or now_ist_naive()
    if not wallet.plan_year_end or now < wallet.plan_year_end:
        return False
    return _expire_all(db, hospital, wallet, now, "plan year ended")


def expire_ended_wallets(db, now=None) -> int:
    """Nightly sweep helper."""
    now = now or now_ist_naive()
    n = 0
    for w in db.query(HospitalWallet).filter(HospitalWallet.plan_year_end != None, HospitalWallet.plan_year_end <= now).all():  # noqa: E711
        from app.models.hospital import Hospital
        h = db.query(Hospital).filter(Hospital.id == w.hospital_id).first()
        if h and expire_wallet(db, h, w, now):
            n += 1
    db.commit()
    return n


# ---------- granting ----------
def grant_plan_credits(db, hospital, kind="plan_grant", now=None):
    """Start or restart a credit year from the hospital's plan. Anything left from before expires first.
    Use kind="renewal" when renewing. Call after plan, doctors and dates are saved on the hospital."""
    now = now or now_ist_naive()
    plan = _plan(db, hospital)
    wallet = get_wallet(db, hospital, lock=True)
    _expire_all(db, hospital, wallet, now, "replaced by a new plan year")
    wallet.scribe_mode = plan.scribe_mode if plan else "none"
    units = yearly_units(db, hospital, plan)
    wallet.pool_total_units = units
    wallet.pool_remaining_units = units
    wallet.allowance_units = 0
    wallet.allowance_month = None
    wallet.month_used_units = 0
    if hospital.is_trial:
        wallet.plan_year_start, wallet.plan_year_end = hospital.trial_started_at or now, hospital.trial_ends_at
    else:
        wallet.plan_year_start, wallet.plan_year_end = hospital.plan_start_date, hospital.plan_end_date
    if units:
        _log(db, hospital, wallet, "trial_grant" if hospital.is_trial else kind, units, bucket="pool",
             reason=f"{plan.name}, {_doctors(db, hospital)} doctor(s)", now=now)
    db.commit()
    return wallet


def on_doctor_count_changed(db, hospital, old_n: int, new_n: int, now=None) -> bool:
    """More doctors = a bigger yearly pool (the plan table's difference) and, for Dictation, a bigger allowance this month."""
    now = now or now_ist_naive()
    plan = _plan(db, hospital)
    if new_n <= old_n or plan is None or plan.scribe_mode == "none" or hospital.is_trial:
        return False
    v_old, v_new = _variant(db, plan, old_n), _variant(db, plan, new_n)
    if v_old and v_new:
        delta = (v_new.yearly_credits - v_old.yearly_credits) * U
    else:
        delta = (plan.yearly_credits_per_doctor or 0) * (new_n - old_n) * U
    wallet = get_wallet(db, hospital, lock=True)
    wallet.pool_total_units += delta
    wallet.pool_remaining_units += delta
    _log(db, hospital, wallet, "doctor_added", delta, bucket="pool", reason=f"doctors {old_n} -> {new_n}", now=now)
    if wallet.scribe_mode == "dictation" and wallet.allowance_month == _ym(now):
        grow = (plan.monthly_credits_per_doctor or 0) * (new_n - old_n) * U
        wallet.allowance_units = min(wallet.allowance_units + grow, wallet.pool_remaining_units)
        _log(db, hospital, wallet, "monthly_allowance", grow, bucket="allowance", reason="extra doctor, this month", now=now)
    db.commit()
    return True


# ---------- billing ----------
def bill_seconds(db, hospital, seconds, doctor_id=None, consultation_id=None, reason="recording", now=None) -> dict:
    """Deduct `seconds` of microphone-on time. Dictation: allowance (and pool) at 5 units/s, then pool at 7, then top-ups at 5.
    Consultation and trial: pool at the plan rate, then top-ups. Returns what was billed and whether credits ran out."""
    now = now or now_ist_naive()
    seconds = max(int(seconds or 0), 0)
    out = {"requested_seconds": seconds, "billed_seconds": 0, "units": 0, "exhausted": False, "ledger_ids": [], "left_units": 0}
    plan = _plan(db, hospital)
    if seconds == 0 or plan is None or plan.scribe_mode == "none":
        out["exhausted"] = seconds > 0
        return out
    wallet = get_wallet(db, hospital, lock=True)
    expire_wallet(db, hospital, wallet, now)
    if not scribe_period_active(hospital, now):
        out["exhausted"] = True
        db.commit()
        return out
    roll_month(db, hospital, wallet, now)

    rate = plan.rate_units_per_sec or 1
    over = plan.overage_units_per_sec or rate
    allowance_mode = wallet.scribe_mode == "dictation" and not hospital.is_trial
    remaining = seconds
    rows = []

    def take(bucket, secs, units):
        wallet.month_used_units += units
        out["units"] += units
        rows.append(_log(db, hospital, wallet, "deduction", -units, bucket=bucket, seconds=secs,
                         doctor_id=doctor_id, consultation_id=consultation_id, reason=reason, now=now))

    if allowance_mode and remaining > 0 and wallet.allowance_units > 0 and wallet.pool_remaining_units > 0:
        units = min(min(remaining, math.ceil(wallet.allowance_units / rate)) * rate,
                    wallet.allowance_units, wallet.pool_remaining_units)
        secs = min(remaining, math.ceil(units / rate))
        wallet.allowance_units -= units
        wallet.pool_remaining_units -= units
        remaining -= secs
        take("allowance", secs, units)

    if remaining > 0 and wallet.pool_remaining_units > 0:
        r = over if allowance_mode else rate
        secs = min(remaining, math.ceil(wallet.pool_remaining_units / r))
        units = min(secs * r, wallet.pool_remaining_units)
        wallet.pool_remaining_units -= units
        remaining -= secs
        take("overage" if allowance_mode else "pool", secs, units)

    if remaining > 0:
        for t in _live_topups(db, hospital, now):
            if remaining <= 0:
                break
            secs = min(remaining, math.ceil(t.units_remaining / rate))
            units = min(secs * rate, t.units_remaining)
            t.units_remaining -= units
            remaining -= secs
            take("topup", secs, units)

    db.flush()
    topup_left = sum(t.units_remaining for t in _live_topups(db, hospital, now))
    out["billed_seconds"] = seconds - remaining
    out["exhausted"] = remaining > 0 or (wallet.pool_remaining_units + topup_left) <= 0
    out["left_units"] = wallet.pool_remaining_units + topup_left
    out["ledger_ids"] = [r.id for r in rows]
    db.commit()
    if hospital.is_trial:
        ensure_hospital_status(db, hospital, now)   # trial ends the moment its 1,000 credits are gone
    return out


def attach_consultation(db, ledger_ids, consultation_id):
    if ledger_ids:
        db.query(CreditLedger).filter(CreditLedger.id.in_(ledger_ids)).update(
            {CreditLedger.consultation_id: consultation_id}, synchronize_session=False)
        db.commit()


class RecordingMeter:
    """Counts the seconds the microphone is really on (pause stops it). Dictation passes DICTATION_CAP_SECONDS."""

    def __init__(self, cap_seconds=None, clock=time.monotonic):
        self.cap, self.clock, self.billed = cap_seconds, clock, 0
        self._active, self._seg = 0.0, clock()

    def pause(self):
        if self._seg is not None:
            self._active += self.clock() - self._seg
            self._seg = None

    def resume(self):
        if self._seg is None:
            self._seg = self.clock()

    def _elapsed(self) -> float:
        a = self._active + (self.clock() - self._seg if self._seg is not None else 0.0)
        return min(a, self.cap) if self.cap else a

    def due(self, final=False) -> int:
        """Whole seconds not billed yet. At the end (final=True) a started second counts (0.2 s tolerance)."""
        a = self._elapsed()
        n = math.ceil(a - 0.2) if final else int(a)
        return max(n - self.billed, 0)

    def mark_billed(self, n):
        self.billed += n

    def cap_reached(self) -> bool:
        return bool(self.cap) and self._elapsed() >= self.cap


# ---------- wallet card, top-ups ----------
def display_credits(units, step_units) -> float:
    """Balance shown rounded DOWN to the plan's step (Consultation 0.5 credit, Dictation 1 credit)."""
    step = step_units or U
    return (int(units) // step) * step / U


def wallet_summary(db, hospital, now=None) -> dict:
    now = now or now_ist_naive()
    plan = _plan(db, hospital)
    if plan is None or plan.scribe_mode == "none":
        return {"included": False}
    wallet = get_wallet(db, hospital, lock=True)
    if expire_wallet(db, hospital, wallet, now) or (scribe_period_active(hospital, now) and roll_month(db, hospital, wallet, now)):
        db.commit()
    topups = _live_topups(db, hospital, now, only_with_balance=False)
    left = wallet.pool_remaining_units + sum(t.units_remaining for t in topups)
    base = wallet.pool_total_units + sum(t.credits * U for t in topups)
    step = plan.display_step_units or U
    pending = db.query(TopupRequest).filter(TopupRequest.hospital_id == hospital.id,
                                            TopupRequest.status == "pending").order_by(TopupRequest.id.desc()).first()
    return {
        "included": True,
        "scribe_mode": wallet.scribe_mode,
        "credits_left": display_credits(left, step),
        "used_this_month": display_credits(wallet.month_used_units, step),
        "plan_year_end": wallet.plan_year_end.isoformat() if wallet.plan_year_end else None,
        "is_trial": bool(hospital.is_trial),
        "low_balance": base > 0 and left <= base * LOW_BALANCE_FRACTION,
        "active": scribe_period_active(hospital, now),
        "pending_topup": ({"id": pending.id, "credits": pending.credits, "price": pending.price,
                           "requested_at": pending.created_at.isoformat() if pending.created_at else None}
                          if pending else None),
    }


def topup_packs(db, mode):
    return db.query(TopupPack).filter(TopupPack.scribe_mode == mode).order_by(TopupPack.credits).all()


def request_topup(db, hospital, doctor, size_key: str) -> TopupRequest:
    plan = _plan(db, hospital)
    if plan is None or plan.scribe_mode == "none":
        raise ValueError("Your plan does not include a scribe, so there is nothing to top up.")
    pack = db.query(TopupPack).filter(TopupPack.scribe_mode == plan.scribe_mode, TopupPack.size_key == size_key).first()
    if pack is None:
        raise ValueError("Choose a top-up size: small, medium or large.")
    existing = db.query(TopupRequest).filter(TopupRequest.hospital_id == hospital.id,
                                             TopupRequest.status == "pending").first()
    if existing:
        raise ValueError("A top-up request is already waiting. Your service team will add it soon.")
    req = TopupRequest(hospital_id=hospital.id, requested_by=doctor.id, pack_id=pack.id,
                       credits=pack.credits, price=pack.price, status="pending")
    db.add(req)
    db.flush()
    record_superadmin_event(db, hospital, "topup_request", f"topup_request:{req.id}", "Top-up requested",
                            f"{hospital.name} asked for {pack.credits:,} credits (Rs {pack.price:,}).", severity="info")
    db.commit()
    return req


def add_topup(db, hospital, by_doctor, size_key=None, request_id=None, now=None) -> CreditTopup:
    """Super admin adds a top-up, for a request (request_id) or on his own (size_key)."""
    now = now or now_ist_naive()
    plan = _plan(db, hospital)
    if plan is None or plan.scribe_mode == "none":
        raise ValueError("This hospital's plan has no scribe.")
    req = None
    if request_id:
        req = db.query(TopupRequest).filter(TopupRequest.id == request_id, TopupRequest.hospital_id == hospital.id,
                                            TopupRequest.status == "pending").first()
        if req is None:
            raise ValueError("That top-up request is not waiting any more.")
        credits, price = req.credits, req.price
    else:
        pack = db.query(TopupPack).filter(TopupPack.scribe_mode == plan.scribe_mode, TopupPack.size_key == size_key).first()
        if pack is None:
            raise ValueError("Choose a top-up size: small, medium or large.")
        credits, price = pack.credits, pack.price
    wallet = get_wallet(db, hospital, lock=True)
    if not wallet.plan_year_end or wallet.plan_year_end <= now:
        raise ValueError("This hospital has no running plan year. Renew the plan first.")
    t = CreditTopup(hospital_id=hospital.id, credits=credits, units_remaining=credits * U, price=price,
                    request_id=req.id if req else None, added_by=by_doctor.id if by_doctor else None,
                    expires_at=wallet.plan_year_end)
    db.add(t)
    _log(db, hospital, wallet, "topup", credits * U, bucket="topup",
         doctor_id=by_doctor.id if by_doctor else None, reason=f"top-up {credits:,} credits", now=now)
    if req:
        req.status, req.processed_at, req.processed_by = "added", now, by_doctor.id if by_doctor else None
    db.flush()
    stage_action(db, by_doctor, "credit_topup_added", "hospital", hospital.id, hospital.name,
                 f"{credits:,} credits, Rs {price:,}", hospital_id=hospital.id)
    db.add(Notification(hospital_id=hospital.id, source_key=f"topup_added:{t.id}", type="topup_added", severity="info",
                        title="Top-up added", message=f"{credits:,} credits were added to your wallet."))
    db.commit()
    return t