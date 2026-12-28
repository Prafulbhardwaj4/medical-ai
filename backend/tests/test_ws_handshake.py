"""Scribe websocket handshake: who is let in, and the close code for everyone else."""
import pytest
from starlette.websockets import WebSocketDisconnect

import app.routers.consultations as cons
from app.models.credits import HospitalWallet
from app.models.doctor import Doctor, UserRole
from app.models.hospital import Hospital
from app.models.plan import Plan
from test_phase3_ws_ticket import env, _world, _ticket  # noqa: F401  (env is a fixture)


@pytest.fixture(autouse=True)
def _open_stream(monkeypatch, env):  # noqa: F811
    async def _stream(audio_q, transcript_q):
        while await audio_q.get() is not None:
            pass
        await transcript_q.put({"type": "end"})
    monkeypatch.setattr(cons, "stream_transcribe", _stream)


def _url(p, ticket=None):
    return f"/consultations/ws/transcribe/{p.id}" + (f"?ticket={ticket}" if ticket else "")


def _close_code(client, url):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(url) as ws:
            ws.receive_text()
    return e.value.code


def _assert_connected(client, url):
    with client.websocket_connect(url) as ws:
        ws.send_json({"type": "pause"})
        assert ws.receive_json() == {"type": "paused"}


def _admin(db, hospital):
    a = Doctor(name="a", email="a@x.in", phone="9", specialization="GP", hashed_password="x",
               hospital_id=hospital.id, role=UserRole("admin"))
    db.add(a)
    db.commit()
    return a


def test_doctor_connects(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    _assert_connected(client, _url(p, _ticket(client, state, users, p)))


def test_admin_in_doctor_view_connects(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    state["user_id"] = _admin(db, h).id
    res = client.post(f"/consultations/ws-ticket/{p.id}", headers={"X-Act-As": "doctor"})
    assert res.status_code == 200, res.text
    _assert_connected(client, _url(p, res.json()["ticket"]))


def test_admin_outside_doctor_view_gets_no_ticket(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    state["user_id"] = _admin(db, h).id
    assert client.post(f"/consultations/ws-ticket/{p.id}").status_code == 403


def test_missing_token(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    assert _close_code(client, _url(p)) == 4001


def test_wrong_plan(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    t = _ticket(client, state, users, p)
    h.plan_id = db.query(Plan).filter_by(facility_type="hospital", code="basic").one().id
    db.commit()
    with client.websocket_connect(_url(p, t)) as ws:
        assert ws.receive_json()["reason"] == "not_included_in_plan"
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4002


def test_no_credits(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    t = _ticket(client, state, users, p)
    db.query(HospitalWallet).filter_by(hospital_id=h.id).one().pool_remaining_units = 0
    db.commit()
    with client.websocket_connect(_url(p, t)) as ws:
        assert ws.receive_json()["reason"] == "credits_finished"
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_text()
    assert e.value.code == 4005


def test_wrong_hospital(env):  # noqa: F811
    db, state, client = env
    h, users, p = _world(db)
    t = _ticket(client, state, users, p)
    other = Hospital(name="Other", hospital_code="HC2")
    db.add(other)
    db.flush()
    p.hospital_id = other.id
    db.commit()
    assert _close_code(client, _url(p, t)) == 4003