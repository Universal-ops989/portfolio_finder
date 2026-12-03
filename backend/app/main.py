"""FastAPI application factory."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import database
from app.api import exports, imports, jobs, portfolios, stats
from app.api import settings as settings_api
from app.config import get_config
from app.services.jobs import manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    database.run_migrations()
    manager.recover()
    yield
    await manager.shutdown()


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
        expose_headers=["Content-Disposition", "X-Export-Count"],
    )
    for module in (settings_api, jobs, portfolios, stats, imports, exports):
        app.include_router(module.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "active_jobs": len(manager.runners)}

    return app


app = create_app()
