"""All dates and times are IST, never the server's or browser's UTC."""
import logging
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from app.utils.logging_setup import OneLineFormatter
from app.utils.timezone import parse_to_ist_naive

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
APP = Path(__file__).resolve().parents[1] / "app"


def test_browser_times_become_ist():
    assert parse_to_ist_naive("2026-01-01T20:00:00.000Z") == datetime(2026, 1, 2, 1, 30)
    assert parse_to_ist_naive("2026-01-01T20:00+05:30") == datetime(2026, 1, 1, 20, 0)
    assert parse_to_ist_naive("2026-01-01T20:00") == datetime(2026, 1, 1, 20, 0)


def test_log_times_are_ist():
    record = logging.LogRecord("t", logging.INFO, "f", 1, "m", None, None)
    record.created = 0  # 1 Jan 1970 00:00 UTC
    record.msecs = 0
    assert OneLineFormatter("%(asctime)s").format(record).startswith("1970-01-01 05:30:00")


def test_no_utc_dates_in_frontend():
    bad = re.compile(r"toISOString\(\)\.(slice|split)|valueAsDate")
    hits = [f"{path.name}:{n}" for folder in ("pages", "js")
            for path in (FRONTEND / folder).glob("*.*")
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if bad.search(line) and "IST_OFFSET_MS" not in line and not line.lstrip().startswith("//")]
    assert hits == []


def test_backend_never_uses_the_server_date():
    bad = re.compile(r"\bdate\.today\(|datetime\.now\(\)|datetime\.today\(")
    assert [p.name for p in APP.rglob("*.py") if bad.search(p.read_text(encoding="utf-8"))] == []


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_frontend_ist_helpers_ignore_device_zone():
    source = (FRONTEND / "js" / "api.js").read_text(encoding="utf-8")
    helpers = "\n".join(l for l in source.splitlines()
                        if l.startswith(("const IST_OFFSET_MS", "function istDate")))
    script = helpers + "\nconsole.log(istDateTimeStr(new Date('2026-01-01T20:00:00Z')), istDateStr(new Date('2026-01-01T20:00:00Z')));"
    for zone in ("UTC", "America/New_York", "Asia/Kolkata"):
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True,
                             env={**__import__("os").environ, "TZ": zone})
        assert out.stdout.split() == ["2026-01-02T01:30", "2026-01-02"]