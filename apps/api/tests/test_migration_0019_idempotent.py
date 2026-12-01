"""0019 must survive a database where create_all() (API startup) already made its tables."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

PATH = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0019_memory_items.py"


def _load():
    spec = importlib.util.spec_from_file_location("m0019", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(engine, fn_name):
    module = _load()
    with engine.begin() as conn:
        ops = Operations(MigrationContext.configure(conn))
        with Operations.context(MigrationContext.configure(conn)):
            getattr(module, fn_name)()
        del ops


def _engine():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE conversations (id VARCHAR(36) PRIMARY KEY)")
    return engine


def test_upgrade_twice_and_after_create_all():
    engine = _engine()
    _run(engine, "upgrade")
    _run(engine, "upgrade")  # second run is a no-op, not DuplicateTable
    names = set(sa.inspect(engine).get_table_names())
    assert {"memory_items", "conversation_summaries"} <= names


def test_upgrade_when_tables_already_exist_via_create_all():
    import app.main  # noqa: F401  (registers every model, as API startup does)
    from app.persistence.database import Base

    engine = _engine()
    Base.metadata.create_all(
        engine,
        tables=[
            Base.metadata.tables["memory_items"],
            Base.metadata.tables["conversation_summaries"],
        ],
    )
    _run(engine, "upgrade")
    indexes = {i["name"] for i in sa.inspect(engine).get_indexes("memory_items")}
    assert {"ix_memory_items_user_id", "ix_memory_items_user_live"} <= indexes


def test_downgrade_tolerates_missing_tables():
    engine = _engine()
    _run(engine, "downgrade")
