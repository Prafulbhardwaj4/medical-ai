"""Super admin: add a pharmacy, change its tier, record a payment. Every action is audit-logged."""
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.pharmacy import PharmacyProfile, PharmacyTier, PharmacyTierHistory
from app.routers.admin import generate_doctor_uid
from app.routers.pharmacy_signup import LOGIN_DOMAIN, _free_username, _username_taken
from app.routers.superadmin_pharmacies import _get, _row
from app.services import pharmacy_tiers
from app.services import phone_change as pc
from app.services.hospital_admin import next_hospital_code
from app.services.whatsapp_flows import queue_staff_account_messages, temp_password_expiry
from app.utils.audit import log_action
from app.utils.auth import generate_temp_password, hash_password
from app.utils.pharmacy_rules import clean_licence_no, clean_username
from app.utils.roles import require_super_admin
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import ist_today, now_ist_naive

router = APIRouter(prefix="/admin/sa/pharmacies", tags=["superadmin-pharmacies"],
                   dependencies=[Depends(require_super_admin)])


class AddIn(SafeTextModel):
    name: str = Field(..., min_length=2, max_length=150)
    owner_name: str = Field(..., min_length=2, max_length=100)
    licence_no: str = Field(..., max_length=60)
    licence_holder: str = Field(..., min_length=2, max_length=100)
    pharmacist_name: str = Field(..., min_length=2, max_length=100)
    pharmacist_reg_no: str = Field(..., min_length=2, max_length=60)
    mobile: str = Field(..., max_length=20)
    email: str = Field("", max_length=150)
    address: str = Field(..., min_length=5, max_length=300)
    state: str = Field(..., min_length=2, max_length=80)
    city: str = Field(..., min_length=2, max_length=80)
    username: str = Field("", max_length=30)
    business_type: Literal["retail", "wholesale"] = "retail"
    tier_code: str = Field(..., max_length=30)


class TierIn(SafeTextModel):
    tier_code: str = Field(..., max_length=30)
    note: Optional[str] = Field(None, max_length=300)


class PaymentIn(SafeTextModel):
    amount: Decimal = Field(..., gt=0, le=1000000, decimal_places=2)
    paid_on: date
    note: Optional[str] = Field(None, max_length=300)


def _bad(code, status=400):
    raise HTTPException(status_code=status, detail=code)


@router.get("/tiers")
def tiers(db: Session = Depends(get_db)):
    pharmacy_tiers.get_tier(db, pharmacy_tiers.SIGNUP_TIER)
    rows = db.query(PharmacyTier).filter(PharmacyTier.is_active == True).order_by(  # noqa: E712
        PharmacyTier.sort_order, PharmacyTier.id)
    return [{"code": t.code, "name": t.name, "name_hi": t.name_hi, "billing_type": t.billing_type,
             "duration_days": t.duration_days,
             "price": float(t.price_per_period) if t.price_per_period is not None else None} for t in rows]


@router.get("/suggest-username")
def suggest_username(name: str = Query(..., min_length=2, max_length=150), db: Session = Depends(get_db)):
    return {"username": _free_username(db, name)}


@router.post("", status_code=201)
def add(body: AddIn, db: Session = Depends(get_db), current=Depends(require_super_admin)):
    d = {k: v.strip() for k, v in body.model_dump().items()}
    if any(not v for k, v in d.items() if k not in ("email", "username")):
        _bad("field_required")
    if d["email"] and not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,}", d["email"]):
        _bad("email_format")
    try:
        licence = clean_licence_no(d["licence_no"])
        username = clean_username(d["username"]) if d["username"] else _free_username(db, d["name"])
    except ValueError as exc:
        _bad(str(exc))
    mobile = pc.clean_new_phone(d["mobile"])
    if db.query(PharmacyProfile.id).filter(PharmacyProfile.licence_no == licence).first():
        _bad("licence_taken", 409)
    login_id = d["email"].lower()
    if not login_id or db.query(Doctor.id).filter(Doctor.email == login_id).first():
        login_id = f"{username}@{LOGIN_DOMAIN}"
    if _username_taken(db, username) or db.query(Doctor.id).filter(Doctor.email == login_id).first():
        _bad("username_taken", 409)
    now = now_ist_naive()
    try:
        h = Hospital(name=d["name"], address=d["address"], city=d["city"], state=d["state"],
                     hospital_code=next_hospital_code(db), facility_type="pharmacy", phone=mobile,
                     drug_licence_no=licence)
        db.add(h)
        db.flush()
        profile = PharmacyProfile(
            hospital_id=h.id, business_type=d["business_type"], username=username, licence_no=licence,
            licence_holder=d["licence_holder"], owner_name=d["owner_name"], mobile=mobile, email=d["email"],
            pharmacist_name=d["pharmacist_name"], pharmacist_reg_no=d["pharmacist_reg_no"])
        try:
            pharmacy_tiers.assign(db, profile, d["tier_code"], now, actor_id=current.id, action="created")
        except ValueError as exc:
            db.rollback()
            _bad(str(exc))
        db.add(profile)
        password = generate_temp_password()
        owner = Doctor(
            title="", name=d["owner_name"], email=login_id, phone=mobile, specialization="Pharmacy",
            clinic_name=h.name, hashed_password=hash_password(password), must_change_password=True,
            temp_password_expires_at=temp_password_expiry(), role=UserRole.admin, hospital_id=h.id,
            is_active=True, doctor_uid=generate_doctor_uid(db, h.hospital_code), is_main_doctor=True)
        db.add(owner)
        db.flush()
        if not queue_staff_account_messages(db, owner, h, password, creator=current, hospital_admin=True):
            db.rollback()
            _bad("otp_unavailable", 503)
        db.commit()
    except IntegrityError:
        db.rollback()
        _bad("try_again", 409)
    log_action(db, current, action="pharmacy_added", target_type="pharmacy", target_id=h.id,
               target_label=h.name, details=f"tier={profile.tier_code}; username={username}", hospital_id=h.id)
    return {**_row(db, profile, h, now), "login_id": login_id}


@router.post("/{hospital_id}/tier")
def change_tier(hospital_id: int, body: TierIn, db: Session = Depends(get_db),
                current=Depends(require_super_admin)):
    p, h = _get(db, hospital_id)
    now, old = now_ist_naive(), p.tier_code
    try:
        pharmacy_tiers.assign(db, p, body.tier_code, now, actor_id=current.id, note=body.note)
    except ValueError as exc:
        db.rollback()
        _bad(str(exc))
    db.commit()
    log_action(db, current, action="pharmacy_tier_changed", target_type="pharmacy", target_id=h.id,
               target_label=h.name, details=f"{old} -> {p.tier_code}", hospital_id=h.id)
    return _row(db, p, h, now)


@router.post("/{hospital_id}/payment")
def payment(hospital_id: int, body: PaymentIn, db: Session = Depends(get_db),
            current=Depends(require_super_admin)):
    p, h = _get(db, hospital_id)
    tier = pharmacy_tiers.get_tier(db, p.tier_code)
    if not tier or tier.billing_type != "monthly":
        _bad("not_paid_tier")
    if body.paid_on > ist_today():
        _bad("date_future")
    now = now_ist_naive()
    # a lapsed account starts its new period today; one still running gets the period added on
    p.paid_until = max(p.paid_until or now, now) + timedelta(days=tier.duration_days)
    if p.status != "inactive":
        p.status = "active"
    db.add(PharmacyTierHistory(
        hospital_id=h.id, from_tier=p.tier_code, tier_code=p.tier_code, action="payment",
        ends_at=p.paid_until, amount=body.amount, paid_on=body.paid_on, note=body.note, changed_by=current.id))
    db.commit()
    log_action(db, current, action="pharmacy_payment", target_type="pharmacy", target_id=h.id,
               target_label=h.name, details=f"amount={body.amount}; paid_on={body.paid_on}", hospital_id=h.id)
    return _row(db, p, h, now)