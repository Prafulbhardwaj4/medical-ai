"""
LOCAL DEMO DATA. Builds a separate SQLite file (medscribe_demo.db) that looks like weeks of real use.

It does not insert fake rows by hand. It runs the app itself (the real endpoints, in-process) with the clock moved
back, so every token, invoice, credit entry and admission is created exactly as the software creates it.

    cd backend
    python scripts/seed_demo.py              # builds the demo (about 15 minutes)
    python scripts/seed_demo.py --days 7     # quicker, less history
    python scripts/seed_demo.py --reset      # delete the demo file and build it again

Run the app on it:
    DATABASE_URL=sqlite:///./medscribe_demo.db DEV_CAPTCHA_ANSWER=local1 uvicorn app.main:app --reload
Windows (PowerShell):
    $env:DATABASE_URL="sqlite:///./medscribe_demo.db"; $env:DEV_CAPTCHA_ANSWER="local1"; uvicorn app.main:app --reload
"""
import argparse
import logging
import os
import sys
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DB_FILE = BACKEND / "medscribe_demo.db"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=21, help="days of history to simulate (default 21)")
ap.add_argument("--seed", type=int, default=2026, help="same seed = same people")
ap.add_argument("--reset", action="store_true", help="delete the demo database first")
args = ap.parse_args()

if os.getenv("ENVIRONMENT", "").lower() == "production":
    raise SystemExit("Refusing to run: ENVIRONMENT=production. This script is for local demo data only.")
if args.reset:
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(DB_FILE) + suffix)
        if p.exists():
            p.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE.as_posix()}"
os.environ.update(RUN_MIGRATIONS_ON_BOOT="false", SCHEDULER_ENABLED="false", MASTER_CATALOG_AUTOLOAD_ON_BOOT="false", REDIS_URL="")
os.environ.setdefault("DEV_CAPTCHA_ANSWER", "local1")
os.environ.setdefault("DEV_SKIP_SUPERADMIN_2FA", "true")
warnings.filterwarnings("ignore")
import email_validator  # noqa: E402
email_validator.TEST_ENVIRONMENT = True   # lets demo e-mail domains through the validator
logging.disable(logging.ERROR)

import app.main  # noqa: E402,F401  (loads every model and router)
from sqlalchemy import event, func  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.utils.rate_limit import limiter  # noqa: E402


@event.listens_for(engine, "connect")
def _sqlite_pragmas(conn, _):
    conn.execute("PRAGMA busy_timeout=150")
    conn.execute("PRAGMA synchronous=OFF")


if engine.dialect.name != "sqlite":
    raise SystemExit("Refusing to run: the demo must use SQLite, never your real database.")
engine.dispose()
Base.metadata.create_all(engine)
limiter.enabled = False

from scripts import master_catalog_autoload  # noqa: E402
from scripts.demo_seed import clock, setup, simulate, ipd, referrals, extras, client  # noqa: E402
from scripts.demo_seed.flows import Sim  # noqa: E402
from scripts.demo_seed.people import People  # noqa: E402
from scripts.demo_seed.client import Api, FAILS  # noqa: E402
from app.models.hospital import Hospital  # noqa: E402
from app.utils.plan_seed import seed_plans  # noqa: E402

db = SessionLocal()
client.RELEASE.append(db)
if db.query(Hospital).count():
    raise SystemExit("The demo database already has data. Run with --reset to build it again.")

t0 = time.time()
print("Setting up platform...")
seed_plans(db)
master_catalog_autoload.run()
setup.fast_hashing()
clock.install()
today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
sa = setup.make_superadmin(db)
clock.set_time(today - timedelta(days=130))
sa_api = Api(sa, label="superadmin")
setup.set_company(sa_api)

people = People(args.seed)
print("Creating 10 hospitals with doctors and staff...")
ctxs = setup.create_hospitals(db, sa, people, today)
for ctx in ctxs:
    setup.create_staff(db, sa, ctx, people)
    setup.load_catalogue(db, ctx, today)
    ctx.wards = {}
    if "ipd" in setup.plan_features(db, ctx):
        ipd.setup_wards(ctx)
    print(f"  {ctx.code}  {ctx.name:<32} {ctx.facility:<13} {ctx.plan_code:<12} doctors {len(ctx.doctors)}  staff {sum(len(v) for v in ctx.staff.values())}")

S = Sim(db, people, args.seed)
by_slug = {c.slug: c for c in ctxs}
NEAR = [("sharmaclinic", "shantinh"), ("shantinh", "apexhospital"), ("sharmaclinic", "apexhospital"), ("dhillonclinic", "shantinh"),
        ("kapoormedical", "gangamemorial"), ("iyercare", "saikrupanh"), ("iyercare", "lifelinenh"), ("saikrupanh", "lifelinenh"),
        ("citycarehospital", "apexhospital")]
S.nearby = {c.id: set() for c in ctxs}
for a, b in NEAR:
    S.nearby[by_slug[a].id].add(by_slug[b].id)
    S.nearby[by_slug[b].id].add(by_slug[a].id)

# cross-hospital transfers: (first day index to try, from, to, rejected?). Each is retried daily until a suitable in-patient exists.
pending_transfers = [(max(args.days // 4, 2), "shantinh", "apexhospital", False),
                     (max(args.days // 3, 3), "lifelinenh", "gangamemorial", False),
                     (max(args.days // 2, 4), "saikrupanh", "citycarehospital", True),
                     (max(args.days * 2 // 3, 5), "shantinh", "citycarehospital", False)]

print(f"Simulating {args.days} days of real use...")
days = [today - timedelta(days=d) for d in range(args.days, -1, -1)]
for n, day in enumerate(days):
    simulate.run_day(S, ctxs, day, today)
    for item in list(pending_transfers):
        first, src, dst, rej = item
        if n >= first and referrals.transfer(S, by_slug[src], by_slug[dst], day, reject=rej):
            pending_transfers.remove(item)
    if day.weekday() == 6 or n == len(days) - 1:
        clock.set_time(day.replace(hour=19))
        for ctx in ctxs:
            extras.topup_if_low(S, ctx, sa)
    print(f"  {day.date()}  ({n + 1}/{len(days)})  {time.time() - t0:5.0f}s", flush=True)

clock.set_time(today.replace(hour=18))
print("Adding inquiries, upgrade requests and suggestions...")
extras.platform_extras(S, ctxs, sa_api, sa)
clock.uninstall()

# ---------- summary ----------
from app.models.admission import Admission  # noqa: E402
from app.models.checkin import Checkin  # noqa: E402
from app.models.consultation import Consultation  # noqa: E402
from app.models.credits import CreditLedger  # noqa: E402
from app.models.invoice import Invoice  # noqa: E402
from app.models.patient import Patient  # noqa: E402
from app.models.portal import Appointment  # noqa: E402
from app.models.test_order import TestOrder  # noqa: E402


def n(model, hid):
    return db.query(func.count(model.id)).filter(model.hospital_id == hid).scalar()


db.rollback()
print("\n" + "=" * 118)
print(f"{'Hospital':<32}{'Plan':<22}{'Docs':>5}{'Staff':>6}{'Pts':>6}{'Tokens':>7}{'Rx':>6}{'Inv':>6}{'Labs':>6}{'Online':>7}{'IPD':>5}{'Cr.ledger':>10}")
for c in ctxs:
    print(f"{c.name:<32}{(c.facility + '/' + c.plan_code):<22}{len(c.doctors):>5}{sum(len(v) for v in c.staff.values()) + 1:>6}"
          f"{n(Patient, c.id):>6}{n(Checkin, c.id):>7}{db.query(func.count(Consultation.id)).join(Patient, Patient.id == Consultation.patient_id).filter(Patient.hospital_id == c.id, Consultation.token_number != None).scalar():>6}{n(Invoice, c.id):>6}"
          f"{n(TestOrder, c.id):>6}{n(Appointment, c.id):>7}{n(Admission, c.id):>5}{n(CreditLedger, c.id):>10}")
print("=" * 118)
if FAILS:
    from collections import Counter
    print(f"\n{len(FAILS)} steps were refused by the app (normal for a few busy-day cases). Most common:")
    for key, cnt in Counter((f[1], f[2].split('?')[0][:48], f[3], f[4][:70]) for f in FAILS).most_common(8):
        print(f"  {cnt:>4} x {key[0]} {key[1]} -> {key[2]} {key[3]}")
print("\nLOGINS (password for every account: %s, captcha: local1)" % setup.PASSWORD)
print(f"  Super admin : {setup.SUPERADMIN_EMAIL}")
for c in ctxs:
    print(f"  {c.name}  [{c.facility} / {c.plan_code}]")
    print(f"      admin: admin@{c.slug}.in   doctors: " + ", ".join(r.email for r in c.doctor_rows[1:3]) + (" ..." if len(c.doctor_rows) > 3 else ""))
    print("      staff: " + ", ".join(f"{role}: {rows[0].email}" for role, rows in c.staff.items()))
print(f"\nDone in {(time.time() - t0) / 60:.1f} minutes. Database: {DB_FILE}")