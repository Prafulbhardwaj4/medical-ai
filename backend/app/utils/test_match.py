"""One spoken test -> exactly one entry: hospital list (with price), then master list, then as spoken."""
import re

_SYNONYMS = {
    "cbc": ("complete blood count", "complete blood picture", "complete haemogram", "haemogram", "hemogram", "cbp"),
    "lft": ("liver function test", "liver function"),
    "kft": ("kidney function test", "kidney function", "renal function test", "renal function", "rft"),
    "hba1c": ("glycated haemoglobin", "glycated hemoglobin", "glycosylated haemoglobin", "hb a1c", "a1c"),
    "ecg": ("electrocardiogram", "ekg"),
    "2decho": ("2d echo", "2 d echo", "echocardiography", "echocardiogram", "echo"),
    "fbs": ("fasting blood sugar", "fasting sugar"),
    "ppbs": ("post prandial blood sugar", "postprandial blood sugar", "pp sugar"),
    "rbs": ("random blood sugar", "random sugar"),
    "tsh": ("thyroid stimulating hormone",),
    "urinerm": ("urine routine and microscopy", "urine routine examination", "urine routine", "urine r m"),
    "xray chest": ("chest xray", "cxr"),
}
_PHRASES = {p: canon for canon, phrases in _SYNONYMS.items() for p in phrases}
_PATTERN = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _PHRASES), key=len, reverse=True)) + r")\b")
_FILLER = {"test", "tests", "level", "levels", "serum", "profile", "report", "the", "for", "of", "a", "an"}
_PLAIN_ONLY = re.compile(r"xray|ultrasound|\busg\b|sonograph|\bct\b|\bmri\b|\bhiv\b")  # no price, no auto-match


def canon(text) -> str:
    t = re.sub(r"\bx[\s\-]*ray", "xray", str(text or "").lower())
    t = " ".join(re.sub(r"[^\w]+", " ", t).split())
    t = _PATTERN.sub(lambda m: _PHRASES[m.group(1)], t)
    return " ".join(w for w in t.split() if w not in _FILLER)


def _keys(name, aliases) -> list:
    texts = [name, re.sub(r"\(.*?\)", " ", name or ""), *re.findall(r"\((.*?)\)", name or ""),
             *re.split(r"[,;|]", aliases or "")]
    return [set(c.split()) for c in (canon(t) for t in texts) if c]


def match(said: str, items: list):
    """items: (object, name, aliases). Returns (object or None, needs_check)."""
    words = set(canon(said).split())
    keyed = [(obj, _keys(name, aliases)) for obj, name, aliases in items]
    exact = [obj for obj, keys in keyed if words in keys]
    if exact:
        return exact[0], len(exact) > 1
    # a longer name that contains everything said; never a shorter one ("Dengue" is not "Dengue NS1")
    wider = sorted(((min(len(k - words) for k in keys if words < k), i, obj)
                    for i, (obj, keys) in enumerate(keyed) if any(words < k for k in keys)))
    if not wider:
        return None, False
    if len(wider) > 1 and wider[0][0] == wider[1][0]:
        return None, True
    return wider[0][2], True


def dedupe(tests: list, transcript: str) -> list:
    heard = f" {canon(transcript)} "
    named = {}
    for t in tests:
        c = canon(t)
        if c:
            named.setdefault(c, str(t).strip())
    keep = []
    for c, name in named.items():
        longer = [o for o in named if set(c.split()) < set(o.split())]
        # A fragment goes when every mention of it came with the rest of a longer test ("NS1 antigen for dengue").
        mentions = heard.count(f" {c} ")
        if any(mentions <= min(heard.split().count(w) for w in set(o.split()) - set(c.split())) for o in longer):
            continue
        keep.append(name)
    return keep


def finalize(db, hospital_id: int, tests: list, transcript: str):
    from app.models.master_test import MasterTest
    from app.models.test_catalog import TestCatalogItem
    own = [(c, c.name, c.aliases) for c in db.query(TestCatalogItem).filter(
        TestCatalogItem.hospital_id == hospital_id, TestCatalogItem.is_active == True)]  # noqa: E712
    master = [(t, t.name, t.aliases) for t in db.query(MasterTest).filter(MasterTest.is_active == True)]  # noqa: E712
    out, notes, used = [], [], set()
    for said in dedupe(tests, transcript):
        row = {"raw_term": said, "test_id": None, "test_name": said, "fee": None}
        if not _PLAIN_ONLY.search(canon(said)):
            item, unsure = match(said, own)
            if item:
                row.update(test_id=item.id, test_name=item.name, fee=item.fee)
            elif not unsure:
                item, unsure = match(said, master)
                if item:
                    row["test_name"] = item.name
            if unsure:
                notes.append(f"Check the test \"{said}\": " + (f"matched to {row['test_name']}" if item else "several tests fit"))
        if row["test_name"].lower() not in used:
            used.add(row["test_name"].lower())
            out.append(row)
    return out, notes