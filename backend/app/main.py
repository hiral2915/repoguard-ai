from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import health
from .config import get_settings

settings = get_settings()
app = FastAPI(title="RepoGuard AI", version=settings.version)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.origins, allow_methods=["GET"], allow_headers=["*"]
)
app.include_router(health.router)


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
