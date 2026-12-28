"""Super admin hospital management: create, renew, change plan, extend, start a trial.

Everything here follows the plan tables (plans, variants, limits), so prices and limits are never hard-coded.
Money: each paid start or renewal records a SubscriptionPayment and issues a Bill of Supply (or Tax Invoice when
the company is GST registered) through services/subscription_billing.py.
Credits: the yearly pool is (re)started through utils/credit_engine.py (old credits expire on renewal)."""
import re
from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.credits import CreditTopup, HospitalWallet
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.hospital_lead import HospitalLead
from app.models.plan import FacilityLimit, Plan, PlanRole, PlanVariant
from app.models.subscription_payment import SubscriptionPayment
from app.services import subscription_billing as sb
from app.utils import credit_engine as ce
from app.utils.audit import stage_action
from app.utils.gst_states import GSTIN_RE
from app.utils.hospital_status import plan_phase
from app.utils.plan_gate import beds_in_use, count_doctors, count_staff_users, validate_doctors_allowed
from app.utils.text_safety import ensure_safe_text_or_400
from app.utils.timezone import now_ist_naive

FACILITY_TYPES = ("clinic", "nursing_home", "hospital")
TRIAL_PLAN_CODE = "dictation"


def bad(msg: str, code: int = 400):
    raise HTTPException(status_code=code, detail=msg)


def parse_date(value, label="Date"):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except ValueError:
        bad(f"{label} must look like 2027-04-01.")


def today():
    return now_ist_naive().replace(hour=0, minute=0, second=0, microsecond=0)


# ---------------- catalog for the modals ----------------
def plan_catalog(db: Session) -> list:
    out = []
    limits = {l.facility_type: l for l in db.query(FacilityLimit).all()}
    for ft in FACILITY_TYPES:
        lim = limits.get(ft)
        if lim is None:
            continue
        plans = []
        for p in db.query(Plan).filter(Plan.facility_type == ft, Plan.is_active == True).order_by(Plan.sort_order).all():  # noqa: E712
            vs = db.query(PlanVariant).filter(PlanVariant.plan_id == p.id).order_by(PlanVariant.doctors).all()
            plans.append({"code": p.code, "name": p.name, "scribe_mode": p.scribe_mode,
                          "trial_credits": p.trial_credits, "trial_days": p.trial_days,
                          "variants": [{"doctors": v.doctors, "price_year1": v.price_year1, "price_year2": v.price_year2,
                                        "yearly_credits": v.yearly_credits} for v in vs]})
        out.append({"facility_type": ft, "label": lim.label, "included_doctors": lim.included_doctors,
                    "max_doctors": lim.max_doctors, "max_beds": lim.max_beds, "max_staff_users": lim.max_staff_users,
                    "storage_gb": lim.storage_gb, "plans": plans})
    return out


def _pick(db: Session, facility_type: str, plan_code: str, doctors):
    if facility_type not in FACILITY_TYPES:
        bad("Choose a hospital type: Clinic, Nursing Home or Hospital.")
    plan = db.query(Plan).filter(Plan.facility_type == facility_type, Plan.code == plan_code, Plan.is_active == True).first()  # noqa: E712
    if plan is None:
        bad("That plan does not exist for this hospital type.")
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == facility_type).first()
    doctors = int(doctors or lim.included_doctors)
    validate_doctors_allowed(db, facility_type, doctors)
    variant = db.query(PlanVariant).filter(PlanVariant.plan_id == plan.id, PlanVariant.doctors == doctors).first()
    if variant is None:
        bad(f"{plan.name} has no price for {doctors} doctor(s).")
    return plan, variant


def next_hospital_code(db: Session) -> str:
    nums = []
    for (code,) in db.query(Hospital.hospital_code).filter(Hospital.hospital_code.like("SK%")).all():
        m = re.fullmatch(r"SK(\d+)", code or "")
        if m:
            nums.append(int(m.group(1)))
    n = (max(nums) + 1) if nums else 1
    while db.query(Hospital.id).filter(Hospital.hospital_code == f"SK{n:04d}").first():
        n += 1
    return f"SK{n:04d}"


# ---------------- does the hospital fit the plan it is moving to? ----------------
def check_fits(db: Session, h: Hospital, facility_type: str, plan: Plan, doctors: int):
    lim = db.query(FacilityLimit).filter(FacilityLimit.facility_type == facility_type).first()
    problems = []
    n_doc = count_doctors(db, h.id)
    if n_doc > doctors:
        problems.append(f"{n_doc} doctor accounts are active but the plan allows {doctors}. Deactivate {n_doc - doctors} first.")
    allowed_roles = {r for (r,) in db.query(PlanRole.role).filter(PlanRole.plan_id == plan.id).all()}
    used_roles = {r.value for (r,) in db.query(Doctor.role).filter(Doctor.hospital_id == h.id, Doctor.is_active == True).distinct().all()}  # noqa: E712
    gone = sorted(used_roles - allowed_roles - {"super_admin"})
    if gone:
        problems.append("Active accounts exist for roles this plan does not include: " + ", ".join(gone) + ". Deactivate them first.")
    if lim.max_staff_users is not None and count_staff_users(db, h.id) > lim.max_staff_users:
        problems.append(f"More than {lim.max_staff_users} staff users are active.")
    beds = beds_in_use(db, h.id)
    if lim.max_beds is not None and beds > lim.max_beds:
        problems.append(f"{beds} beds are set up but the plan allows {lim.max_beds}.")
    if (h.storage_used_bytes or 0) > lim.storage_gb * 1024 ** 3:
        problems.append(f"Storage used is above the plan's {lim.storage_gb} GB.")
    if problems:
        bad(" ".join(problems))


# ---------------- create ----------------
def create_hospital(db: Session, actor, d: dict):
    name, city, state = (d.get("name") or "").strip(), (d.get("city") or "").strip(), (d.get("state") or "").strip()
    address = (d.get("address") or "").strip()
    if len(name) < 2 or not city or not state:
        bad("Hospital name, state and city are needed.")
    for v, label, ml in ((name, "Hospital name", False), (city, "City", False), (state, "State", False), (address, "Address", True)):
        ensure_safe_text_or_400(v, label, multiline=ml)
    ft = d.get("facility_type")
    is_trial = bool(d.get("is_trial"))
    now = now_ist_naive()
    if ft not in FACILITY_TYPES:
        bad("Choose a hospital type: Clinic, Nursing Home or Hospital.")

    if is_trial:
        plan, variant = _pick(db, ft, TRIAL_PLAN_CODE, None)
        doctors = variant.doctors
    else:
        if not d.get("plan_code"):
            bad("Choose a plan.")
        start = parse_date(d.get("plan_start_date"), "Plan start date")
        if start is None:
            bad("Set the plan start date.")
        plan, variant = _pick(db, ft, d["plan_code"], d.get("doctors"))
        doctors = variant.doctors
        sb._require_company_details(sb.get_company_settings(db))   # fail before anything is created

    h = Hospital(name=name, address=address or None, city=city, state=state, hospital_code=next_hospital_code(db),
                 hospital_type="private", facility_type=ft, plan_id=plan.id, doctors_allowed=doctors)
    if is_trial:
        h.is_trial = True
        h.trial_started_at = now
        h.trial_credits = d.get("trial_credits")
        h.trial_ends_at = now + timedelta(days=plan.trial_days or 7)
    else:
        h.plan_start_date, h.plan_end_date, h.plan_year_number = start, start + relativedelta(years=1), 1
    db.add(h)
    db.flush()

    payment = doc = None
    if not is_trial:
        payment = _record_payment(db, actor, h, plan, variant, year=1, start=start, end=h.plan_end_date, d=d)
        doc = sb.issue_for_payment(db, payment, actor)
    lead_id = d.get("lead_id")
    if lead_id:
        lead = db.query(HospitalLead).filter(HospitalLead.id == lead_id).first()
        if lead and lead.status != "converted":
            lead.status, lead.converted_hospital_id = "converted", h.id
    stage_action(db, actor, "hospital_created", "hospital", h.id, h.name,
                 ("Free trial" if is_trial else f"{plan.name}, {doctors} doctor(s), starts {h.plan_start_date:%d %b %Y}") + f" [{ft}]",
                 hospital_id=h.id)
    ce.grant_plan_credits(db, h, "plan_grant", now)    # commits everything above in one go
    return h, payment, doc


def _record_payment(db, actor, h, plan, variant, year, start, end, d):
    amount = d.get("amount")
    amount = float(amount) if amount not in (None, "") else float(variant.price_year1 if year == 1 else variant.price_year2)
    if amount < 0:
        bad("Amount cannot be negative.")
    mode = (d.get("payment_mode") or "bank_transfer").strip()
    if mode not in ("bank_transfer", "upi", "cheque", "cash", "other"):
        bad("Payment mode must be bank transfer, UPI, cheque, cash or other.")
    p = SubscriptionPayment(hospital_id=h.id, plan_id=plan.id, doctors=variant.doctors, year_number=year, amount=amount,
                            payment_mode=mode, payment_reference=(d.get("payment_reference") or "").strip() or None,
                            paid_on=parse_date(d.get("paid_on"), "Payment date") or today(), period_start=start, period_end=end,
                            collected_by=actor.id if actor else None, note=(d.get("note") or "").strip() or None)
    db.add(p)
    db.flush()
    return p


# ---------------- update details ----------------
def update_info(db: Session, actor, h: Hospital, d: dict) -> Hospital:
    changes = []
    for key, label, ml in (("name", "Hospital name", False), ("city", "City", False), ("state", "State", False), ("address", "Address", True)):
        if key in d and d[key] is not None:
            v = str(d[key]).strip()
            if key in ("name", "city", "state") and len(v) < 2:
                bad(f"{label} is needed.")
            ensure_safe_text_or_400(v, label, multiline=ml)
            if v != (getattr(h, key) or ""):
                changes.append(key)
                setattr(h, key, v or None)
    if "gstin" in d and d["gstin"] is not None:
        g = str(d["gstin"]).strip().upper()
        if g and not GSTIN_RE.match(g):
            bad("GSTIN must be 15 characters, like 06ABCDE1234F1Z5.")
        if g != (h.gstin or ""):
            changes.append("gstin")
            h.gstin = g or None
    if changes:
        stage_action(db, actor, "hospital_updated", "hospital", h.id, h.name, "Changed: " + ", ".join(changes), hospital_id=h.id)
    db.commit()
    return h


# ---------------- change plan / doctors ----------------
def change_plan(db: Session, actor, h: Hospital, d: dict) -> Hospital:
    if h.is_trial:
        bad("This hospital is on a free trial. Start a paid plan (Renew) to change its plan.")
    old_plan = db.query(Plan).filter(Plan.id == h.plan_id).first()
    ft = d.get("facility_type") or h.facility_type
    code = d.get("plan_code") or (old_plan.code if old_plan and ft == h.facility_type else None)
    if not code:
        bad("Choose a plan.")
    old_n = h.doctors_allowed
    plan, variant = _pick(db, ft, code, d.get("doctors") or (old_n if ft == h.facility_type else None))
    check_fits(db, h, ft, plan, variant.doctors)
    plan_changed = plan.id != h.plan_id
    if not plan_changed and variant.doctors == old_n:
        bad("Nothing to change.")
    h.facility_type, h.plan_id, h.doctors_allowed = ft, plan.id, variant.doctors
    stage_action(db, actor, "hospital_plan_changed", "hospital", h.id, h.name,
                 f"{old_plan.name if old_plan else '-'} ({old_n} doctors) -> {plan.name} ({variant.doctors} doctors)", hospital_id=h.id)
    if plan_changed:
        ce.grant_plan_credits(db, h, "plan_grant")          # a different plan starts a fresh pool; the old one expires
    else:
        db.flush()
        if not ce.on_doctor_count_changed(db, h, old_n, variant.doctors):
            db.commit()
    return h


# ---------------- extend ----------------
def extend(db: Session, actor, h: Hospital, d: dict) -> Hospital:
    current = h.trial_ends_at if h.is_trial else h.plan_end_date
    if current is None:
        bad("This hospital has no end date to extend.")
    if d.get("to_date"):
        new_end = parse_date(d["to_date"], "New end date")
    elif d.get("days"):
        days = int(d["days"])
        if not 1 <= days <= 366:
            bad("Extend by 1 to 366 days.")
        new_end = current + timedelta(days=days)
    else:
        bad("Give the number of days or a new end date.")
    if new_end <= current:
        bad("The new end date must be after the current one.")
    reason = (d.get("reason") or "").strip()
    if not reason:
        bad("Give a reason for the extension.")
    old = current
    if h.is_trial:
        bad("A free trial lasts 7 days and can't be extended. Start a paid plan instead.")
    else:
        h.plan_end_date = new_end
        h.plan_end_notice_sent_at = None
    wallet = db.query(HospitalWallet).filter(HospitalWallet.hospital_id == h.id).first()
    if wallet and wallet.plan_year_end:
        wallet.plan_year_end = new_end
    for t in db.query(CreditTopup).filter(CreditTopup.hospital_id == h.id, CreditTopup.expires_at != None).all():  # noqa: E711
        t.expires_at = new_end
    note = ""
    if not h.is_active and h.deactivation_reason in ("trial_ended", "plan_ended"):
        if plan_phase(h) == "ended":
            db.rollback()
            bad("That extension is too short: the hospital would still be past its end date.")
        h.is_active, h.deactivation_reason, h.deactivated_at = True, None, None
        note = " and reactivated"
    stage_action(db, actor, "hospital_extended", "hospital", h.id, h.name,
                 f"End {old:%d %b %Y} -> {new_end:%d %b %Y}{note}. Reason: {reason}", hospital_id=h.id)
    db.commit()
    return h


# ---------------- start a trial (only for a hospital that never paid) ----------------
def start_trial(db: Session, actor, h: Hospital) -> Hospital:
    if db.query(SubscriptionPayment.id).filter(SubscriptionPayment.hospital_id == h.id).first():
        bad("This hospital has paid before. Use Change plan or Renew instead of a trial.")
    if h.is_trial:
        bad("This hospital is already on a free trial.")
    plan, variant = _pick(db, h.facility_type, TRIAL_PLAN_CODE, None)
    check_fits(db, h, h.facility_type, plan, variant.doctors)
    now = now_ist_naive()
    h.plan_id, h.doctors_allowed, h.is_trial = plan.id, variant.doctors, True
    h.trial_started_at, h.trial_ends_at = now, now + timedelta(days=plan.trial_days or 7)
    h.plan_start_date = h.plan_end_date = None
    h.is_active, h.deactivation_reason, h.deactivated_at = True, None, None
    stage_action(db, actor, "hospital_trial_started", "hospital", h.id, h.name, f"{plan.trial_days or 7} days, {plan.trial_credits or 0} credits", hospital_id=h.id)
    ce.grant_plan_credits(db, h, "plan_grant", now)
    return h


# ---------------- renew / start a paid plan ----------------
def renew(db: Session, actor, h: Hospital, d: dict):
    old_plan = db.query(Plan).filter(Plan.id == h.plan_id).first()
    ft = d.get("facility_type") or h.facility_type
    code = d.get("plan_code") or (None if h.is_trial else (old_plan.code if old_plan and ft == h.facility_type else None))
    if not code:
        bad("Choose a plan.")
    doctors = d.get("doctors") or (None if h.is_trial or ft != h.facility_type else h.doctors_allowed)
    plan, variant = _pick(db, ft, code, doctors)
    check_fits(db, h, ft, plan, variant.doctors)
    sb._require_company_details(sb.get_company_settings(db))

    start = parse_date(d.get("start_date"), "Start date")
    if start is None:
        start = h.plan_end_date if (h.plan_end_date and not h.is_trial) else today()
    end = start + relativedelta(years=1)
    prior = db.query(func.count(SubscriptionPayment.id)).filter(SubscriptionPayment.hospital_id == h.id).scalar() or 0
    year = int(d.get("year_number") or (2 if prior else 1))
    if year not in (1, 2):
        bad("Price year must be 1 (Year 1 price) or 2 (Year 2 onwards price).")

    old_n = h.doctors_allowed
    h.facility_type, h.plan_id, h.doctors_allowed = ft, plan.id, variant.doctors
    h.plan_start_date, h.plan_end_date, h.plan_year_number = start, end, year
    h.is_trial, h.trial_ends_at = False, None
    h.plan_end_notice_sent_at = None
    reactivated = False
    if not h.is_active and h.deactivation_reason in ("trial_ended", "plan_ended"):
        h.is_active, h.deactivation_reason, h.deactivated_at = True, None, None
        reactivated = True
    payment = _record_payment(db, actor, h, plan, variant, year, start, end, d)
    doc = sb.issue_for_payment(db, payment, actor)
    stage_action(db, actor, "hospital_renewed", "hospital", h.id, h.name,
                 f"{plan.name}, {variant.doctors} doctor(s), {start:%d %b %Y} to {end:%d %b %Y}, Rs {payment.amount:,.0f} (Year {year} price)"
                 + (", reactivated" if reactivated else ""), hospital_id=h.id)
    ce.grant_plan_credits(db, h, "renewal")            # commits; the old year's credits expire
    return h, payment, doc, reactivated