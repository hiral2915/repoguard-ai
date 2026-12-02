import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import app

c = TestClient(app)


def test_health_shape():
    r = c.get("/api/health")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] in {"ok", "degraded"}
    assert {"dialect", "pgvector", "migration"} <= j["database"].keys()


def test_bad_db_url_rejected():
    with pytest.raises(ValidationError):
        Settings(database_url="mysql://x")


def test_bad_port_rejected():
    with pytest.raises(ValidationError):
        Settings(port=0)


def test_degraded_when_db_unreachable(monkeypatch):
    from app import db
    from sqlalchemy import create_engine
    monkeypatch.setattr(db, "engine", create_engine("sqlite:////nonexistent_dir/x.db"))
    assert c.get("/api/health").json()["status"] == "degraded"
