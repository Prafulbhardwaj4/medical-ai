"""One logging setup for the whole app: one handler on stdout, one line per record."""
import json
import logging
import os
import re
import sys
import traceback
from datetime import datetime

from app.utils.request_id import request_id_var
from app.utils.timezone import IST

# Database errors and messages can quote row values; take those out of every line.
_SCRUB = (
    (re.compile(r"(DETAIL:|Key \().*", re.S), "[database detail removed]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"(?<![\w.])(\+?91[- ]?)?[6-9]\d{9}(?![\w.])"), "[phone]"),
)


def scrub(text: str) -> str:
    for pattern, replacement in _SCRUB:
        text = pattern.sub(replacement, text)
    return text


class OneLineFormatter(logging.Formatter):
    # Log times are IST even though the server clock is UTC.
    converter = staticmethod(lambda ts: datetime.fromtimestamp(ts, IST).timetuple())

    def formatException(self, exc_info):
        # Where it failed and the exception type, never the message: it can contain patient data.
        return "".join(traceback.format_tb(exc_info[2])) + exc_info[0].__name__

    def format(self, record):
        record.exc_text = None
        text = scrub(super().format(record))
        return text.replace("\r\n", " | ").replace("\n", " | ")


class JsonFormatter(OneLineFormatter):
    def format(self, record):
        entry = {"time": self.formatTime(record), "level": record.levelname, "logger": record.name,
                 "request_id": request_id_var.get(), "message": scrub(record.getMessage()).replace("\r\n", " | ").replace("\n", " | ")}
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Safe to call more than once: it always leaves exactly one handler on the root logger."""
    lvl = getattr(logging, str(level or "INFO").upper(), None)
    if not isinstance(lvl, int):
        lvl = logging.INFO
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    if os.getenv("LOG_FORMAT", "json").lower() == "text":
        handler.setFormatter(OneLineFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    else:
        handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(lvl)
    # uvicorn's own handlers would print every line a second time; let them flow through the root handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
    # The access log prints query strings (patient names, phone numbers); the app logs REQ/RES itself.
    logging.getLogger("uvicorn.access").disabled = True