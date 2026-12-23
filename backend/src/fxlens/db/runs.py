"""Record successful CLI runs so /api/health can say when each command last worked."""

from datetime import datetime

from sqlalchemy import Engine, delete, func, insert, select

from fxlens.db.models import IngestRun


def record_run(engine: Engine, command: str, summary: str, finished_at: datetime) -> None:
    with engine.begin() as conn:
        conn.execute(
            insert(IngestRun).values(command=command, finished_at=finished_at, summary=summary)
        )


def record_latest_run(engine: Engine, command: str, summary: str, finished_at: datetime) -> None:
    """Like record_run, but keeps only the newest row, for a job that runs all day."""
    with engine.begin() as conn:
        conn.execute(delete(IngestRun).where(IngestRun.command == command))
        conn.execute(
            insert(IngestRun).values(command=command, finished_at=finished_at, summary=summary)
        )


def last_runs(conn) -> list:
    """The newest run of each command (rows with command, finished_at, summary)."""
    newest = select(func.max(IngestRun.id).label("id")).group_by(IngestRun.command).subquery()
    return conn.execute(
        select(IngestRun.command, IngestRun.finished_at, IngestRun.summary)
        .join(newest, IngestRun.id == newest.c.id)
        .order_by(IngestRun.command)
    ).all()
