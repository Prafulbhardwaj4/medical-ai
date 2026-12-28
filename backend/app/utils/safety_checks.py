"""Deterministic warnings for the doctor. Short curated tables: silence never means "safe"."""
import re

from app.utils.drug_classes import class_conflict
from app.utils.note_fields import active
from app.utils.patient_context import drug_keys

_CLASSES = {
    "NSAID": "aspirin ibuprofen diclofenac aceclofenac naproxen ketorolac nimesulide etoricoxib piroxicam indomethacin mefenamic",
    "PPI": "pantoprazole omeprazole rabeprazole esomeprazole lansoprazole",
    "ACE inhibitor": "enalapril ramipril lisinopril perindopril captopril",
    "ARB": "telmisartan losartan olmesartan valsartan irbesartan candesartan",
    "statin": "atorvastatin rosuvastatin simvastatin",
    "beta blocker": "atenolol metoprolol propranolol bisoprolol carvedilol nebivolol",
    "calcium channel blocker": "amlodipine cilnidipine nifedipine diltiazem verapamil",
    "sulfonylurea": "glimepiride gliclazide glibenclamide glipizide",
    "antihistamine": "cetirizine levocetirizine fexofenadine loratadine chlorpheniramine",
    "SSRI": "sertraline escitalopram fluoxetine paroxetine citalopram",
    "benzodiazepine": "alprazolam clonazepam diazepam lorazepam",
    "anticoagulant": "warfarin acenocoumarol apixaban rivaroxaban dabigatran heparin enoxaparin",
}
# (one side, other side, what to check). A side is a class name above or a drug name.
_PAIRS = [
    ("ACE inhibitor", "ARB", "two drugs acting on the same system: potassium and kidney function"),
    ("ACE inhibitor", "spironolactone", "high potassium"), ("ARB", "spironolactone", "high potassium"),
    ("NSAID", "anticoagulant", "bleeding"), ("anticoagulant", "clopidogrel", "bleeding"),
    ("clopidogrel", "omeprazole", "clopidogrel may work less"), ("clopidogrel", "esomeprazole", "clopidogrel may work less"),
    ("domperidone", "azithromycin", "heart rhythm (QT)"), ("domperidone", "clarithromycin", "heart rhythm (QT)"),
    ("domperidone", "erythromycin", "heart rhythm (QT)"), ("domperidone", "fluconazole", "heart rhythm (QT)"),
    ("domperidone", "ketoconazole", "heart rhythm (QT)"), ("sildenafil", "nitroglycerin", "dangerous fall in BP"),
    ("sildenafil", "isosorbide", "dangerous fall in BP"), ("statin", "clarithromycin", "muscle damage"),
    ("warfarin", "fluconazole", "bleeding"), ("warfarin", "metronidazole", "bleeding"),
    ("tramadol", "SSRI", "serotonin syndrome and seizures"), ("digoxin", "amiodarone", "digoxin level"),
    ("methotrexate", "NSAID", "methotrexate toxicity"),
]


def _words(med: dict, aliases: dict) -> set:
    words = set(re.findall(r"[a-z]+", f"{med.get('name') or ''} {med.get('brand_name') or ''}".lower()))
    return words | drug_keys(med, aliases)


def _classes(words: set) -> set:
    return {cls for cls, drugs in _CLASSES.items() if words & set(drugs.split())}


def check(medicines: list, others: list, allergies: list, tests: list, ctx: dict) -> list:
    aliases, warnings = ctx["aliases"], []
    lines = active(medicines)
    for m in lines:
        for allergen in allergies:
            name = str(m.get("name") or "")
            if (len(allergen) >= 3 and allergen.lower() in name.lower()) or class_conflict(allergen, f"{name} {m.get('brand_name') or ''}"):
                warnings.append(f"ALLERGY: {name} - patient is allergic to {allergen}")
    everything = [(m, _words(m, aliases), drug_keys(m, aliases)) for m in lines + others]
    for i, (a, words_a, keys_a) in enumerate(everything):
        for j in range(i + 1, len(everything)):
            b, words_b, keys_b = everything[j]
            if i >= len(lines):  # both already being taken before today
                break
            pair = f"{a.get('name')} + {b.get('name')}"
            if keys_a & keys_b:
                warnings.append(f"Same medicine twice: {pair}")
                continue
            for cls in sorted(_classes(words_a) & _classes(words_b)):
                warnings.append(f"Two medicines of one class ({cls}): {pair}")
            left, right = words_a | _classes(words_a), words_b | _classes(words_b)
            for one, two, why in _PAIRS:
                if (one in left and two in right) or (two in left and one in right):
                    warnings.append(f"Check interaction: {pair} - {why}")
    flat = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())
    recent = {flat(name): when for name, when in sorted(ctx["tests"], key=lambda t: t[1])}
    for t in tests:
        if flat(t) in recent:
            warnings.append(f"Hint: {t} was already advised on {recent[flat(t)].strftime('%d %b %Y')}")
    return list(dict.fromkeys(warnings))