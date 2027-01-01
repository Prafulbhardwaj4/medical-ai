"""Who is publicly visible and what is on the shelf. Worked out from dates on every request,
so a late nightly job can never leave a page public."""
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import and_, func, not_

from app.config import settings
from app.models.hospital import Hospital
from app.models.hospital_medicine import HospitalMedicine
from app.models.master_medicine import MasterMedicine
from app.models.medicine_batch import MedicineBatch
from app.models.pharmacy import PharmacyFile, PharmacyProfile
from app.utils.timezone import ist_today, now_ist_naive

REQUIRED_KINDS = {"front_photo", "pharmacist_photo", "owner_photo", "licence_copy"}
PUBLIC_PHOTOS = {"front": "front_photo", "pharmacist": "pharmacist_photo", "owner": "owner_photo"}


@dataclass
class Entry:
    profile: PharmacyProfile
    hospital: Hospital
    grace: bool
    files: dict  # kind -> newest usable PharmacyFile


def _grace_state(p, now):
    """True = grace, False = live, None = hidden."""
    trial_over = p.status == "trial" and p.trial_end and now >= p.trial_end
    if p.status != "grace" and not trial_over:
        return False
    days = p.grace_days if p.grace_days is not None else settings.PHARMACY_GRACE_DAYS
    if p.trial_end and now >= p.trial_end + timedelta(days=days):
        return None
    return True


def visible(db, username: str = None) -> list:
    now = now_ist_naive()
    q = db.query(PharmacyProfile, Hospital).join(Hospital, Hospital.id == PharmacyProfile.hospital_id).filter(
        Hospital.is_active == True, PharmacyProfile.public_page_enabled == True,  # noqa: E712
        PharmacyProfile.status != "inactive")
    if username:
        q = q.filter(PharmacyProfile.username == username)
    rows = q.all()
    files = {}
    if rows:
        for f in db.query(PharmacyFile).filter(
                PharmacyFile.hospital_id.in_([h.id for _, h in rows]),
                PharmacyFile.status.in_(("pending", "approved"))).order_by(PharmacyFile.id):
            files.setdefault(f.hospital_id, {})[f.kind] = f
    out = []
    for p, h in rows:
        own = files.get(h.id, {})
        grace = _grace_state(p, now)
        overdue = p.documents_due_at and now > p.documents_due_at and not REQUIRED_KINDS <= set(own)
        # a trial account starts without pharmacist details; the directive page needs them
        if grace is not None and not overdue and p.pharmacist_name and p.pharmacist_reg_no:
            out.append(Entry(p, h, grace, own))
    return out


def medicine_query(db, hospital_ids):
    """Rows of (HospitalMedicine, pack price, available)."""
    expired = db.query(MedicineBatch.medicine_id.label("mid"), func.sum(MedicineBatch.quantity).label("qty")).filter(
        MedicineBatch.hospital_id.in_(hospital_ids), MedicineBatch.quantity > 0,
        MedicineBatch.expiry_date < ist_today()).group_by(MedicineBatch.medicine_id).subquery()
    price = func.coalesce(HospitalMedicine.price_per_pack, HospitalMedicine.price * HospitalMedicine.pack_size)
    # untracked stock (NULL) is shown as not available: we do not claim what we cannot see
    available = (func.coalesce(HospitalMedicine.stock_quantity, 0) - func.coalesce(expired.c.qty, 0)) > 0
    hidden = [s.strip().lower() for s in settings.PHARMACY_PUBLIC_HIDE_SCHEDULES.split(",") if s.strip()]
    q = db.query(HospitalMedicine, price.label("price"), available.label("available")) \
        .outerjoin(expired, expired.c.mid == HospitalMedicine.id) \
        .outerjoin(MasterMedicine, MasterMedicine.id == HospitalMedicine.master_medicine_id) \
        .filter(HospitalMedicine.hospital_id.in_(hospital_ids), HospitalMedicine.is_active == True,  # noqa: E712
                price.isnot(None), func.lower(HospitalMedicine.schedule).notin_(hidden),
                not_(and_(MasterMedicine.id.isnot(None), MasterMedicine.verified == True,  # noqa: E712
                          func.lower(MasterMedicine.schedule).in_(hidden))))
    return q, price, available


def like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def medicine_name(m) -> str:
    return " ".join(x for x in (m.brand_name or m.generic_name, m.strength) if x)