"""Allergy by drug class. A small curated table: it can warn, it can never prove a drug is safe."""
import re

_NSAIDS = ("aspirin", "ibuprofen", "diclofenac", "aceclofenac", "naproxen", "ketorolac", "nimesulide",
           "mefenamic", "indomethacin", "piroxicam", "etoricoxib", "combiflam", "brufen", "voveran", "zerodol")
# class: (words in the recorded allergy, words in the medicine name or brand)
CLASSES = {
    "penicillin": (("penicillin", "amoxicillin", "amoxycillin", "ampicillin", "augmentin"),
                   ("penicillin", "amoxicillin", "amoxycillin", "ampicillin", "cloxacillin", "dicloxacillin",
                    "flucloxacillin", "piperacillin", "amoxyclav", "amoxiclav", "coamoxiclav", "augmentin",
                    "clavam", "moxikind", "mox")),
    "sulfa": (("sulfa", "sulpha", "sulfonamide", "cotrimoxazole"),
              ("sulfa", "sulpha", "cotrimoxazole", "trimoxazole", "sulfamethoxazole", "sulfasalazine",
               "septran", "bactrim")),
    "NSAID": (("nsaid",) + _NSAIDS[:12], _NSAIDS),
}


def class_conflict(allergen: str, medicine: str):
    """The class shared by a recorded allergy and a medicine, else None."""
    allergen = (allergen or "").lower()
    words = re.findall(r"[a-z]+", (medicine or "").lower())
    joined = "".join(words)
    for cls, (triggers, drugs) in CLASSES.items():
        if any(t in allergen for t in triggers) and any(d in words or (len(d) >= 6 and d in joined) for d in drugs):
            return cls
    return None