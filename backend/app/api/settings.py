"""Settings endpoints. Secrets are write-only from the client's point of view."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import settings_service
from app.services.search import SearchError, create_provider

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    search_provider: Literal["brave", "serper", "github"] | None = None
    max_results: int | None = Field(default=None, ge=1, le=5000)
    max_concurrency: int | None = Field(default=None, ge=1, le=32)
    request_delay: float | None = Field(default=None, ge=0.0, le=60.0)
    request_timeout: float | None = Field(default=None, ge=2.0, le=120.0)
    retry_limit: int | None = Field(default=None, ge=0, le=6)
    min_score: int | None = Field(default=None, ge=0, le=100)
    excluded_domains: list[str] | None = None
    max_pages_per_site: int | None = Field(default=None, ge=1, le=20)
    use_browser: bool | None = None
    collect_phone: bool | None = None
    ai_enabled: bool | None = None
    ai_model: str | None = Field(default=None, min_length=1, max_length=100)
    # Send a value to store it, an empty string to clear it, or omit to keep it.
    brave_api_key: str | None = None
    serper_api_key: str | None = None
    github_api_key: str | None = None
    anthropic_api_key: str | None = None

    @field_validator("excluded_domains")
    @classmethod
    def _clean_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = []
        for item in value:
            domain = item.strip().lower().removeprefix("https://").removeprefix("http://")
            domain = domain.removeprefix("www.").split("/")[0]
            if domain and domain not in cleaned:
                cleaned.append(domain)
        return cleaned


class SearchTest(BaseModel):
    provider: Literal["brave", "serper", "github"] | None = None
    query: str | None = Field(default=None, min_length=1, max_length=300)


@router.post("/test-search")
async def test_search(payload: SearchTest, db: Session = Depends(get_db)) -> dict:
    """Run one live query against the provider to verify the stored API key."""
    current = settings_service.load(db)
    name = payload.provider or current.search_provider
    try:
        provider = create_provider(name, current.provider_key(name))
    except SearchError as exc:
        return {"ok": False, "provider": name, "message": str(exc), "results": []}
    try:
        default = "repos: portfolio in:name,description,topics" if name == "github" else '"software engineer" "portfolio"'
        results = await provider.search(payload.query or default)
    except SearchError as exc:
        return {"ok": False, "provider": name, "message": str(exc), "results": []}
    finally:
        await provider.aclose()
    return {
        "ok": True,
        "provider": name,
        "message": f"{provider.label} returned {len(results)} results.",
        "results": [{"url": r.url, "title": r.title} for r in results[:5]],
    }


@router.get("")
def read_settings(db: Session = Depends(get_db)) -> dict:
    return settings_service.public_view(db)


@router.put("")
def write_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> dict:
    settings_service.update(db, payload.model_dump(exclude_unset=True))
    return settings_service.public_view(db)
