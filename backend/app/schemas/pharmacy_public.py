"""Whitelist of what the public may see. A field that is not declared here cannot leave the API."""
from typing import Optional

from pydantic import BaseModel


class Card(BaseModel):
    username: str
    name: str
    locality: Optional[str]
    city: Optional[str]
    photo_url: Optional[str]


class CardPage(BaseModel):
    items: list[Card]
    total: int
    page: int
    seed: str


class MedicineHit(BaseModel):
    username: str
    pharmacy_name: str
    medicine_name: str
    term: str  # what the pharmacy page searches for
    price: float
    pack_size: int


class HitPage(BaseModel):
    items: list[MedicineHit]
    total: int
    page: int


class Medicine(BaseModel):
    name: str
    generic_name: str
    type: Optional[str]
    price: float
    pack_size: int
    available: Optional[bool]  # None = not published (grace)


class PharmacyPage(BaseModel):
    username: str
    name: str
    locality: Optional[str]
    city: Optional[str]
    state: Optional[str]
    stale: bool
    prices_as_of: Optional[str]
    types: list[str]
    items: list[Medicine]
    total: int
    page: int


class Photo(BaseModel):
    thumb: str
    medium: str


class Details(BaseModel):
    username: str
    name: str
    licence_no: str
    licence_holder: str
    owner_name: str
    pharmacist_name: str
    pharmacist_reg_no: str
    mobile: str
    email: str
    address: Optional[str]
    city: Optional[str]
    state: Optional[str]
    photos: dict[str, Photo]