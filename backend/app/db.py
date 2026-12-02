from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase

from .config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    return create_engine(url, **kwargs)


engine = make_engine()


def check_db(eng: Engine) -> dict:
    """Return honest DB status; never raises."""
    info = {"status": "error", "dialect": eng.dialect.name, "pgvector": "NOT_SUPPORTED", "migration": "UNVERIFIED", "error": None}
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
            info["status"] = "ok"
            try:
                info["migration"] = c.execute(text("SELECT version_num FROM alembic_version")).scalar() or "none"
            except Exception:
                info["migration"] = "not_applied"
            if eng.dialect.name == "postgresql":
                try:
                    ok = c.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).scalar()
                    info["pgvector"] = "enabled" if ok else "not_installed"
                except Exception:
                    info["pgvector"] = "UNVERIFIED"
    except Exception as e:  # noqa: BLE001
        info["error"] = type(e).__name__
    return info
