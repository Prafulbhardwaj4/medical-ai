"""Lightweight in-process scheduler — no extra service/cron dependency.

Runs one background asyncio task for the life of the app that sleeps until
the next midnight IST, then closes yesterday's day-end for every hospital
that had activity and wasn't already closed, then goes back to sleep for
the next midnight. This replaces relying on someone opening the Day End
Close screen the next day to trigger the lazy catch-up in billing.py —
that catch-up still exists as a safety net for whenever the process was
down at midnight (e.g. a deploy), so the two work together rather than
one replacing the other.
"""
import asyncio
import logging
from datetime import timedelta

from app.database import SessionLocal
from app.models.hospital import Hospital
from app.models.day_end_close import DayEndClose
from app.utils.timezone import ist_today, now_ist, now_ist_naive
from app.utils.hospital_status import run_status_sweep
from app.utils.audit import log_action

logger = logging.getLogger("scheduler")

def run_status_sweep_for_all_hospitals():
    """Nightly: trial/plan-end deactivation and the 15-day plan-end notice (logic in utils/hospital_status.py)."""
    db = SessionLocal()
    try:
        result = run_status_sweep(db)
        from app.utils.credit_engine import expire_ended_wallets
        expire_ended_wallets(db)  # leftover credits expire at plan-year end
        if result["deactivated"] or result["notified"]:
            logger.info(f"Status sweep: {result}")
    except Exception as e:
        db.rollback()
        logger.warning(f"Status sweep failed: {e}")
    finally:
        db.close()

GENERATED_PDF_MAX_AGE_DAYS = 3


def purge_generated_files():
    """Deletes generated PDFs older than GENERATED_PDF_MAX_AGE_DAYS. Each one is rebuilt
    from the database the next time it is opened. Never touches chat_uploads (those
    cannot be rebuilt) or radiology reports."""
    import os
    import time
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    cutoff = time.time() - GENERATED_PDF_MAX_AGE_DAYS * 86400
    removed = 0
    for sub in ("prescriptions", "reports", "token_slips", "invoices"):
        folder = os.path.join(backend_dir, sub)
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if not name.lower().endswith(".pdf") or name.startswith("radiology_report_"):
                continue
            path = os.path.join(folder, name)
            try:
                if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError as e:
                logger.warning(f"Could not remove {path}: {e}")
    if removed:
        logger.info(f"Generated-file cleanup removed {removed} old PDF(s).")


def _seconds_until_next_midnight_ist():
    now = now_ist()
    tomorrow_midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return (tomorrow_midnight - now).total_seconds()


def run_midnight_close_for_all_hospitals():
    """Closes yesterday and any earlier unclosed day (up to 14 back, e.g. after downtime)."""
    for days_back in range(14, 0, -1):
        _close_day_for_all_hospitals(ist_today() - timedelta(days=days_back))


def _close_day_for_all_hospitals(yesterday):
    from app.routers.billing import close_day_for_hospital  # local import avoids a circular import at module load time

    db = SessionLocal()
    try:
        hospital_ids = [h.id for h in db.query(Hospital.id).all()]
        for hospital_id in hospital_ids:
            already = db.query(DayEndClose).filter(
                DayEndClose.hospital_id == hospital_id, DayEndClose.close_date == yesterday
            ).first()
            if already:
                continue
            try:
                close_day_for_hospital(
                    db, hospital_id, yesterday, closed_by=None,
                    note="Auto-closed by the midnight scheduler — no manual count was entered before day rollover.",
                )
            except Exception as e:
                logger.warning(f"Midnight day-end close failed for hospital {hospital_id}: {e}")
    finally:
        db.close()


_last_draft_purge = now_ist_naive()


def purge_abandoned_drafts():
    """Deletes unconfirmed consultation drafts (no prescription token) older than 7 days, so
    old transcripts of patient conversations do not pile up. Confirmed consultations are never touched."""
    from app.models.consultation import Consultation
    from app.models.doctor import Doctor

    db = SessionLocal()
    try:
        cutoff = now_ist_naive() - timedelta(days=7)
        drafts = db.query(Consultation).filter(
            Consultation.token_number == None,  # noqa: E711
            Consultation.created_at < cutoff,
        ).limit(200).all()
        for d in drafts:
            try:
                db.query(Doctor).filter(Doctor.active_consultation_id == d.id).update(
                    {Doctor.active_consultation_id: None}, synchronize_session=False
                )
                db.delete(d)
                db.commit()
            except Exception as e:
                db.rollback()  # still referenced by an order, so leave it alone
                logger.warning(f"Draft purge skipped consultation {d.id}: {e}")
    finally:
        db.close()


def run_lab_escalation_tick():
    """Idempotent: critical-result escalation and uncollected IPD-sample pings for
    every active hospital, so they fire after hours too (not only when someone loads the lab queue)."""
    from app.routers.lab import _escalate_unacknowledged_critical_results, _escalate_uncollected_admission_samples

    db = SessionLocal()
    try:
        hospital_ids = [h.id for h in db.query(Hospital.id).filter(Hospital.is_active == True).all()]  # noqa: E712
        for hospital_id in hospital_ids:
            try:
                _escalate_unacknowledged_critical_results(db, hospital_id)
                _escalate_uncollected_admission_samples(db, hospital_id)
                global _last_draft_purge
                if (now_ist_naive() - _last_draft_purge).total_seconds() > 3600:
                    _last_draft_purge = now_ist_naive()
                    purge_abandoned_drafts()
                from app.routers.attendance import auto_close_stale_shifts
                auto_close_stale_shifts(db, hospital_id)  # shift auto-close + idle-staff alerts, off the request path
            except Exception as e:
                db.rollback()
                logger.warning(f"Lab escalation tick failed for hospital {hospital_id}: {e}")
    finally:
        db.close()


def run_whatsapp_message_tick():
    """Moves scheduled WhatsApp messages to 'due', expires old ones and deletes the plaintext of closed/expired secrets."""
    from app.services.whatsapp_messages import run_message_maintenance

    db = SessionLocal()
    try:
        run_message_maintenance(db)
        from app.services.patient_reset import purge_old_reset_codes
        purge_old_reset_codes(db)  # used / expired forgot-password code rows older than a day
        from app.services.staff_reset import purge_old_staff_reset_codes
        purge_old_staff_reset_codes(db)
        # The future automatic sender plugs in here: dispatch_due_messages(db) in services/whatsapp_messages.py.
    except Exception as e:
        db.rollback()
        logger.warning(f"WhatsApp message tick failed: {e}")
    finally:
        db.close()


def run_whatsapp_send_tick():
    """Every few seconds: moves due messages along (token messages get their real room first) and sends
    them through Meta's WhatsApp Cloud API. Does nothing while WHATSAPP_AUTO_SEND is off."""
    from app.config import settings
    if not settings.WHATSAPP_AUTO_SEND:
        return
    from app.services.whatsapp_messages import run_message_maintenance, dispatch_due_messages

    db = SessionLocal()
    try:
        run_message_maintenance(db)
        dispatch_due_messages(db)
    except Exception as e:
        db.rollback()
        logger.warning(f"WhatsApp send tick failed: {e}")
    finally:
        db.close()


async def whatsapp_sender_loop():
    while True:
        try:
            await asyncio.sleep(10)
            await asyncio.get_running_loop().run_in_executor(None, run_whatsapp_send_tick)
        except Exception as e:
            logger.warning(f"WhatsApp sender loop error: {e}")
            await asyncio.sleep(30)


async def lab_escalation_loop():
    while True:
        try:
            await asyncio.sleep(120)
            await asyncio.get_running_loop().run_in_executor(None, run_lab_escalation_tick)
            await asyncio.get_running_loop().run_in_executor(None, run_whatsapp_message_tick)
        except Exception as e:
            logger.warning(f"Lab escalation loop error: {e}")
            await asyncio.sleep(60)


async def midnight_close_loop():
    try:
        from app.config import settings
        if settings.DAY_END_CATCHUP_ON_BOOT:
            # In a worker thread: the server keeps answering requests while this runs.
            await asyncio.get_running_loop().run_in_executor(None, _startup_catchup)
        else:
            logger.info("DAY_END_CATCHUP_ON_BOOT is off: no catch-up at startup.")
    except Exception as e:
        logger.warning(f"Startup day-end catch-up failed: {e}")
    while True:
        try:
            wait_seconds = _seconds_until_next_midnight_ist()
            await asyncio.sleep(wait_seconds)
            await asyncio.get_running_loop().run_in_executor(None, _midnight_work)
        except Exception as e:
            logger.warning(f"Midnight scheduler loop error: {e}")
            await asyncio.sleep(60)  # avoid a tight crash loop if something above is broken


def start_scheduler():
    """Called once at app startup, inside the running event loop. SCHEDULER_ENABLED=false keeps this
    instance from running any background loop (use it on web-only instances)."""
    from app.config import settings
    if not settings.SCHEDULER_ENABLED:
        logger.info("SCHEDULER_ENABLED is off: this instance runs no background loops.")
        return
    asyncio.create_task(_scheduler_leader_main())


def _startup_catchup():
    """Runs in a worker thread at startup: catches up on whatever was missed while the server was down."""
    run_midnight_close_for_all_hospitals()  # any day missed while the server was down
    run_status_sweep_for_all_hospitals()  # a trial or plan end missed while the server was down
    purge_generated_files()
    run_pharmacy_daily()


def run_retention_jobs():
    """Runs the retention purges that are switched on (see app/utils/retention.py). Off by default except WhatsApp message cleanup."""
    try:
        from app.utils.retention import run_all
        run_all()
        from app.services import storage
        storage.purge_older_than("generated/", GENERATED_PDF_MAX_AGE_DAYS, keep_name_prefixes=("radiology_report_",))
    except Exception as e:
        logger.warning(f"Retention jobs failed: {e}")


def run_pharmacy_daily():
    from app.services import pharmacy_daily
    db = SessionLocal()
    try:
        pharmacy_daily.run(db)
    except Exception as e:
        db.rollback()
        logger.warning(f"Pharmacy daily job failed: {e}")
    finally:
        db.close()


def _midnight_work():
    """The nightly jobs, run in a worker thread so the event loop keeps serving requests."""
    purge_generated_files()
    run_midnight_close_for_all_hospitals()
    run_retention_jobs()
    run_status_sweep_for_all_hospitals()
    run_pharmacy_daily()


async def _scheduler_leader_main():
    """Only ONE instance at a time runs the background loops. The leader holds a Postgres advisory lock for
    as long as its database connection lives; every other instance keeps checking and takes over if the leader
    goes away. On SQLite (local dev) the single process is always the leader."""
    from app.config import settings
    from app.database import engine
    from app.utils.boot import LeaderLock

    retry = max(int(settings.SCHEDULER_LEADER_RETRY_SECONDS), 1)
    loop = asyncio.get_running_loop()
    while True:
        lock = LeaderLock(engine, "scheduler")
        if not await loop.run_in_executor(None, lock.try_acquire):
            await asyncio.sleep(retry)
            continue
        logger.info("This instance is the scheduler leader: the background loops run here.")
        tasks = [asyncio.create_task(midnight_close_loop()), asyncio.create_task(lab_escalation_loop()),
                 asyncio.create_task(whatsapp_sender_loop())]
        try:
            while True:
                await asyncio.sleep(retry)
                if not await loop.run_in_executor(None, lock.still_held):
                    logger.error("Lost the scheduler leader lock (database connection dropped): stopping the loops here and re-electing.")
                    break
                if any(t.done() for t in tasks):
                    logger.error("A scheduler loop stopped unexpectedly: restarting leader election.")
                    break
        finally:
            for t in tasks:
                t.cancel()
            await loop.run_in_executor(None, lock.release)