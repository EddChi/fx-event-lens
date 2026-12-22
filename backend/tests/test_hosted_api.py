"""The hosted API's key check and database settings (spec section 27)."""

import importlib
import sys

import pytest
from fastapi.testclient import TestClient

from fxlens.api.app import create_app
from fxlens.db import session


def test_every_path_needs_the_key(engine):
    with TestClient(create_app(engine, api_key="key-1")) as client:
        for path in ("/api/health", "/docs", "/openapi.json", "/nothing"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers={"x-fxlens-key": "key-2"}).status_code == 401
        assert client.get("/api/health", headers={"x-fxlens-key": "key-1"}).status_code == 200


def test_local_api_needs_no_key(engine):
    with TestClient(create_app(engine)) as client:
        assert client.get("/api/health").status_code == 200


def test_hosted_app_does_not_start_without_a_key(monkeypatch):
    monkeypatch.setenv("FXLENS_API_KEY", "")
    sys.modules.pop("fxlens.api.hosted", None)
    with pytest.raises(RuntimeError, match="FXLENS_API_KEY"):
        importlib.import_module("fxlens.api.hosted")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql://u:p@pooler.example:6543/postgres", {"prepare_threshold": None}),
        ("postgresql://u:p@pooler.example:5432/postgres", {}),
        ("postgresql+psycopg://u:p@127.0.0.1:5433/fxlens", {}),
    ],
)
def test_prepared_statements_are_off_only_for_the_pooler(monkeypatch, url, expected):
    seen = {}
    monkeypatch.setattr(session, "create_engine", lambda _url, **kw: seen.update(kw))
    session.make_engine(url)
    assert seen["connect_args"] == expected
