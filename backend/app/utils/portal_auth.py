import calendar
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.utils.jwt_compat import jwt, JWTError
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.portal import PatientAccount
from app.utils.auth import is_token_blacklisted, token_predates_password_change, bcrypt_slot

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
portal_security = HTTPBearer()


def hash_password(password: str) -> str:
    with bcrypt_slot():
        return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    with bcrypt_slot():
        return pwd_context.verify(password, password_hash)


def create_portal_access_token(account_id: int, auth_at=None) -> str:
    """auth_at = when this sign-in originally began (UTC, naive). Refreshed tokens keep it, so the
    session can never be extended past PORTAL_SESSION_MAX_MINUTES from the original sign-in."""
    now = datetime.utcnow()
    auth_at = auth_at or now
    hard_stop = auth_at + timedelta(minutes=settings.PORTAL_SESSION_MAX_MINUTES)
    payload = {
        "sub": str(account_id),
        "type": "portal",
        "iat": now,
        "auth_at": calendar.timegm(auth_at.utctimetuple()),
        "exp": min(now + timedelta(minutes=settings.PORTAL_ACCESS_TOKEN_EXPIRE_MINUTES), hard_stop),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def portal_session_started_at(token: str):
    """When this sign-in began (UTC, naive). Tokens issued before the auth_at claim existed use iat."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return datetime.utcfromtimestamp(int(payload.get("auth_at") or payload.get("iat")))
    except (JWTError, TypeError, ValueError):
        return None


def create_invite_token(phone: str, hospital_id: int, patient_id: int) -> str:
    payload = {
        "phone": phone,
        "hospital_id": hospital_id,
        "patient_id": patient_id,
        "purpose": "invite",
        "exp": datetime.utcnow() + timedelta(days=settings.PORTAL_INVITE_EXPIRE_DAYS),
    }
    return jwt.encode(payload, settings.PORTAL_INVITE_SECRET, algorithm=settings.ALGORITHM)


def decode_invite_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.PORTAL_INVITE_SECRET, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=400, detail="Invalid or expired invite link")


def create_link_confirm_token(phone: str, hospital_id: int, patient_id: int, display_name: str) -> str:
    payload = {
        "phone": phone,
        "hospital_id": hospital_id,
        "patient_id": patient_id,
        "display_name": display_name,
        "purpose": "link_confirm",
        "exp": datetime.utcnow() + timedelta(hours=settings.PORTAL_LINK_CONFIRM_EXPIRE_HOURS),
    }
    return jwt.encode(payload, settings.PORTAL_INVITE_SECRET, algorithm=settings.ALGORITHM)


def decode_link_confirm_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.PORTAL_INVITE_SECRET, algorithms=[settings.ALGORITHM])
        if payload.get("purpose") != "link_confirm":
            raise JWTError()
        return payload
    except JWTError:
        raise HTTPException(status_code=400, detail="This confirmation link is invalid or has expired")


def create_portal_register_token(phone: str) -> str:
    """Issued after a patient proved the temporary password; lets them set their own."""
    now = datetime.utcnow()
    return jwt.encode(
        {"type": "portal_register", "sub": phone, "iat": now, "exp": now + timedelta(minutes=15)},
        settings.SECRET_KEY, algorithm=settings.ALGORITHM
    )


def verify_portal_register_token(token: str):
    """Returns the phone number the token was issued for, or None."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
    if payload.get("type") != "portal_register":
        return None
    return payload.get("sub")


def get_current_patient_account(
    credentials: HTTPAuthorizationCredentials = Depends(portal_security),
    db: Session = Depends(get_db),
) -> PatientAccount:
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "portal":
            raise HTTPException(status_code=401, detail="Not a portal session")
        account_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    if is_token_blacklisted(credentials.credentials, db):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    account = db.query(PatientAccount).filter(PatientAccount.id == account_id).first()
    if not account or not account.is_active:
        raise HTTPException(status_code=401, detail="Account not found")
    if token_predates_password_change(payload, account.password_changed_at):
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return account