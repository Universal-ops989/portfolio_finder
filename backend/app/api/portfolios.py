"""Portfolio database: listing with filters, details, manual edits, favourites, clean-up."""
import re
from collections import Counter, defaultdict
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ValidationInfo, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Portfolio, SearchJob
from app.services.extractor import normalize_phone
from app.services.jobs import manager
from app.services.portfolio_query import PortfolioFilters, apply_filters, filtered_query, serialize

router = APIRouter(prefix="/api/portfolios", tags=["portfolios"])


def filters_from_query(
    q: str | None = None,
    countries: list[str] = Query(default_factory=list),
    roles: list[str] = Query(default_factory=list),
    skills: list[str] = Query(default_factory=list),
    location: str | None = None,
    min_score: int | None = Query(None, ge=0, le=100),
    max_score: int | None = Query(None, ge=0, le=100),
    favorite: bool | None = None,
    validity: Literal["all", "valid", "rejected"] = "valid",
    website_status: Literal["active", "unavailable"] | None = None,
    job_id: int | None = None,
    has_email: bool | None = None,
    has_phone: bool | None = None,
    has_github: bool | None = None,
    has_linkedin: bool | None = None,
    has_resume: bool | None = None,
) -> PortfolioFilters:
    return PortfolioFilters(
        q=q, countries=countries, roles=roles, skills=skills, location=location, min_score=min_score, max_score=max_score,
        favorite=favorite, validity=validity, website_status=website_status, job_id=job_id,
        has_email=has_email, has_phone=has_phone, has_github=has_github, has_linkedin=has_linkedin, has_resume=has_resume,
    )


@router.get("")
def list_portfolios(
    filters: PortfolioFilters = Depends(filters_from_query),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    sort: str = "match_score",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
) -> dict:
    total = db.scalar(select(func.count()).select_from(apply_filters(select(Portfolio.id), filters).subquery()))
    rows = db.scalars(filtered_query(filters, sort, order).limit(page_size).offset((page - 1) * page_size)).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, -(-total // page_size)),
        "items": [serialize(p) for p in rows],
    }


@router.get("/facets")
def facets(db: Session = Depends(get_db)) -> dict:
    """Distinct values for the filter controls."""
    countries = db.execute(
        select(Portfolio.country, func.count()).group_by(Portfolio.country).order_by(func.count().desc())
    ).all()
    skills: Counter[str] = Counter()
    for (values,) in db.execute(select(Portfolio.skills)):
        skills.update(values or [])
    roles: Counter[str] = Counter()
    for matched, title in db.execute(select(Portfolio.matched_role, Portfolio.professional_title)):
        if matched or title:
            roles[matched or title] += 1
    jobs = db.execute(select(SearchJob.id, SearchJob.name).order_by(SearchJob.id.desc()).limit(100)).all()
    return {
        "countries": [{"value": c or "Unknown", "count": n} for c, n in countries],
        "skills": [{"value": s, "count": n} for s, n in skills.most_common(80)],
        "roles": [{"value": r, "count": n} for r, n in roles.most_common(40)],
        "jobs": [{"value": i, "label": name} for i, name in jobs],
    }


class BulkAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)
    action: Literal["delete", "favorite", "unfavorite"]


@router.post("/bulk")
def bulk(payload: BulkAction, db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(Portfolio).where(Portfolio.id.in_(payload.ids))).all()
    for row in rows:
        if payload.action == "delete":
            db.delete(row)
        else:
            row.favorite = payload.action == "favorite"
    db.commit()
    return {"affected": len(rows)}


@router.post("/dedupe")
def remove_duplicates(db: Session = Depends(get_db)) -> dict:
    """Remove records that describe the same person (same GitHub, LinkedIn or email).

    The favourite, then highest-scoring, then most recent record of each group is kept.
    """
    rows = db.scalars(select(Portfolio)).all()
    parent = {p.id: p.id for p in rows}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    seen: dict[tuple[str, str], int] = {}
    for p in rows:
        for kind, value in (("github", p.github), ("linkedin", p.linkedin), ("email", p.business_email)):
            if not value:
                continue
            key = (kind, value.lower().rstrip("/"))
            if key in seen:
                parent[find(p.id)] = find(seen[key])
            else:
                seen[key] = p.id
    groups: dict[int, list[Portfolio]] = defaultdict(list)
    for p in rows:
        groups[find(p.id)].append(p)
    removed = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda p: (p.favorite, p.match_score, p.scraped_at), reverse=True)
        for duplicate in members[1:]:
            db.delete(duplicate)
            removed += 1
    db.commit()
    return {"removed": removed, "groups": sum(1 for m in groups.values() if len(m) > 1)}


TEXT_LIMITS = {
    "full_name": 255, "professional_title": 255, "country": 120, "location": 255, "experience": 5000,
    "business_email": 320, "business_phone": 40,
}
URL_FIELDS = ("github", "linkedin", "contact_page", "resume_url")
LIST_FIELDS = ("skills", "education")
EDITABLE_FIELDS = (*TEXT_LIMITS, "years_experience", *URL_FIELDS, *LIST_FIELDS)
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class PortfolioUpdate(BaseModel):
    """Partial update: only the fields that are sent change. Null or "" clears a field."""

    favorite: bool | None = None
    full_name: str | None = None
    professional_title: str | None = None
    country: str | None = None
    location: str | None = None
    experience: str | None = None
    years_experience: int | None = Field(default=None, ge=0, le=80)
    business_email: str | None = None
    business_phone: str | None = None
    github: str | None = None
    linkedin: str | None = None
    contact_page: str | None = None
    resume_url: str | None = None
    skills: list[str] | None = Field(default=None, max_length=100)
    education: list[str] | None = Field(default=None, max_length=30)

    @field_validator(*TEXT_LIMITS, *URL_FIELDS, mode="before")
    @classmethod
    def _blank_is_null(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str):
            # Experience is free text and keeps its line breaks; everything else is one line.
            value = value.strip() if info.field_name == "experience" else " ".join(value.split())
            return value or None
        return value

    @field_validator(*TEXT_LIMITS)
    @classmethod
    def _text_length(cls, value: str | None, info: ValidationInfo) -> str | None:
        limit = TEXT_LIMITS[info.field_name]
        if value is not None and len(value) > limit:
            raise ValueError(f"must be at most {limit} characters")
        return value

    @field_validator("business_email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is not None and not EMAIL_RE.fullmatch(value):
            raise ValueError("is not a valid email address")
        return value

    @field_validator("business_phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        phone = normalize_phone(value)
        if phone is None:
            raise ValueError("is not a valid phone number")
        return phone

    @field_validator(*URL_FIELDS)
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.match(r"https?://", value, re.I):
            value = "https://" + value
        parsed = urlsplit(value)
        if not parsed.hostname or "." not in parsed.hostname or " " in value or len(value) > 512:
            raise ValueError("is not a valid web address")
        return value

    @field_validator(*LIST_FIELDS)
    @classmethod
    def _clean_list(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for item in value:
            item = " ".join(item.split())[:300]
            if item and item.lower() not in {c.lower() for c in cleaned}:
                cleaned.append(item)
        return cleaned


@router.get("/{portfolio_id}")
def get_portfolio(portfolio_id: int, db: Session = Depends(get_db)) -> dict:
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(404, "Portfolio not found")
    return serialize(portfolio, detail=True)


@router.patch("/{portfolio_id}")
def update_portfolio(portfolio_id: int, payload: PortfolioUpdate, db: Session = Depends(get_db)) -> dict:
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(404, "Portfolio not found")
    sent = payload.model_fields_set
    if "favorite" in sent and payload.favorite is not None:
        portfolio.favorite = payload.favorite
    edited = list(portfolio.edited_fields or [])
    sources = dict(portfolio.sources or {})
    for name in EDITABLE_FIELDS:
        if name not in sent:
            continue
        value = getattr(payload, name)
        if name in LIST_FIELDS:
            value = value or []
        if value == getattr(portfolio, name):
            continue
        setattr(portfolio, name, value)
        if name == "skills":
            portfolio.skills_text = "," + ",".join(s.lower() for s in value) + "," if value else ""
        sources.pop(name, None)  # the value no longer comes from that page
        if name not in edited:
            edited.append(name)
    portfolio.edited_fields = edited
    portfolio.sources = sources
    db.commit()
    return serialize(portfolio, detail=True)


@router.delete("/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: int, db: Session = Depends(get_db)) -> None:
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(404, "Portfolio not found")
    db.delete(portfolio)
    db.commit()


@router.post("/{portfolio_id}/rescrape", status_code=201)
async def rescrape(portfolio_id: int, db: Session = Depends(get_db)) -> dict:
    """Queue a fresh scrape of one portfolio as a small import job."""
    from app.api.imports import create_import_job

    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise HTTPException(404, "Portfolio not found")
    job = create_import_job(db, [portfolio.portfolio_url], name=f"Re-scrape {portfolio.site_key}", force=True)
    manager.start(job.id)
    return {"job_id": job.id}
