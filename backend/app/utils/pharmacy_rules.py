import re

RESERVED_USERNAMES = frozenset({
    "admin", "administrator", "login", "logout", "signup", "register", "api", "app", "www",
    "pharmacy", "pharmacies", "pharmacy-list", "search", "states", "cities", "medicine", "medicines",
    "solutions", "pricing", "privacy", "terms", "security", "verify", "portal", "patient",
    "support", "help", "about", "contact", "static", "assets", "scribekare", "fsda", "government",
})


def clean_username(value) -> str:
    """Returns the username, or raises ValueError with a code the frontend translates."""
    name = (value or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9-]{4,30}", name):
        raise ValueError("username_format")
    if name in RESERVED_USERNAMES:
        raise ValueError("username_reserved")
    return name


def clean_licence_no(value) -> str:
    """One spelling per licence, so the unique index cannot be dodged with spaces or case."""
    licence = re.sub(r"\s+", "", value or "").upper()
    if not re.fullmatch(r"[A-Z0-9/\-().,]{3,60}", licence):
        raise ValueError("licence_format")
    return licence