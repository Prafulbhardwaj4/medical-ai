"""The pharmacy's own status, details, documents, QR and counter sign. Admin only, except /status."""
import io
import uuid
from typing import Optional

import qrcode
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from PIL import Image, ImageOps
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.hospital import Hospital
from app.models.pharmacy import PharmacyFile, PharmacyProfile
from app.services import pharmacy_lifecycle, pharmacy_otp, pharmacy_public, storage
from app.services import phone_change as pc
from app.utils.audit import log_action
from app.utils.roles import require_roles, require_super_admin
from app.utils.route_limits import per_ip_limit
from app.utils.text_safety import SafeTextModel
from app.utils.timezone import now_ist_naive

router = APIRouter(prefix="/pharmacy-account", tags=["pharmacy-account"])
MAX_BYTES, MAX_PIXELS = 5 * 1024 * 1024, 40_000_000
CONSENT = ("I confirm I may upload this file and agree that ScribeKare stores it and shows pharmacy, "
           "pharmacist and owner photos on the public pharmacy page. / "
           "मैं पुष्टि करता/करती हूँ कि यह file upload करने का अधिकार है और ScribeKare इसे रख सकता है; "
           "pharmacy, pharmacist और मालिक की फ़ोटो public page पर दिखेंगी।")
_upload_limit = per_ip_limit("pharmacy_upload", "20/minute", "100/hour")
owner = require_roles("admin")
staff = require_roles("admin", "pharmacy")


def _profile(db, user) -> PharmacyProfile:
    p = db.query(PharmacyProfile).filter(PharmacyProfile.hospital_id == user.hospital_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Not found")
    return p


@router.get("/status")
def status(user=Depends(staff), db: Session = Depends(get_db)):
    p = _profile(db, user)
    return {**pharmacy_lifecycle.state(db, p), "username": p.username, "consent_text": CONSENT,
            "public_page": bool(pharmacy_public.visible(db, p.username))}


def _webp(img, side) -> bytes:
    copy = img.copy()
    copy.thumbnail((side, side))
    out = io.BytesIO()
    copy.save(out, "WEBP", quality=82)  # no exif argument, so EXIF and GPS are dropped
    return out.getvalue()


def _open_image(data: bytes):
    try:
        img = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if img.width * img.height > MAX_PIXELS:
            raise ValueError
        return ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="file_type")


@router.post("/files", status_code=201)
def upload(request: Request, kind: str = Form(...), consent: bool = Form(False),
           file: UploadFile = File(...), user=Depends(owner), db: Session = Depends(get_db)):
    _upload_limit(request)
    return _store(db, _profile(db, user), user, kind, consent, file, CONSENT)


@router.post("/assisted/{hospital_id}/files", status_code=201)
def assisted_upload(hospital_id: int, kind: str = Form(...), consent: bool = Form(False),
                    file: UploadFile = File(...), user=Depends(require_super_admin), db: Session = Depends(get_db)):
    p = db.query(PharmacyProfile).filter(PharmacyProfile.hospital_id == hospital_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Not found")
    result = _store(db, p, user, kind, consent, file, "Uploaded by ScribeKare on the pharmacy's written request.")
    log_action(db, user, action="pharmacy_file_uploaded", target_type="pharmacy", target_id=hospital_id,
               details=f"kind={kind}", hospital_id=hospital_id)
    return result


def _store(db, p, user, kind, consent, file, consent_text):
    if kind not in pharmacy_public.REQUIRED_KINDS:
        raise HTTPException(status_code=400, detail="file_kind")
    if not consent:
        raise HTTPException(status_code=400, detail="consent_required")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="file_too_large")
    img = _open_image(data)
    base = f"pharmacy/{p.hospital_id}/{uuid.uuid4().hex}"
    keys = {"storage_key": (f"{base}.webp", 2000), "thumb_key": (f"{base}_t.webp", 200),
            "medium_key": (f"{base}_m.webp", 800)}
    for key, side in keys.values():
        storage.put_bytes(key, _webp(img, side))
    db.query(PharmacyFile).filter(
        PharmacyFile.hospital_id == p.hospital_id, PharmacyFile.kind == kind,
        PharmacyFile.status.in_(("pending", "approved"))).update({"status": "replaced"}, synchronize_session=False)
    db.add(PharmacyFile(hospital_id=p.hospital_id, kind=kind, consent_by=user.id, consent_at=now_ist_naive(),
                        consent_text=consent_text, uploaded_by=user.id,
                        **{name: key for name, (key, _) in keys.items()}))
    db.commit()
    return pharmacy_lifecycle.state(db, p)


def _public_url(db, user):
    p = _profile(db, user)
    if not p.qr_enabled or not pharmacy_public.visible(db, p.username):
        raise HTTPException(status_code=403, detail="qr_off")
    return p, f"{settings.PUBLIC_FRONTEND_URL.rstrip('/')}/pharmacy-list/{p.username}"


def _qr_png(url) -> bytes:
    out = io.BytesIO()
    qrcode.make(url, box_size=12, border=4).save(out, "PNG")
    return out.getvalue()


def _download(data, media, name):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "Cache-Control": "no-store"})


@router.get("/qr.png")
def qr(user=Depends(owner), db: Session = Depends(get_db)):
    p, url = _public_url(db, user)
    return _download(_qr_png(url), "image/png", f"{p.username}-qr.png")


@router.get("/counter-sign.pdf")
def counter_sign(user=Depends(owner), db: Session = Depends(get_db)):
    p, url = _public_url(db, user)
    name = db.query(Hospital.name).filter(Hospital.id == p.hospital_id).scalar()
    out = io.BytesIO()
    width, height = A4
    page = canvas.Canvas(out, pagesize=A4)
    page.setFont("Helvetica-Bold", 28)
    y = height - 100
    for line in simpleSplit(name, "Helvetica-Bold", 28, width - 80):
        page.drawCentredString(width / 2, y, line)
        y -= 34
    page.drawImage(ImageReader(io.BytesIO(_qr_png(url))), (width - 340) / 2, y - 370, 340, 340)
    page.setFont("Helvetica", 20)
    page.drawCentredString(width / 2, y - 410, "Scan to see medicines and prices")
    page.setFont("Helvetica", 13)
    page.drawCentredString(width / 2, y - 440, url)
    page.save()
    return _download(out.getvalue(), "application/pdf", f"{p.username}-counter-sign.pdf")

class ProfileIn(SafeTextModel):
    owner_name: str
    email: str
    pharmacist_name: str
    pharmacist_reg_no: str
    mobile: str
    address: str
    city: str
    state: str
    mobile_change_id: Optional[int] = None
    address_change_id: Optional[int] = None


def _details(p, h):
    return {"username": p.username, "name": h.name, "licence_no": p.licence_no, "owner_name": p.owner_name,
            "email": p.email, "pharmacist_name": p.pharmacist_name, "pharmacist_reg_no": p.pharmacist_reg_no,
            "mobile": p.mobile, "address": h.address or "", "city": h.city or "", "state": h.state or ""}


@router.get("/profile")
def profile(user=Depends(owner), db: Session = Depends(get_db)):
    p = _profile(db, user)
    return _details(p, db.get(Hospital, p.hospital_id))


@router.post("/address-code")
def address_code(request: Request, user=Depends(owner), db: Session = Depends(get_db)):
    _upload_limit(request)
    return {"request_id": pharmacy_otp.send_to_registered(db, user, _profile(db, user).mobile)}


@router.patch("/profile")
def edit_profile(body: ProfileIn, user=Depends(owner), db: Session = Depends(get_db)):
    p = _profile(db, user)
    h = db.get(Hospital, p.hospital_id)
    new = {k: v.strip() for k, v in body.model_dump(exclude={"mobile_change_id", "address_change_id"}).items()}
    if not all(v for k, v in new.items() if k != "email") or any(len(v) > 200 for v in new.values()):
        raise HTTPException(status_code=400, detail="field_required")
    if any(new[k] != (getattr(h, k) or "") for k in ("address", "city", "state")):
        pc.require_verified(db, user, "staff", user.id, p.mobile, body.address_change_id)  # code to the current number
    if new["mobile"] != p.mobile:
        pc.require_verified(db, user, "staff", user.id, new["mobile"], body.mobile_change_id)  # code to the new number
        new["mobile"] = pc.clean_new_phone(new["mobile"])
    for key in ("owner_name", "email", "pharmacist_name", "pharmacist_reg_no", "mobile"):
        setattr(p, key, new[key])
    h.address, h.city, h.state = new["address"], new["city"], new["state"]
    db.commit()
    return _details(p, h)