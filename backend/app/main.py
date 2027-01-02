from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import asyncio
import logging
import traceback
import re
import time
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from app.database import Base, engine, overload_stats
from app.routers import auth as auth_router
from app.routers import patients as patients_router
from app.routers import checkins as checkins_router
from app.routers import consultations as consultations_router
from app.routers import admin as admin_router
from app.routers import superadmin_overview as superadmin_overview_router
from app.routers import superadmin_hospital360 as superadmin_hospital360_router
from app.routers import superadmin_billing as superadmin_billing_router
from app.routers import superadmin_hospitals as superadmin_hospitals_router
from app.routers import audit as audit_router
from app.routers import nurses as nurses_router
from app.routers import attendance as attendance_router
from app.routers import medicines as medicines_router
from app.routers import medicine_import as medicine_import_router
from app.routers import tests as tests_router
from app.routers import test_import as test_import_router
from app.routers import super_import as super_import_router
from app.routers import master_catalog as master_catalog_router
from app.routers import master_select_tests as master_select_tests_router
from app.routers import master_select_medicines as master_select_medicines_router
from app.routers import radiology_templates as radiology_templates_router
from app.routers import radiology as radiology_router
from app.routers import lab as lab_router
from app.routers import mlc_custody as mlc_custody_router
from app.routers import pharmacy as pharmacy_router
from app.routers import billing as billing_router
from app.routers import notifications as notifications_router
from app.routers import portal_auth as portal_auth_router
from app.routers import portal_dashboard as portal_dashboard_router
from app.routers import portal_hospitals as portal_hospitals_router
from app.routers import portal_appointments as portal_appointments_router
from app.models.portal import PatientAccount, PatientProfileLink, InviteStatus, OTPCode, Appointment
from app.routers import portal_appointments_staff as portal_appointments_staff_router
from app.routers import portal_appointments_reception as portal_appointments_reception_router
from app.routers import admissions as admissions_router
from app.routers import refunds as refunds_router
from app.routers import doctor_slots as doctor_slots_router
from app.routers import chat as chat_router
from app.routers import suggestions as suggestions_router
from app.routers import referrals as referrals_router
from app.routers import pharmacy_public as pharmacy_public_router
from app.routers import pharmacy_account as pharmacy_account_router
from app.routers import pharmacy_billing as pharmacy_billing_router
from app.routers import pharmacy_returns as pharmacy_returns_router
from app.routers import pharmacy_signup as pharmacy_signup_router
from app.routers import superadmin_pharmacy_manage as superadmin_pharmacy_manage_router
from app.routers import superadmin_pharmacies as superadmin_pharmacies_router
from app.services.pharmacy_lifecycle import require_pharmacy_open
from app.routers import tutorials
from app.routers import plan_inquiries as plan_inquiries_router
from app.routers import plan_info as plan_info_router
from app.routers import credits as credits_router
from app.routers import portal_records as portal_records_router
from app.routers import upgrade as upgrade_router
from app.routers import phone_change as phone_change_router
from app.routers import consents as consents_router
from app.routers import data_rights as data_rights_router
from app.routers import whatsapp_messages as whatsapp_messages_router
from app.routers import whatsapp_webhook as whatsapp_webhook_router
from app.models.hospital import Hospital
from app.models.blacklisted_token import BlacklistedToken
import app.utils.hospital_stamp  # noqa: F401  (stamps hospital_id on admission child rows)
from app.models.captcha_challenge import CaptchaChallenge
from app.models.medicine_order_batch import MedicineOrderBatch
from app.models.audit_log import AuditLog
from app.models.checkin import Checkin
from app.models.attendance import AttendanceRecord
from app.models.test_catalog import TestCatalogItem
from app.models.radiology_template import RadiologyTemplate
from app.models.radiology_template_section import RadiologyTemplateSection
from app.models.radiology_order import RadiologyOrder
from app.models.room import Room
from app.models.hospital_medicine import HospitalMedicine
from app.models.test_order import TestOrder
from app.models.medicine_batch import MedicineBatch
from app.models.medicine_order import MedicineOrder
from app.models.invoice import Invoice
from app.models.notification import Notification
from app.models.chat_message import ChatMessage
from app.models.opd_charge import OpdCharge
from app.models.admission_deposit import AdmissionDeposit, AdmissionDepositTopupRequest
from app.models.refund import Refund
from app.models.day_end_close import DayEndClose
from app.config import settings, validate_startup_secrets, log_startup_warnings, _is_production
import warnings
import os
import logging
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.utils.logging_setup import configure_logging
from app.utils.log_redact import redact_path, install_access_log_redaction
from app.utils.http_safety import SecurityHeadersMiddleware, BodyLimitMiddleware, DefaultRateLimitMiddleware
from app.utils.boot import boot_lock, check_runtime_flags, log_proxy_settings
from app.utils.monitoring import init_sentry, record_server_error, snapshot as monitoring_snapshot

configure_logging(settings.LOG_LEVEL)
install_access_log_redaction()
logger = logging.getLogger("medscribe")

check_runtime_flags()

validate_startup_secrets(settings)
log_startup_warnings(settings)
init_sentry()

def _run_migrations():
    if not settings.RUN_MIGRATIONS_ON_BOOT:
        logger.warning("RUN_MIGRATIONS_ON_BOOT is off: no migrations were run at startup. "
                       "Run `python scripts/run_migrations.py` as a release step.")
        return
    _run_migrations_locked()


def _run_migrations_locked():
    from alembic.config import Config as AlembicConfig
    from alembic import command as alembic_command

    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    alembic_ini_path = os.path.join(backend_dir, "alembic.ini")

    db_url = settings.DATABASE_URL
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    if db_url.startswith("sqlite"):
        # Local dev only: the migration chain targets PostgreSQL and cannot run on SQLite
        # (it uses ALTER CONSTRAINT). Tables are built from the models by create_all() and
        # _runtime_sync_schema() below, so local dev does not need Alembic.
        logger.info("SQLite database: skipping Alembic migrations (local dev)")
        return

    alembic_cfg = AlembicConfig(alembic_ini_path)
    alembic_cfg.set_main_option("script_location", os.path.join(backend_dir, "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    try:
        with boot_lock(engine, "migrations"):  # only one instance migrates at a time
            alembic_command.upgrade(alembic_cfg, "heads")
    except Exception as e:
        logger.exception("Alembic migration failed; runtime schema sync will try to repair missing columns")
        warnings.warn(f"WARNING: alembic upgrade failed at startup: {e}")
        raise

_run_migrations()

# Import every model before create_all/schema sync.
import app.models  # noqa: F401

with boot_lock(engine, "schema"):
    Base.metadata.create_all(bind=engine)

    from app.database import SessionLocal as _PlanSeedSession
    from app.utils.plan_seed import seed_plans
    with _PlanSeedSession() as _seed_db:
        seed_plans(_seed_db)
        from app.services.pharmacy_tiers import seed_tiers
        seed_tiers(_seed_db)
        _seed_db.commit()

def _sql_literal(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _runtime_sync_schema():
    """
    Safety net, not the source of truth: Alembic (one head, run above) owns the schema. create_all()
    does not add missing columns, so this patches any column still missing compared with the models.
    Every column it adds is logged as SCHEMA DRIFT at startup. Switch it off with RUNTIME_SCHEMA_SYNC=false
    once `python scripts/check_alembic_head.py` shows current == head.
    """
    bind = engine
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    with bind.begin() as conn:
      for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            logger.warning("Creating missing table: %s", table.name)
            table.create(bind=conn, checkfirst=True)
            continue

        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_cols:
                continue
            if column.primary_key:
                continue

            col_type = column.type.compile(dialect=bind.dialect)
            default = None
            if column.default is not None and not callable(column.default.arg):
                default = _sql_literal(column.default.arg)
            if column.server_default is not None:
                arg = column.server_default.arg
                default = _sql_literal(arg) if isinstance(arg, str) else str(arg)

            sql = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}'
            if default is not None:
                sql += f" DEFAULT {default}"

            logger.warning("Adding missing column: %s.%s", table.name, column.name)
            conn.execute(text(sql))
            _SCHEMA_DRIFT.append(f"{table.name}.{column.name}")


_SCHEMA_DRIFT = []

try:
    if settings.RUNTIME_SCHEMA_SYNC:
        with boot_lock(engine, "schema"):
            _runtime_sync_schema()
        if _SCHEMA_DRIFT:
            logger.warning("SCHEMA DRIFT: columns added at startup outside Alembic: %s", ", ".join(_SCHEMA_DRIFT))
        else:
            logger.info("Runtime schema sync: no drift, the database matches the models.")
    else:
        logger.info("RUNTIME_SCHEMA_SYNC is off: columns are not patched at startup.")
except SQLAlchemyError:
    logger.exception("Runtime schema sync failed")
    raise


def _seed_tutorial_content():
    """Runs the same idempotent upsert as `python -m scripts.seed_tutorial_steps`
    (see that file's own docstring), but automatically on every startup —
    Render's free tier has no shell, so a manually-run one-off script can
    never reach production. Non-fatal on failure: missing/stale tutorial
    content shouldn't take the whole API down."""
    try:
        from scripts.seed_tutorial_steps import run as seed_tutorials_run
        seed_tutorials_run()
    except Exception:
        logger.exception("Tutorial content seeding failed at startup")


def _seed_master_catalog():
    """Adds any missing items from scripts/master_data_*.py to the master lists on every startup.
    Add-only and idempotent. Non-fatal: a problem here must not take the API down."""
    try:
        from scripts.master_catalog_autoload import run as master_autoload_run
        master_autoload_run()
    except Exception:
        logger.exception("Master list auto-load failed at startup")

def _run_boot_tasks():
    """Seeding and back-fills. Runs in a background thread once the server is answering requests
    (so a cold start is not held up), under a database lock so two instances never seed at once."""
    try:
        with boot_lock(engine, "seeding"):
            if settings.SEED_TUTORIAL_ON_BOOT:
                _seed_tutorial_content()
            else:
                logger.info("SEED_TUTORIAL_ON_BOOT is off: tutorial content not seeded at startup.")
            if settings.MASTER_CATALOG_AUTOLOAD_ON_BOOT:
                _seed_master_catalog()
            else:
                logger.info("MASTER_CATALOG_AUTOLOAD_ON_BOOT is off: master lists not topped up at startup.")
    except Exception:
        logger.exception("Background boot tasks failed")


security = HTTPBearer()
from app.utils.rate_limit import limiter
log_proxy_settings()

from fastapi import Depends
from app.utils.input_limits import enforce_input_limits

app = FastAPI(
    dependencies=[Depends(enforce_input_limits)],
    title=f"{settings.BRAND_NAME} API",
    version="0.1.0",
    swagger_ui_parameters={"persistAuthorization": True},
    docs_url=None if _is_production(settings) else "/docs",
    redoc_url=None if _is_production(settings) else "/redoc",
    openapi_url=None if _is_production(settings) else "/openapi.json",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


async def _pool_busy_handler(request: Request, exc: Exception):
    """No free database connection within DB_POOL_TIMEOUT_SECONDS: answer 503 (retry), not a 500 crash."""
    logger.warning("DB pool timeout on %s %s", request.method, redact_path(request.url.path))
    return JSONResponse(status_code=503, headers={"Retry-After": "2"},
                        content={"detail": "The server is busy. Please try again in a few seconds."})


from sqlalchemy.exc import TimeoutError as _PoolTimeoutError  # noqa: E402
app.add_exception_handler(_PoolTimeoutError, _pool_busy_handler)


@app.on_event("startup")
async def _start_midnight_scheduler():
    import threading
    threading.Thread(target=_run_boot_tasks, name="boot-tasks", daemon=True).start()
    from app.scheduler import start_scheduler
    start_scheduler()

# Single source of truth for CORS: the middleware AND the 500 handler below both
# use these, so they can't drift.
_CORS_ALLOWED_ORIGINS = {
    settings.PUBLIC_FRONTEND_URL.rstrip("/"),
    "https://scribekare.com",
    "https://www.scribekare.com",
    "https://scribekare.in",
    "https://www.scribekare.in",
    "https://medical-ai-mvv1.onrender.com",
    *[o.strip().rstrip("/") for o in settings.CORS_EXTRA_ORIGINS.split(",") if o.strip()],
}
if not _is_production(settings):  # local dev servers only when not in production
    _CORS_ALLOWED_ORIGINS |= {
        "http://localhost:5500", "http://127.0.0.1:5500",
        "http://localhost:5501", "http://127.0.0.1:5501",
    }
_CORS_ORIGIN_REGEX = re.compile(settings.CORS_ORIGIN_REGEX) if settings.CORS_ORIGIN_REGEX else None


def _cors_origin_ok(origin: str) -> bool:
    return bool(origin) and (
        origin in _CORS_ALLOWED_ORIGINS
        or (_CORS_ORIGIN_REGEX is not None and _CORS_ORIGIN_REGEX.fullmatch(origin) is not None)
    )


from app.utils.roles import ACTING_AS_DOCTOR


class ActAsDoctorMiddleware:
    """Reads the X-Act-As header into a per-request flag (see utils/roles.py::effective_role)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        flag = any(k == b"x-act-as" and v.strip().lower() == b"doctor" for k, v in scope.get("headers", []))
        token = ACTING_AS_DOCTOR.set(flag)
        try:
            await self.app(scope, receive, send)
        finally:
            ACTING_AS_DOCTOR.reset(token)


# Added BEFORE the CORS middleware so they sit inside it: their 413 / 429 answers still carry the CORS headers.
from app.utils.double_submit import DoubleSubmitMiddleware
app.add_middleware(DoubleSubmitMiddleware)  # added first, so it sits closest to the routes
app.add_middleware(DefaultRateLimitMiddleware, limit=settings.DEFAULT_RATE_LIMIT, storage_uri=settings.REDIS_URL or "memory://")
app.add_middleware(BodyLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)
app.add_middleware(ActAsDoctorMiddleware)
app.add_middleware(SecurityHeadersMiddleware, hsts=_is_production(settings))
from starlette.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_CORS_ALLOWED_ORIGINS),
    allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    _safe_path = redact_path(request.url.path)  # token segments hidden, query string never logged
    logger.info("REQ %s %s origin=%s xff=%s", request.method, _safe_path, request.headers.get("origin"), request.headers.get("x-forwarded-for"))
    try:
        response = await call_next(request)
    except Exception:
        logger.error("ERR %s %s", request.method, _safe_path, exc_info=True)
        raise
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    logger.info("RES %s %s status=%s duration_ms=%s", request.method, _safe_path, response.status_code, elapsed_ms)
    return response


@app.middleware("http")
async def no_store_authenticated_get(request: Request, call_next):
    # Patient data must never sit in a browser/proxy cache on a shared device.
    # Only authenticated GET/HEAD; public endpoints and responses that already
    # set their own Cache-Control (e.g. PDF downloads) are left alone.
    response = await call_next(request)
    if request.method in ("GET", "HEAD") and request.headers.get("authorization") \
            and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


from app.utils.request_id import RequestIdMiddleware
app.add_middleware(RequestIdMiddleware)  # added last, so every log line inside has the id

_STATE = {"shutting_down": False}


@app.on_event("shutdown")
async def _shutdown():
    _STATE["shutting_down"] = True
    logger.info("Shutting down: closing database connections")
    engine.dispose()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("UNHANDLED %s %s", request.method, redact_path(request.url.path), exc_info=exc)
    record_server_error(exc)  # counter + Sentry (scrubbed)
    # Full detail stays in the server log above; the client only ever gets a
    # generic message (exception text can include SQL and patient data).
    response = JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )
    # This handler is attached to Exception (not HTTPException), so Starlette
    # runs it from ServerErrorMiddleware, which wraps OUTSIDE CORSMiddleware.
    # That means CORSMiddleware never touches this response and the browser
    # reports it as a CORS failure ("No Access-Control-Allow-Origin header"),
    # masking the real 500 as what looks like a network/CORS error. Add the
    # header here by hand so real crashes surface as crashes, not phantom CORS.
    origin = request.headers.get("origin")
    if _cors_origin_ok(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    return response

app.include_router(auth_router.router)
app.include_router(patients_router.router)
app.include_router(checkins_router.router)
app.include_router(consultations_router.router)
app.include_router(admin_router.router)
app.include_router(superadmin_overview_router.router)
app.include_router(superadmin_hospital360_router.router)
app.include_router(superadmin_billing_router.router)
app.include_router(superadmin_hospitals_router.router)
app.include_router(audit_router.router)
app.include_router(nurses_router.router)
app.include_router(attendance_router.router)
app.include_router(medicines_router.router, dependencies=[Depends(require_pharmacy_open)])
app.include_router(medicine_import_router.router, dependencies=[Depends(require_pharmacy_open)])
app.include_router(tests_router.router)
app.include_router(test_import_router.router)
app.include_router(super_import_router.router)
app.include_router(master_catalog_router.router)
app.include_router(master_select_tests_router.router)
app.include_router(master_select_medicines_router.router, dependencies=[Depends(require_pharmacy_open)])
app.include_router(radiology_templates_router.router)
app.include_router(radiology_router.router)
app.include_router(lab_router.router)
app.include_router(lab_router.public_router)
app.include_router(mlc_custody_router.router)
app.include_router(pharmacy_router.router, dependencies=[Depends(require_pharmacy_open)])
app.include_router(pharmacy_account_router.router)
app.include_router(pharmacy_billing_router.router)
app.include_router(pharmacy_returns_router.router)
app.include_router(pharmacy_signup_router.router)
app.include_router(superadmin_pharmacy_manage_router.router)
app.include_router(superadmin_pharmacies_router.router)
app.include_router(billing_router.router)
app.include_router(notifications_router.router)
app.include_router(portal_auth_router.router)
app.include_router(portal_dashboard_router.router)
app.include_router(portal_hospitals_router.router)
app.include_router(portal_appointments_router.router)
app.include_router(portal_appointments_staff_router.router)
app.include_router(portal_appointments_reception_router.router)
app.include_router(admissions_router.router)
app.include_router(refunds_router.router)
app.include_router(doctor_slots_router.router)
app.include_router(chat_router.router)
app.include_router(suggestions_router.router)
app.include_router(referrals_router.router)
app.include_router(pharmacy_public_router.router)
app.include_router(tutorials.router)
app.include_router(plan_inquiries_router.router)
app.include_router(plan_info_router.router)
app.include_router(credits_router.router)
app.include_router(portal_records_router.router)
app.include_router(upgrade_router.router)
app.include_router(phone_change_router.router)
app.include_router(consents_router.router)
app.include_router(data_rights_router.router)
app.include_router(whatsapp_messages_router.router)
app.include_router(whatsapp_webhook_router.router)

# PDFs are never stored: documents are frozen text and Export builds the PDF in memory

@app.get("/")
def root():
    return {"status": f"{settings.BRAND_NAME} API running"}

@app.get("/health/live")
def health_live():
    """Is the process up. Never touches the database."""
    return {"status": "ok"}


from concurrent.futures import ThreadPoolExecutor  # noqa: E402
# Own small thread pool: /health must still be able to run its probe while the request threads are busy.
_HEALTH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="health")


@app.get("/ready")
async def ready():
    """Should this instance get traffic? 503 while shutting down or when the database cannot answer."""
    if _STATE["shutting_down"]:
        return JSONResponse(status_code=503, content={"status": "shutting_down"})
    result = await health()
    return result if isinstance(result, JSONResponse) else {"status": "ready"}


@app.get("/health")
async def health():
    """Is the app AND its database up: runs SELECT 1 with a short timeout, 503 when the database cannot answer."""
    counters = monitoring_snapshot()
    body = {"status": "ok", "database": "ok",
            "audit_write_failures": counters["audit_write_failures"], "server_errors": counters["server_errors"],
            **overload_stats()}

    def _probe():
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(_HEALTH_EXECUTOR, _probe),
                               timeout=settings.HEALTH_DB_TIMEOUT_SECONDS)
    except Exception as e:
        logger.warning("Health check: the database did not answer (%s)", type(e).__name__)
        return JSONResponse(status_code=503, content={**body, "status": "unavailable", "database": "down"})
    return body