from fastapi import APIRouter, Request
from sqlalchemy.orm import Session

from .. import defect_risk, scan_jobs
from ..config import get_settings
from .intelligence import import_row
from .repositories import local_only

router = APIRouter(prefix="/api/defect-risk")


@router.get("/evaluation")
def evaluation(request: Request):
    local_only(request)
    return defect_risk.evaluation(get_settings().defect_risk_dir)


@router.get("/repositories/{import_id}")
def rankings(import_id: str, request: Request):
    local_only(request)
    with Session(scan_jobs.engine) as db:
        return defect_risk.rankings(get_settings().defect_risk_dir, import_row(db, import_id))
