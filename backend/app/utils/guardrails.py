"""Code checks on the AI note against the transcript. It removes or flags; it never adds."""
import difflib
import logging
import re

from app.utils.patient_context import drug_keys
from app.utils.test_match import canon

logger = logging.getLogger(__name__)

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_OTHER = {"ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8,
          "nau": 9, "das": 10, "pandrah": 15, "bees": 20, "once": 1, "twice": 2, "half": 0.5, "aadha": 0.5}
_MAX_MG = {"paracetamol": 1000, "ibuprofen": 800, "diclofenac": 100, "amlodipine": 10, "telmisartan": 80,
           "metformin": 1000, "pantoprazole": 80, "domperidone": 20, "cetirizine": 10, "levocetirizine": 10,
           "atorvastatin": 80, "azithromycin": 1000, "amoxicillin": 1000, "prednisolone": 80, "thyroxine": 0.3,
           "levothyroxine": 0.3, "alprazolam": 2, "clonazepam": 4}
_FREQUENCY_CUE = re.compile(r"once|twice|thrice|times|daily|day|morning|noon|evening|night|bed|sos|need|hour|week|month|"
                            r"alternate|food|meal|stomach|breakfast|lunch|dinner|\bod\b|\bbd\b|\bbid\b|\btds\b|\btid\b|"
                            r"\bqid\b|\bhs\b|stat|subah|shaam|sham|raat|dopahar|baar|roz|din|khali|khane", re.IGNORECASE)


def numbers(text: str) -> set:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", str(text or "").lower())
    out = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    total, last = 0, None  # spoken words: "one forty five", "two hundred fifty"
    for word in re.findall(r"[a-z]+", text) + [""]:
        if word in _UNITS:
            total, last = total + _UNITS[word], "unit"
        elif word in _TENS:
            total, last = (total * 100 if last == "unit" else total) + _TENS[word], "ten"
        elif word in ("hundred", "thousand"):
            total, last = max(total, 1) * (100 if word == "hundred" else 1000), "big"
        elif not (word == "and" and last == "big"):
            if last:
                out.add(float(total))
            total, last = 0, None
            if word in _OTHER:
                out.add(float(_OTHER[word]))
    if re.search(r"\b(a|an) (day|week|month)\b", text):
        out.add(1.0)
    return out


def _heard_numbers(value: str, heard: set, text: str) -> bool:
    for n in numbers(value):
        converted = ((n / 7, "week"), (n / 30, "month"), (n / 1000, "gram"))
        if n not in heard and not any(c in heard and unit in text for c, unit in converted):
            return False
    return True


def _name_match(med: dict, words: list, flat: str, aliases: dict) -> str:
    """"yes", "close" (spelling differs) or "no"."""
    keys = drug_keys(med, aliases)
    names = [med.get("name"), med.get("brand_name"), *(b for b, g in aliases.items() if g in keys)]
    wanted = [w[0] for w in (re.findall(r"[a-z]{3,}", str(n or "").lower()) for n in names) if w]
    if any(w in words or (len(w) >= 5 and w in flat) for w in wanted):
        return "yes"
    close = any(len(w) >= 6 and difflib.get_close_matches(w, words, 1, 0.85) for w in wanted)
    return "close" if close else "no"


def _test_heard(name: str, words: set) -> bool:
    return all(w in words or (len(w) >= 5 and difflib.get_close_matches(w, words, 1, 0.85)) for w in canon(name).split())


def _misplaced(medicines: list, text: str, aliases: dict) -> list:
    """A dose or duration that was spoken, but only beside another medicine."""
    tokens = re.findall(r"[a-z]+|\d+(?:\.\d+)?", text)
    spots = []
    for med in medicines:
        keys = drug_keys(med, aliases)
        names = [med.get("name"), med.get("brand_name"), *(b for b, g in aliases.items() if g in keys)]
        firsts = {w[0] for w in (re.findall(r"[a-z]{3,}", str(n or "").lower()) for n in names) if w}
        spots.append([i for i, t in enumerate(tokens) if t in firsts])
    every = sorted(i for places in spots for i in places)
    out = []
    for med, places in zip(medicines, spots):
        if not places or len(every) == len(places):
            continue  # not locatable, or the only medicine
        near = []
        for at in places:  # from the name up to the next medicine
            before = max([i for i in every if i < at], default=-1)
            after = min([i for i in every if i > at], default=len(tokens))
            near += tokens[max(before + 1, at - 3) if before < 0 else at:after]  # later numbers belong to the earlier drug
        heard = numbers(" ".join(near))
        for field, label in (("dosage", "Dose"), ("duration", "Duration")):
            if med.get(field) and not _heard_numbers(med[field], heard, " ".join(near)):
                out.append(f"{label} for {med.get('name')} was said beside another medicine: check it")
    return out


def apply(note: dict, transcript: str, aliases: dict) -> list:
    """Edits the note in place and returns what the doctor must look at."""
    text = str(transcript or "").lower()
    letters = [c for c in text if c.isalpha()]
    # In a native-script transcript an English name cannot be checked, so nothing is removed, only flagged.
    checkable = sum(not c.isascii() for c in letters) <= 0.2 * len(letters)
    words = re.findall(r"[a-z]+", text)
    flat, heard, attention = "".join(words), numbers(text), []
    if not checkable:
        attention.append("The transcript is not in English script: check every medicine, dose and test yourself")

    kept, dropped = [], 0
    for med in note.get("medicines", []):
        name, check = med.get("name") or med.get("brand_name") or "", med.get("check") or ""
        if check.startswith("Copied"):
            kept.append(med)
            continue
        found = _name_match(med, words, flat, aliases) if checkable else "yes"
        if found == "no" and med.get("action") != "STOP" and not check:
            dropped += 1
            attention.append(f"Removed, not heard in the recording: {name}")
            continue
        if found == "close" or (found == "no" and not check):
            med["check"] = "Name differs from what was heard: confirm"
        if checkable:
            for field, label in (("dosage", "Dose"), ("duration", "Duration")):
                if med.get(field) and not _heard_numbers(med[field], heard, text):
                    attention.append(f"{label} for {name} was not heard, so it was left blank")
                    med[field] = ""
                    if field == "duration":
                        med["duration_days"] = None
            if med.get("frequency") and not _FREQUENCY_CUE.search(text):
                attention.append(f"Timing for {name} was not heard, so it was left blank")
                med["frequency"], med["times_per_day"] = "", None
        dose = re.search(r"(\d+(?:\.\d+)?)\s*(mcg|mg|g)\b", str(med.get("dosage") or "").lower())
        limit = next((v for k, v in _MAX_MG.items() if k in drug_keys(med, aliases)), None)
        if dose and limit and float(dose.group(1)) * {"mcg": 0.001, "mg": 1, "g": 1000}[dose.group(2)] > limit:
            attention.append(f"Unusual dose: {name} {med['dosage']}. Check the number and unit")
        kept.append(med)
    note["medicines"] = kept
    if checkable:
        attention += _misplaced(kept, text, aliases)

    heard_words = set(canon(text).split())
    tests = [str(t) for t in note.get("tests", []) if str(t).strip()]
    if checkable:
        removed = [t for t in tests if not _test_heard(t, heard_words)]
        tests = [t for t in tests if t not in removed]
        attention += [f"Removed, not heard in the recording: test {t}" for t in removed]
        dropped += len(removed)
        for key, value in (note.get("vitals") or {}).items():
            if value and not _heard_numbers(value, heard, text):
                note["vitals"][key] = ""
                attention.append(f"Vital {key} was not heard, so it was left blank")
    note["tests"] = tests
    if dropped:
        logger.warning("AI guardrail removed %d untraceable item(s)", dropped)  # counts only, never the words

    actions = {m.get("action") for m in kept}
    safety_nets = (
        (r"emergency|immediately|turant|at once|rush to|\bto the er\b", note.get("red_flags"), "An emergency warning may be missing"),
        (r"\bstop\b|discontinue|band kar", actions & {"STOP", "REPLACE"}, "A stop instruction may be missing"),
        (r"allerg", note.get("allergies"), "An allergy may be missing"),
    )
    attention += [message for cue, captured, message in safety_nets if re.search(cue, text) and not captured]

    complaint = str(note.get("chief_complaint") or "").lower()
    for term in set(re.findall(r"\b(?:no|not|without|denies)\s+([a-z]{4,})", text)):
        if re.search(rf"\b{term}\b", complaint) and not re.search(rf"\b(?:no|not|without|denies)\b[^.;]*\b{term}\b", complaint):
            attention.append(f"\"No {term}\" was said: check the complaint")
    diagnosis = [w for w in re.findall(r"[a-z]{5,}", str(note.get("diagnosis") or "").lower())
                 if w not in ("suspected", "likely", "probable", "provisional")]
    if checkable and diagnosis and not any(difflib.get_close_matches(w, words, 1, 0.8) for w in diagnosis):
        attention.append("The diagnosis wording was not heard: check it")
    return attention