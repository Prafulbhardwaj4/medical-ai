"""Staff creation through the real API: only the roles the plan includes, doctor count with the admin as doctor 1."""
import itertools

import pytest

from plan_helpers import plan_kwargs

_n = itertools.count(1)

ROLES = ["receptionist", "nurse", "doctor", "lab", "pharmacy", "assistant"]
ALLOWED = {
    ("clinic", "basic"): {"receptionist", "nurse", "doctor"},
    ("clinic", "plus"): {"receptionist", "nurse", "doctor", "lab", "pharmacy"},
    ("nursing_home", "basic"): {"receptionist", "nurse", "doctor", "lab", "pharmacy", "assistant"},
    ("hospital", "basic"): {"receptionist", "nurse", "doctor", "lab", "pharmacy", "assistant"},
}
for _ft in ("clinic", "nursing_home", "hospital"):
    for _code in ("dictation", "consultation"):
        ALLOWED[(_ft, _code)] = ALLOWED[(_ft, "plus" if _ft == "clinic" else "basic")]


def _body(h, role):
    n = next(_n)
    return {"hospital_id": h.id, "name": f"Staff {n}", "email": f"staff{n}@h{h.id}.test", "phone": f"98765{n:05d}",
            "role": role, "registration_number": "REG1" if role == "doctor" else ""}


@pytest.mark.parametrize("ftype,code", sorted(ALLOWED))
def test_admin_can_create_only_the_roles_the_plan_includes(client, db, make_hospital, make_user, auth_headers, ftype, code):
    h = make_hospital("H", **plan_kwargs(db, ftype, code, doctors=7))
    admin = make_user(h, "admin")
    for role in ROLES:
        r = client.post("/admin/doctors", json=_body(h, role), headers=auth_headers(admin))
        if role in ALLOWED[(ftype, code)]:
            assert r.status_code == 201, (ftype, code, role, r.text)
        else:
            assert r.status_code == 403, (ftype, code, role, r.status_code)
            assert "not included in your plan" in r.json()["detail"]


def test_admin_cannot_create_another_admin_or_super_admin(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("H", **plan_kwargs(db, "hospital", "basic"))
    admin = make_user(h, "admin")
    for role in ("admin", "super_admin", "sub_admin", "compounder"):
        r = client.post("/admin/doctors", json=_body(h, role), headers=auth_headers(admin))
        assert r.status_code in (400, 403), (role, r.status_code)


def test_super_admin_is_held_to_the_plan_roles_too(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("H", **plan_kwargs(db, "clinic", "basic"))
    sa = make_user(None, "super_admin")
    assert client.post("/admin/doctors", json=_body(h, "lab"), headers=auth_headers(sa)).status_code == 403
    assert client.post("/admin/doctors", json=_body(h, "nurse"), headers=auth_headers(sa)).status_code == 201


def test_the_admin_counts_as_doctor_one(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("H", **plan_kwargs(db, "clinic", "basic", doctors=1))   # 1 included
    admin = make_user(h, "admin")
    r = client.post("/admin/doctors", json=_body(h, "doctor"), headers=auth_headers(admin))
    assert r.status_code == 403 and "includes 1 doctor" in r.json()["detail"]
    h.doctors_allowed = 2
    db.commit()
    assert client.post("/admin/doctors", json=_body(h, "doctor"), headers=auth_headers(admin)).status_code == 201
    r = client.post("/admin/doctors", json=_body(h, "doctor"), headers=auth_headers(admin))
    assert r.status_code == 403


def test_hospital_staff_user_cap_is_35_and_doctors_are_not_counted(client, db, make_hospital, make_user, auth_headers):
    h = make_hospital("H", **plan_kwargs(db, "hospital", "basic"))
    admin = make_user(h, "admin")                       # the admin is a doctor, not a staff user
    for _ in range(35):
        make_user(h, "receptionist")
    r = client.post("/admin/doctors", json=_body(h, "nurse"), headers=auth_headers(admin))
    assert r.status_code == 403 and "35" in r.json()["detail"]
    assert client.post("/admin/doctors", json=_body(h, "doctor"), headers=auth_headers(admin)).status_code == 201