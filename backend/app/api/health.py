from fastapi import APIRouter

from .. import db
from ..config import get_settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health():
    s = get_settings()
    d = db.check_db(db.engine)
    return {
        "status": "ok" if d["status"] == "ok" else "degraded",
        "version": s.version,
        "env": s.env,
        "database": d,
    }
