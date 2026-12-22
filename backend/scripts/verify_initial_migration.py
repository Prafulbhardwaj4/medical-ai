"""Checks the single initial migration on an EMPTY PostgreSQL database. It ends with `downgrade base`,
which drops every table, so it refuses to start on a database that already has tables or types.

    python scripts/verify_initial_migration.py --database-url "postgresql+psycopg2://med:med@localhost:5432/gen"
"""
import argparse
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    url = ap.parse_args().database_url
    if not url.startswith("postgresql"):
        print("FAILED: a postgresql:// URL is required.")
        return 1
    os.environ["DATABASE_URL"] = url  # before the app modules are imported

    import sqlalchemy as sa
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from app.database import Base
    from scripts.check_schema_drift import find_drift, load_models

    load_models()
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    engine = sa.create_engine(url)

    def leftovers():
        with engine.connect() as conn:
            tables = [t for t in sa.inspect(conn).get_table_names() if t != "alembic_version"]
            enums = [e["name"] for e in sa.inspect(conn).get_enums()]
        return tables + enums

    def check(label, ok, detail=""):
        print(("OK:     " if ok else "FAILED: ") + label + ("" if ok else f" {detail}"))
        if not ok:
            raise SystemExit(1)

    heads = ScriptDirectory.from_config(cfg).get_heads()
    check("exactly one head", len(heads) == 1, heads)
    found = leftovers()
    check("database is empty", not found, f"(found {len(found)} tables/types; use a new database)")
    for run in (1, 2):  # the second round proves downgrade left nothing behind
        command.upgrade(cfg, "head")
        check(f"upgrade head (round {run})", True)
        drift = find_drift(engine, Base.metadata)
        check("check_schema_drift reports nothing", not drift, drift)
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        check("indexes and constraints match the models", not diff, diff)
        command.downgrade(cfg, "base")
        found = leftovers()
        check(f"downgrade base (round {run})", not found, found)
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())