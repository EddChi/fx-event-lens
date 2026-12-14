import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from fxlens.db.models import Base

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def seeds_dir() -> Path:
    return REPO_ROOT / "seeds"


@pytest.fixture
def engine(tmp_path):
    """A fresh, empty database per test.

    Uses TEST_DATABASE_URL when set (CI points it at a throwaway Postgres), otherwise a
    temporary SQLite file. Never point TEST_DATABASE_URL at a database you care about:
    every table is dropped.
    """
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    eng = create_engine(url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()
