from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from . import context_jobs, scan_jobs
from .api import assistant, defect_risk, health, intelligence, repositories, research, scans, verification
from .config import get_settings

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.env == "local":
        try:
            await run_in_threadpool(repositories.recover_interrupted_imports)
            await run_in_threadpool(scan_jobs.recover)
            await run_in_threadpool(context_jobs.recover)
            await run_in_threadpool(verification.recover)
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("Could not recover interrupted repository imports")
    yield


app = FastAPI(title="RepoGuard AI", version=settings.version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.origins, allow_methods=["GET", "POST"], allow_headers=["*"]
)
app.include_router(health.router)
app.include_router(repositories.router)
app.include_router(scans.router)
app.include_router(intelligence.router)
app.include_router(assistant.router)
app.include_router(verification.router)
app.include_router(defect_risk.router)
app.include_router(research.router)


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
