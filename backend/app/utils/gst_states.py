"""Indian state / UT names and their GST state codes (the first two digits of a GSTIN)."""
import re

STATE_CODES = {
    "jammu and kashmir": "01", "himachal pradesh": "02", "punjab": "03", "chandigarh": "04", "uttarakhand": "05",
    "haryana": "06", "delhi": "07", "rajasthan": "08", "uttar pradesh": "09", "bihar": "10", "sikkim": "11",
    "arunachal pradesh": "12", "nagaland": "13", "manipur": "14", "mizoram": "15", "tripura": "16",
    "meghalaya": "17", "assam": "18", "west bengal": "19", "jharkhand": "20", "odisha": "21", "chhattisgarh": "22",
    "madhya pradesh": "23", "gujarat": "24", "dadra and nagar haveli and daman and diu": "26", "maharashtra": "27",
    "karnataka": "29", "goa": "30", "lakshadweep": "31", "kerala": "32", "tamil nadu": "33", "puducherry": "34",
    "andaman and nicobar islands": "35", "telangana": "36", "andhra pradesh": "37", "ladakh": "38",
}
_ALIASES = {
    "orissa": "odisha", "pondicherry": "puducherry", "uttaranchal": "uttarakhand", "nct of delhi": "delhi",
    "new delhi": "delhi", "andaman and nicobar": "andaman and nicobar islands", "daman and diu": "dadra and nagar haveli and daman and diu",
    "dadra and nagar haveli": "dadra and nagar haveli and daman and diu", "j&k": "jammu and kashmir",
}
_NAME_BY_CODE = {v: k for k, v in STATE_CODES.items()}

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")


def _norm(name) -> str:
    s = re.sub(r"\s+", " ", str(name or "").lower().replace("&", " and ")).strip()
    s = re.sub(r"[^a-z ]", "", s).strip()
    return _ALIASES.get(s, s)


def state_code(name):
    """'Haryana' -> '06'; unknown or empty -> None."""
    return STATE_CODES.get(_norm(name))


def state_name(code):
    n = _NAME_BY_CODE.get(str(code or ""))
    return n.title().replace(" And ", " and ") if n else None


def place_label(name):
    code = state_code(name)
    return f"{str(name).strip()} ({code})" if name and code else (str(name).strip() if name else "")