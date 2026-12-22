"""Smoke test of each portal's main screen call, per plan: the right role gets 200, a plan without the feature gets 403."""
import pytest

from plan_helpers import plan_kwargs

PLANS = [("clinic", "basic"), ("clinic", "plus"), ("clinic", "dictation"), ("clinic", "consultation"),
         ("nursing_home", "basic"), ("nursing_home", "dictation"), ("nursing_home", "consultation"),
         ("hospital", "basic"), ("hospital", "dictation"), ("hospital", "consultation")]

# (role, path, feature the plan must have, or None = every plan)
SCREENS = [
    ("receptionist", "/patients/queue/today", None),
    ("doctor", "/consultations/today", None),
    ("nurse", "/nurses/vitals-queue", None),
    ("admin", "/plan/me", None),
    ("lab", "/lab/queue", "lab"),
    ("pharmacy", "/pharmacy/queue", "pharmacy"),
    ("receptionist", "/admissions/active", "ipd"),
    ("doctor", "/admissions/active", "ipd"),
    ("nurse", "/admissions/active", "ipd"),
]


def _has(ftype, code, feature):
    if feature is None:
        return True
    if feature in ("lab", "pharmacy"):
        return not (ftype == "clinic" and code == "basic")
    if feature == "ipd":
        return ftype != "clinic"
    raise AssertionError(feature)


@pytest.mark.parametrize("ftype,code", PLANS)
def test_each_portal_main_screen(client, db, make_hospital, make_user, auth_headers, ftype, code):
    h = make_hospital("H", **plan_kwargs(db, ftype, code))
    for role, path, feature in SCREENS:
        user = make_user(h, role)
        r = client.get(path, headers=auth_headers(user))
        if _has(ftype, code, feature):
            assert r.status_code == 200, (ftype, code, role, path, r.status_code, r.text[:150])
        else:
            assert r.status_code == 403, (ftype, code, role, path, r.status_code)
            assert r.json().get("detail")