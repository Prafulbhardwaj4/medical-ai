"""Batch A: overload protection (no deadlock, fast 503), pool timeout, health probe, bcrypt gate."""
import asyncio
import threading
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.requests import HTTPConnection

from app import database, main
from app.config import settings
from app.utils import auth as auth_utils


@pytest.fixture(autouse=True)
def _fresh_gate():
    database.reset_overload_gate()
    yield
    database.reset_overload_gate()


def _http():
    return HTTPConnection({"type": "http", "headers": []})


def _ws():
    return HTTPConnection({"type": "websocket", "headers": []})


def test_cap_is_below_the_pool_size(monkeypatch):
    monkeypatch.setattr(settings, "DB_POOL_SIZE", 5)
    monkeypatch.setattr(settings, "DB_MAX_OVERFLOW", 10)
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 0)
    assert database._compute_cap() == 12            # 15 connections - 3 kept free
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 500)
    assert database._compute_cap() == 14            # a configured value is still kept below the pool size
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 4)
    assert database._compute_cap() == 4


def test_requests_over_the_cap_are_refused_with_503_and_recover(monkeypatch):
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 2)
    monkeypatch.setattr(settings, "SHED_QUEUE_WAIT_SECONDS", 0)

    async def scenario():
        g1, g2 = database.get_db(_http()), database.get_db(_http())
        await g1.__anext__()
        await g2.__anext__()
        g3 = database.get_db(_http())
        with pytest.raises(HTTPException) as exc:
            await g3.__anext__()
        assert exc.value.status_code == 503 and exc.value.headers["Retry-After"] == "2"
        assert database.overload_stats()["inflight"] == 2 and database.overload_stats()["shed_total"] == 1
        await g1.aclose()                            # a request finishes ...
        g4 = database.get_db(_http())
        await g4.__anext__()                          # ... and the next one is served again
        await g4.aclose()
        await g2.aclose()
        assert database.overload_stats()["inflight"] == 0

    asyncio.run(scenario())


def test_a_waiting_request_gets_the_slot_when_one_frees_up(monkeypatch):
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 1)
    monkeypatch.setattr(settings, "SHED_QUEUE_WAIT_SECONDS", 2)

    async def scenario():
        g1 = database.get_db(_http())
        await g1.__anext__()
        waiter = asyncio.ensure_future(database.get_db(_http()).__anext__())
        await asyncio.sleep(0.1)
        assert not waiter.done()
        await g1.aclose()
        await asyncio.wait_for(waiter, 1)

    asyncio.run(scenario())


def test_a_request_that_waits_too_long_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 1)
    monkeypatch.setattr(settings, "SHED_QUEUE_WAIT_SECONDS", 0.2)

    async def scenario():
        g1 = database.get_db(_http())
        await g1.__anext__()
        t0 = time.monotonic()
        with pytest.raises(HTTPException) as exc:
            await database.get_db(_http()).__anext__()
        assert exc.value.status_code == 503 and time.monotonic() - t0 < 1.5
        await g1.aclose()
        assert database.overload_stats()["inflight"] == 0   # the refused request did not leak a slot

    asyncio.run(scenario())


def test_websockets_do_not_use_a_slot(monkeypatch):
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 1)
    monkeypatch.setattr(settings, "SHED_QUEUE_WAIT_SECONDS", 0)

    async def scenario():
        w1, w2 = database.get_db(_ws()), database.get_db(_ws())
        await w1.__anext__()
        await w2.__anext__()
        assert database.overload_stats()["inflight"] == 0
        await w1.aclose()
        await w2.aclose()

    asyncio.run(scenario())


def test_endpoint_answers_503_when_all_slots_are_taken(monkeypatch, make_hospital, make_user, auth_headers):
    monkeypatch.setattr(settings, "MAX_INFLIGHT_REQUESTS", 1)
    monkeypatch.setattr(settings, "SHED_QUEUE_WAIT_SECONDS", 0)
    user = make_user(make_hospital(), "receptionist")
    headers = auth_headers(user)
    client = TestClient(main.app, raise_server_exceptions=False)
    assert client.get("/auth/me", headers=headers).status_code == 200
    gate = database._get_gate()
    asyncio.run(gate.acquire())                       # something else is using the only slot
    r = client.get("/auth/me", headers=headers)
    assert r.status_code == 503 and r.headers["retry-after"] == "2"
    gate.release()
    assert client.get("/auth/me", headers=headers).status_code == 200


def test_pool_timeout_is_a_503_not_a_500():
    def boom():
        raise PoolTimeout("QueuePool limit of size 5 overflow 10 reached, connection timed out")

    main.app.add_api_route("/__batchA_pool", boom, methods=["GET"])
    r = TestClient(main.app, raise_server_exceptions=False).get("/__batchA_pool")
    assert r.status_code == 503 and r.headers["retry-after"] == "2"
    assert "QueuePool" not in r.text


def test_the_engine_has_a_short_pool_timeout():
    kwargs = database._engine_kwargs("postgresql://u:p@localhost/db")
    assert kwargs["pool_timeout"] == settings.DB_POOL_TIMEOUT_SECONDS <= 10


def test_health_answers_503_quickly_when_the_pool_is_stuck(monkeypatch):
    class StuckPool:
        def connect(self):
            time.sleep(2.5)                           # a pool with no free connection waits
            raise RuntimeError("timed out")

    monkeypatch.setattr(main, "engine", StuckPool())
    monkeypatch.setattr(settings, "HEALTH_DB_TIMEOUT_SECONDS", 1)
    t0 = time.monotonic()
    r = TestClient(main.app, raise_server_exceptions=False).get("/health")
    assert r.status_code == 503 and r.json()["database"] == "down"
    assert time.monotonic() - t0 < 2.2


def test_health_reports_the_load_numbers():
    body = TestClient(main.app).get("/health").json()
    assert {"inflight", "inflight_cap", "shed_total"} <= set(body)


def test_too_many_logins_at_once_get_503_instead_of_starving_the_server(monkeypatch):
    monkeypatch.setattr(settings, "BCRYPT_MAX_QUEUE", 1)
    with auth_utils.bcrypt_slot():                    # one hash is already running
        with pytest.raises(HTTPException) as exc:
            auth_utils.verify_password("x", "y")
        assert exc.value.status_code == 503
    h = auth_utils.hash_password("Str0ng!Pass#1")     # and it works again once the slot is free
    assert auth_utils.verify_password("Str0ng!Pass#1", h)


def test_only_a_few_hashes_run_at_the_same_time(monkeypatch):
    monkeypatch.setattr(settings, "BCRYPT_MAX_QUEUE", 50)
    running, peak, lock = 0, 0, threading.Lock()

    def work():
        nonlocal running, peak
        with auth_utils.bcrypt_slot():
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1

    threads = [threading.Thread(target=work) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 1 <= peak <= settings.BCRYPT_MAX_CONCURRENT