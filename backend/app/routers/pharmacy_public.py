import hashlib
import logging
import re
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.hospital_medicine import HospitalMedicine as Med
from app.schemas import pharmacy_public as out
from app.services import pharmacy_public as svc
from app.services import storage
from app.utils.rate_limit import FailureThrottle, client_ip
from app.utils.route_limits import per_ip_limit

logger = logging.getLogger("pharmacy_public")
HEADERS = {"Cache-Control": "public, max-age=60", "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"}
_api_limit = per_ip_limit("pharmacy_public", "120/minute", "2000/hour")
_photo_limit = per_ip_limit("pharmacy_photo", "300/minute")
_misses = FailureThrottle(30, 600, name="pharmacy_miss")


def _guard(request: Request, response: Response):
    limit = _photo_limit if "/photos/" in request.url.path else _api_limit
    try:
        limit(request)
    except HTTPException:
        logger.warning("rate limit hit ip=%s", client_ip(request))
        raise
    response.headers.update(HEADERS)


router = APIRouter(prefix="/public/pharmacies", tags=["pharmacy-public"], dependencies=[Depends(_guard)])


def _not_found():
    return HTTPException(status_code=404, detail="Not found", headers={"Cache-Control": "no-store"})


def _one(db, request, username):
    """Unknown, inactive and hidden pharmacies give exactly the same answer."""
    ip = client_ip(request)
    if _misses.is_blocked(ip):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")
    username = username.lower()
    found = svc.visible(db, username) if re.fullmatch(r"[a-z0-9-]{4,30}", username) else []
    if not found:
        _misses.record_failure(ip)
        if _misses.is_blocked(ip):
            logger.warning("possible username enumeration ip=%s", ip)
        raise _not_found()
    return found[0]


def _live(db, state=None, city=None):
    def same(have, want):
        return not want or (have or "").strip().lower() == want.strip().lower()
    return [e for e in svc.visible(db) if not e.grace
            and same(e.hospital.state, state) and same(e.hospital.city, city)]


def _photo_url(e, short, size):
    return f"/public/pharmacies/{e.profile.username}/photos/{short}/{size}"


def _card(e):
    return {"username": e.profile.username, "name": e.hospital.name, "locality": e.hospital.address,
            "city": e.hospital.city,
            "photo_url": _photo_url(e, "front", "thumb") if "front_photo" in e.files else None}


def _card_page(entries, seed, page, size):
    seed = seed or str(int(time.time() // 1800))  # new order every 30 minutes; the visitor keeps this seed
    entries.sort(key=lambda e: hashlib.sha256(f"{seed}:{e.profile.username}".encode()).hexdigest())
    return {"items": [_card(e) for e in entries[(page - 1) * size:page * size]],
            "total": len(entries), "page": page, "seed": seed}


def _place():
    return Query(..., min_length=2, max_length=80)  # one object per parameter: FastAPI writes the name into it
Page = Query(1, ge=1, le=500)
Size = Query(20, ge=1, le=50)
Seed = Query(None, max_length=16, pattern="^[A-Za-z0-9]+$")


def _names(values):
    """One entry per place: "Bijnor" and "bijnor " must not look like two cities."""
    seen = {}
    for v in sorted(x.strip() for x in values if x and x.strip()):
        seen.setdefault(v.lower(), v)
    return sorted(seen.values())


@router.get("", response_model=out.CardPage)
def in_city(state: str = _place(), city: str = _place(), seed: str = Seed, page: int = Page,
            page_size: int = Size, db: Session = Depends(get_db)):
    return _card_page(_live(db, state, city), seed, page, page_size)


@router.get("/states", response_model=list[str])
def states(db: Session = Depends(get_db)):
    return _names(e.hospital.state for e in _live(db))


@router.get("/cities", response_model=list[str])
def cities(state: str = _place(), db: Session = Depends(get_db)):
    return _names(e.hospital.city for e in _live(db, state))


@router.get("/search/pharmacies", response_model=out.CardPage)
def search_pharmacies(q: str = Query(..., min_length=2, max_length=60), state: str = Query(None, max_length=80),
                      city: str = Query(None, max_length=80), seed: str = Seed, page: int = Page,
                      page_size: int = Size, db: Session = Depends(get_db)):
    term = q.strip().lower()
    found = [e for e in _live(db, state, city) if term in e.hospital.name.lower()]
    return _card_page(found, seed, page, page_size)


@router.get("/search/medicines", response_model=out.HitPage)
def search_medicines(state: str = _place(), city: str = _place(), q: str = Query(..., min_length=2, max_length=60),
                     sort: Literal["price_asc", "price_desc"] = "price_asc", page: int = Page,
                     page_size: int = Size, db: Session = Depends(get_db)):
    by_id = {e.hospital.id: e for e in _live(db, state, city)}
    if not by_id:
        return {"items": [], "total": 0, "page": page}
    query, price, available = svc.medicine_query(db, list(by_id))
    term = svc.like(q.strip())
    query = query.filter(available, or_(*(c.ilike(term, escape="\\")
                                          for c in (Med.generic_name, Med.brand_name, Med.brand_names))))
    total = query.count()
    order = price.asc() if sort == "price_asc" else price.desc()
    rows = query.order_by(order, Med.id).offset((page - 1) * page_size).limit(page_size).all()
    items = [{"username": by_id[m.hospital_id].profile.username, "pharmacy_name": by_id[m.hospital_id].hospital.name,
              "term": m.brand_name or m.generic_name,
              "medicine_name": svc.medicine_name(m), "price": round(p, 2), "pack_size": m.pack_size}
             for m, p, _ in rows]
    return {"items": items, "total": total, "page": page}


@router.get("/{username}", response_model=out.PharmacyPage)
def pharmacy_page(username: str, request: Request, q: str = Query("", max_length=60),
                  type: str = Query("", max_length=20), page: int = Page, page_size: int = Size,
                  db: Session = Depends(get_db)):
    e = _one(db, request, username)
    query, _, _ = svc.medicine_query(db, [e.hospital.id])
    types = sorted({t for (t,) in query.with_entities(Med.dosage_forms).distinct() if t})
    if q.strip():
        term = svc.like(q.strip())
        query = query.filter(or_(*(c.ilike(term, escape="\\")
                                   for c in (Med.generic_name, Med.brand_name, Med.brand_names))))
    if type:
        query = query.filter(func.lower(Med.dosage_forms) == type.lower())
    total = query.count()
    rows = query.order_by(func.lower(func.coalesce(Med.brand_name, Med.generic_name)), Med.id) \
        .offset((page - 1) * page_size).limit(page_size).all()
    as_of = e.profile.last_stock_updated_at
    return {
        "username": e.profile.username, "name": e.hospital.name, "locality": e.hospital.address,
        "city": e.hospital.city, "state": e.hospital.state, "stale": e.grace,
        "prices_as_of": as_of.date().isoformat() if as_of else None, "types": types,
        "items": [{"name": svc.medicine_name(m), "generic_name": m.generic_name, "type": m.dosage_forms,
                   "price": round(p, 2), "pack_size": m.pack_size, "available": None if e.grace else bool(a)}
                  for m, p, a in rows],
        "total": total, "page": page,
    }


@router.get("/{username}/details", response_model=out.Details)
def details(username: str, request: Request, db: Session = Depends(get_db)):
    e = _one(db, request, username)
    p, h = e.profile, e.hospital
    photos = {short: {"thumb": _photo_url(e, short, "thumb"), "medium": _photo_url(e, short, "medium")}
              for short, kind in svc.PUBLIC_PHOTOS.items() if kind in e.files}
    return {"username": p.username, "name": h.name, "licence_no": p.licence_no, "licence_holder": p.licence_holder,
            "owner_name": p.owner_name, "pharmacist_name": p.pharmacist_name,
            "pharmacist_reg_no": p.pharmacist_reg_no, "mobile": p.mobile, "email": p.email,
            "address": h.address, "city": h.city, "state": h.state, "photos": photos}


@router.get("/{username}/photos/{kind}/{size}")
def photo(username: str, kind: str, size: Literal["thumb", "medium"], request: Request,
          db: Session = Depends(get_db)):
    e = _one(db, request, username)
    row = e.files.get(svc.PUBLIC_PHOTOS.get(kind, ""))
    data = storage.get_bytes(row.thumb_key if size == "thumb" else row.medium_key) if row else None
    if data is None:
        raise _not_found()
    return Response(content=data, media_type="image/webp", headers=HEADERS)