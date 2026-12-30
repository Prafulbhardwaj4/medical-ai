"""Sends prepared WhatsApp messages through Meta's WhatsApp Cloud API (approved TEMPLATES only).

A row of the whatsapp_messages table is sent automatically only when it carries `wa_template` and
`wa_params_enc` (set by services/whatsapp_messages.py when the message is built). Everything else, and
every message that fails, stays in the staff "WhatsApp messages" list to be sent by hand.
"""
import json
import logging
import re
from dataclasses import dataclass
from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models.whatsapp_message import WhatsappMessage
from app.utils.timezone import now_ist_naive

logger = logging.getLogger("whatsapp_cloud")

# Approved template names, exactly as they appear in Meta's template list.
TPL_WELCOME = "welcome_intro"                          # Marketing, image header, 1 value: name
TPL_ACCOUNT_SETUP = "account_creation_confirmation_3"  # Utility, 1 value: name
TPL_CODE = "verify_code_1"                             # Authentication, 1 value: the code (+ copy-code button)
TPL_APPT_CONFIRMED = "appointment_confirmation_1"      # name, hospital, doctor, date, time
TPL_APPT_REMINDER = "appointment_reminder"             # name, hospital, date, time
TPL_APPT_RESCHEDULED = "appointment_reschedule_1"      # name, hospital, new date, new time
TPL_VISIT_TOKEN = "visit_token_details"                # name, hospital, queue number, doctor, room

HEADER_IMAGE_TEMPLATES = {TPL_WELCOME}   # these need the banner link at send time
COPY_CODE_TEMPLATES = {TPL_CODE}         # these need the code repeated in the copy-code button

# Errors that may succeed later (retry); every other error is final and the message is left for staff.
_TRANSIENT_CODES = {1, 2, 4, 17, 613, 130429, 131000, 131016}
_RANK = {"accepted": 0, "sent": 1, "delivered": 2, "read": 3}


@dataclass
class SendResult:
    ok: bool
    message_id: str = None
    error: str = None
    transient: bool = False


def meta_phone(phone) -> str:
    """Digits with country code, as Meta wants them. None when the number is not usable."""
    digits = re.sub(r"\D", "", phone or "")
    cc = settings.WHATSAPP_COUNTRY_CODE
    if len(digits) == 10:
        return cc + digits
    if len(digits) == 10 + len(cc) and digits.startswith(cc):
        return digits
    return None


def _param(value) -> dict:
    text = re.sub(r"[\r\n\t]+", " ", str(value if value is not None else "")).strip()
    text = re.sub(r" {2,}", " ", text)
    return {"type": "text", "text": (text or "-")[:1000]}  # Meta rejects empty values


def build_payload(to: str, template: str, params: list) -> dict:
    components = []
    if template in HEADER_IMAGE_TEMPLATES and settings.WHATSAPP_WELCOME_IMAGE_URL:
        components.append({"type": "header", "parameters": [
            {"type": "image", "image": {"link": settings.WHATSAPP_WELCOME_IMAGE_URL}}]})
    if params:
        components.append({"type": "body", "parameters": [_param(p) for p in params]})
    if template in COPY_CODE_TEMPLATES and params:
        components.append({"type": "button", "sub_type": "url", "index": "0", "parameters": [_param(params[0])]})
    return {
        "messaging_product": "whatsapp", "to": to, "type": "template",
        "template": {"name": template, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
                     "components": components},
    }


from app.utils.breaker import WHATSAPP


def send_template(to: str, template: str, params: list) -> SendResult:
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"}
    try:
        resp = httpx.post(url, json=build_payload(to, template, params), headers=headers, timeout=15)
    except httpx.HTTPError as e:
        WHATSAPP.failure()
        return SendResult(False, error=f"network: {type(e).__name__}", transient=True)
    WHATSAPP.failure() if resp.status_code >= 500 else WHATSAPP.success()
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200 and data.get("messages"):
        return SendResult(True, message_id=data["messages"][0].get("id"))
    err = data.get("error") or {}
    code = err.get("code")
    msg = (err.get("error_data") or {}).get("details") or err.get("message") or f"HTTP {resp.status_code}"
    transient = resp.status_code >= 500 or resp.status_code == 429 or code in _TRANSIENT_CODES
    return SendResult(False, error=f"{code or resp.status_code}: {str(msg)[:200]}", transient=transient)


def _load_params(row: WhatsappMessage):
    from app.services.whatsapp_messages import _fernet
    try:
        return json.loads(_fernet().decrypt(row.wa_params_enc.encode()).decode("utf-8"))
    except Exception:
        logger.error("Could not read the template values of whatsapp message %s", row.id)
        return None


def _give_up(row: WhatsappMessage, error: str) -> None:
    row.wa_error = error
    row.wa_attempts = settings.WHATSAPP_MAX_SEND_ATTEMPTS  # stays in the staff list, to be sent by hand


def dispatch_due(db: Session, limit: int = 25) -> dict:
    """Sends due messages one at a time (oldest first). Called every few seconds by the scheduler."""
    if not (settings.WHATSAPP_AUTO_SEND and settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID):
        return {"disabled": True}
    sent = failed = 0
    for _ in range(limit):
        if WHATSAPP.is_open():  # leave messages due, without using up their attempts
            break
        now = now_ist_naive()
        row = (db.query(WhatsappMessage)
               .filter(WhatsappMessage.status.in_(("due", "pending")), WhatsappMessage.is_sample == False,  # noqa: E712
                       WhatsappMessage.wa_template.isnot(None), WhatsappMessage.wa_params_enc.isnot(None),
                       WhatsappMessage.wa_attempts < settings.WHATSAPP_MAX_SEND_ATTEMPTS,
                       WhatsappMessage.due_at <= now,
                       (WhatsappMessage.expires_at.is_(None)) | (WhatsappMessage.expires_at > now))
               .order_by(WhatsappMessage.due_at, WhatsappMessage.id)
               .with_for_update(skip_locked=True).first())
        if row is None:
            break
        params = _load_params(row)
        to = meta_phone(row.recipient_phone)
        if params is None or to is None:
            _give_up(row, "unreadable values" if params is None else "not a valid mobile number")
            db.commit()
            failed += 1
            continue
        res = send_template(to, row.wa_template, params)
        if res.ok:
            row.status, row.prev_status, row.status_changed_at = "sent", None, now
            row.sent_marked_by, row.sent_marked_at = None, now
            row.wa_message_id, row.wa_status, row.wa_sent_at, row.wa_error = res.message_id, "accepted", now, None
            row.wa_params_enc = None
            row.secret_enc = None  # a password or code is deleted the moment it has been sent
            sent += 1
        else:
            failed += 1
            row.wa_attempts = (row.wa_attempts or 0) + 1
            row.wa_error = res.error
            if res.transient:
                row.due_at = now + timedelta(seconds=60 * row.wa_attempts)  # try again a little later
            else:
                _give_up(row, res.error)
            logger.warning("WhatsApp send failed (message %s, %s): %s", row.id, row.wa_template, res.error)
        db.commit()
    return {"sent": sent, "failed": failed}


def apply_receipt(db: Session, wa_message_id: str, status: str, error: str = None) -> bool:
    """Webhook receipt (sent / delivered / read / failed). Later states are never overwritten by earlier ones."""
    row = db.query(WhatsappMessage).filter(WhatsappMessage.wa_message_id == wa_message_id).first()
    if row is None:
        return False
    if status == "failed":
        row.wa_status, row.wa_error = "failed", (error or "failed")[:300]
    elif _RANK.get(status, -1) > _RANK.get(row.wa_status or "", -1) and row.wa_status != "failed":
        row.wa_status = status
    db.commit()
    return True