"""Medicine schedule labels come from our drug lists only, never from the AI or the browser."""
import re

_RANK = {"otc": 0, "h": 1, "h1": 2, "x": 3}
UNVERIFIED = "rx_verify"
LABELS = {"otc": "OTC", "h": "H", "h1": "H1", "x": "X", UNVERIFIED: "Rx - verify"}


def normalize(value) -> str:
    v = str(value or "").strip().lower()
    return v if v in _RANK else UNVERIFIED


def label(value) -> str:
    return LABELS[normalize(value)]


def _key(text) -> str:
    return re.sub(r"[^a-z0-9+]", "", str(text or "").lower())


def _query_keys(med: dict) -> set:
    keys = set()
    for text in (med.get("brand_name"), med.get("name")):
        text = str(text or "").strip()
        bare = re.sub(r"\s*\d+(\.\d+)?\s*(mg|mcg|g|ml|iu|%)$", "", text, flags=re.IGNORECASE)
        keys.update(k for k in (_key(text), _key(bare)) if k)
    return keys


def _add(index: dict, name, schedule):
    k, s = _key(name), str(schedule or "").strip().lower()
    if k and s in _RANK and _RANK[s] >= _RANK.get(index.get(k), -1):
        index[k] = s  # the strictest entry wins


def apply_schedules(db, hospital_id: int, medicines) -> list:
    """Sets each medicine's schedule from the hospital's list and the verified master list, else rx_verify."""
    from app.models.hospital_medicine import HospitalMedicine
    from app.models.master_medicine import MasterMedicine
    meds = [dict(m) for m in (medicines or []) if isinstance(m, dict)]
    if not meds:
        return []
    own, master, copied_unchecked = {}, {}, {}
    for r in db.query(MasterMedicine).filter(MasterMedicine.is_active == True):  # noqa: E712
        if r.verified:
            for name in [r.generic_name, *(r.brand_names or "").split(";")]:
                _add(master, name, r.schedule)
        else:
            copied_unchecked[r.id] = r.schedule
    for r in db.query(HospitalMedicine).filter(HospitalMedicine.hospital_id == hospital_id,
                                               HospitalMedicine.is_active == True):  # noqa: E712
        if copied_unchecked.get(r.master_medicine_id) == r.schedule:
            continue  # copied as it was from an unverified master entry
        for name in [r.generic_name, r.brand_name, *(r.brand_names or "").split(",")]:
            _add(own, name, r.schedule)
    for m in meds:
        keys = _query_keys(m)
        hits = [index[k] for index in (own, master) for k in keys if k in index]  # the strictest of both
        m["schedule"] = max(hits, key=_RANK.get) if hits else UNVERIFIED
    return meds