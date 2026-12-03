"""FastAPI application factory."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import database
from app.api import settings as settings_api
from app.config import get_config


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.run_migrations()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Portfolio Finder API",
        version="1.0.0",
        description="Discover, scrape, classify and export professional portfolio websites.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_config().cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    app.include_router(settings_api.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
