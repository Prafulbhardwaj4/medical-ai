import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context
from alembic.operations import ops
import sqlalchemy as sa
from app.database import Base
from app.models import Doctor, Patient, Consultation
from app.models.hospital import Hospital
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.consultation import Consultation
from app.models.blacklisted_token import BlacklistedToken
import importlib, pkgutil
import app.models as _models_pkg
for _m in pkgutil.iter_modules(_models_pkg.__path__):  # every model, so autogenerate sees every table
    importlib.import_module(f"app.models.{_m.name}")

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Override sqlalchemy.url with DATABASE_URL env var if present
database_url = os.environ.get("DATABASE_URL")
if database_url:
    # SQLAlchemy requires postgresql://, not postgres://
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    config.set_main_option("sqlalchemy.url", database_url)


def _finish_initial_migration(context, revision, directives):
    """First migration only. Some tables reference each other (doctors <-> patients and others), so a
    foreign key whose target is not created yet is added after all tables. Also drops the PostgreSQL
    enum types on downgrade, which autogenerate does not do."""
    if revision or not directives:  # a later migration: leave it as generated
        return
    script = directives[0]
    created, late, enums = set(), [], set()
    for op_ in script.upgrade_ops.ops:
        if isinstance(op_, ops.CreateTableOp):
            created.add(op_.table_name)
            for item in list(op_.columns):
                if isinstance(item, sa.Column) and isinstance(item.type, sa.Enum) and item.type.native_enum:
                    enums.add(item.type.name)
                if not isinstance(item, sa.ForeignKeyConstraint):
                    continue
                target = item.elements[0].target_fullname.rsplit(".", 1)[0]
                if target in created:
                    continue
                local = list(item.column_keys)
                op_.columns = [c for c in op_.columns if c is not item]  # remove() would compare with ==
                late.append(ops.CreateForeignKeyOp(
                    f"{op_.table_name}_{'_'.join(local)}_fkey"[:63], op_.table_name, target,
                    local, [el.target_fullname.rsplit(".", 1)[1] for el in item.elements],
                    ondelete=item.ondelete))
    script.upgrade_ops.ops.extend(late)
    script.downgrade_ops = script.upgrade_ops.reverse()
    script.downgrade_ops.ops.extend(ops.ExecuteSQLOp(f"DROP TYPE IF EXISTS {n}") for n in sorted(enums))


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata,
            process_revision_directives=_finish_initial_migration,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()