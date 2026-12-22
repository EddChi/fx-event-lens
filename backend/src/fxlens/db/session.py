"""Engine and upsert helpers that work on PostgreSQL and SQLite."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Engine, Table, create_engine, make_url
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection

TRANSACTION_POOLER_PORT = 6543  # Supabase's shared pooler in transaction mode


def make_engine(database_url: str) -> Engine:
    connect_args = {}
    if make_url(database_url).port == TRANSACTION_POOLER_PORT:
        # Each transaction may land on a different server connection, so statements
        # prepared on one are missing on the next. Turn them off (Supabase docs).
        connect_args["prepare_threshold"] = None
    # pool_pre_ping: a hosted database drops idle connections, so check before using one.
    return create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)


def upsert(
    conn: Connection,
    table: Table,
    rows: Sequence[dict[str, Any]],
    key: Sequence[str],
    update: Sequence[str] = (),
) -> None:
    """Insert rows; on a clash on `key`, update the `update` columns (or do nothing).

    Re-running with the same rows leaves the table unchanged, which keeps ingest
    commands idempotent (spec section 6).
    """
    if not rows:
        return
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    stmt = insert(table).values(list(rows))
    if update:
        stmt = stmt.on_conflict_do_update(
            index_elements=list(key), set_={col: stmt.excluded[col] for col in update}
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=list(key))
    conn.execute(stmt)
