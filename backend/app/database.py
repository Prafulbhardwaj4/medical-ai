import asyncio
import logging
import time
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.config import settings

_log = logging.getLogger("medscribe")


def _database_url(url: str = None) -> str:
    """DATABASE_URL, with sslmode=require added for PostgreSQL when DB_REQUIRE_SSL=true.
    An sslmode already present in the URL is never overridden. SQLite is never touched."""
    url = url or settings.DATABASE_URL
    if "sqlite" in url:
        return url
    try:
        parsed = make_url(url)
    except Exception:
        return url
    has_sslmode = "sslmode" in (parsed.query or {})
    if settings.DB_REQUIRE_SSL and not has_sslmode:
        parsed = parsed.update_query_dict({"sslmode": "require"})
        return parsed.render_as_string(hide_password=False)
    if not settings.DB_REQUIRE_SSL and not has_sslmode:
        from app.config import _is_production
        if _is_production(settings):
            _log.warning("DATABASE_URL has no sslmode and DB_REQUIRE_SSL is not set: the database connection "
                         "may be unencrypted. Set DB_REQUIRE_SSL=true (or add ?sslmode=require to the URL).")
    return url


def _engine_kwargs(url: str = None) -> dict:
    url = url or settings.DATABASE_URL
    kwargs = {
        # Bound parameters (patient data) must never appear in error messages or logs.
        "hide_parameters": True,
    }
    if "sqlite" in url:
        kwargs["connect_args"] = {"check_same_thread": False}
        return kwargs
    kwargs.update(
        pool_pre_ping=True,                                   # drop dead connections instead of failing a request
        pool_recycle=max(60, int(settings.DB_POOL_RECYCLE_SECONDS)),
        pool_size=max(1, int(settings.DB_POOL_SIZE)),
        max_overflow=max(0, int(settings.DB_MAX_OVERFLOW)),
        pool_timeout=max(1, int(settings.DB_POOL_TIMEOUT_SECONDS)),   # never wait 30 s for a connection
    )
    return kwargs


engine = create_engine(_database_url(), **_engine_kwargs())

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ----------------------------------------------------------------------------------------------
# Overload protection (fixes the freeze under load).
# What used to happen: one request took a worker thread for get_db, another for the auth check and another
# for the route, and from its first query on it held one pool connection across all of them. With more
# requests in flight than the pool had connections, every worker thread sat waiting for a connection while
# the connection holders waited for a worker thread. Nobody could move and it never cleared.
# Now a request may only start when a pool connection is certain to be free: at most (pool size - 3)
# HTTP requests hold a session at once (3 stay free for /health, captcha lookups and background jobs).
# The others wait without using a thread, then are refused at once with 503 + Retry-After.
_SLOT_RESERVE = 3
_gate = None
_gate_cap = 0
_inflight = 0
_waiting = 0
_shed_total = 0
_last_shed_log = 0.0


def _compute_cap() -> int:
    total = max(1, int(settings.DB_POOL_SIZE)) + max(0, int(settings.DB_MAX_OVERFLOW))
    wanted = int(settings.MAX_INFLIGHT_REQUESTS or 0)
    if wanted > 0:
        return max(1, min(wanted, total - 1))
    return max(1, total - _SLOT_RESERVE)


def _get_gate():
    global _gate, _gate_cap
    if _gate is None:
        _gate_cap = _compute_cap()
        _gate = asyncio.Semaphore(_gate_cap)
    return _gate


def reset_overload_gate() -> None:
    """For tests: forget the gate so the next request rebuilds it from the current settings."""
    global _gate, _gate_cap, _inflight, _waiting, _shed_total
    _gate, _gate_cap, _inflight, _waiting, _shed_total = None, 0, 0, 0, 0


def overload_stats() -> dict:
    return {"inflight": _inflight, "inflight_cap": _gate_cap or _compute_cap(), "shed_total": _shed_total}


def _shed():
    global _shed_total, _last_shed_log
    _shed_total += 1
    now = time.monotonic()
    if now - _last_shed_log > 10:
        _last_shed_log = now
        _log.warning("OVERLOAD: request refused with 503 (in flight %s of %s, %s refused so far)",
                     _inflight, _gate_cap, _shed_total)
    raise HTTPException(status_code=503, detail="The server is busy. Please try again in a few seconds.",
                        headers={"Retry-After": "2"})


async def _acquire_slot(gate) -> None:
    global _inflight, _waiting
    if not gate.locked():
        await gate.acquire()
        _inflight += 1
        return
    wait = float(settings.SHED_QUEUE_WAIT_SECONDS or 0)
    if wait <= 0 or _waiting >= _gate_cap * 4:   # no queue, or the queue is already long: refuse at once
        _shed()
    _waiting += 1
    try:
        async with asyncio.timeout(wait):
            await gate.acquire()
    except TimeoutError:
        _shed()
    finally:
        _waiting -= 1
    _inflight += 1


async def get_db(conn: HTTPConnection):
    """One database session per request. HTTP requests take a slot first (see above); websockets do not,
    because they live for minutes and would use up the slots."""
    global _inflight
    gate = _get_gate() if conn.scope.get("type") == "http" else None
    if gate is not None:
        await _acquire_slot(gate)
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            await run_in_threadpool(db.close)
        finally:
            if gate is not None:
                _inflight -= 1
                gate.release()