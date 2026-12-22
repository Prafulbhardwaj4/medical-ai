"""Moves the app's clock. The app reads the time through app.utils.timezone, so one patch there
makes every record (created_at, token day, invoice date, credit ledger...) carry the simulated time."""
from datetime import datetime as _real_datetime, timedelta, timezone

import app.utils.timezone as tzmod

IST = timezone(timedelta(hours=5, minutes=30))
_state = {"now": None}


class _FakeDatetime(_real_datetime):
    @classmethod
    def now(cls, tz=None):
        base = _state["now"]
        if base is None:
            return _real_datetime.now(tz)
        aware = base.replace(tzinfo=IST)
        return aware if tz is None else aware.astimezone(tz)


def install():
    tzmod.datetime = _FakeDatetime


def uninstall():
    tzmod.datetime = _real_datetime
    _state["now"] = None


def set_time(dt):
    """dt = naive IST datetime."""
    _state["now"] = dt


def tick(minutes=0, seconds=0):
    _state["now"] = _state["now"] + timedelta(minutes=minutes, seconds=seconds)
    return _state["now"]


def now():
    return _state["now"]