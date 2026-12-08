"""Shared filtering, sorting and serialization for portfolio records (table, export, stats)."""
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import Select, String, cast, func, or_, select

from app.models import Portfolio

SORTABLE = {
    "match_score": Portfolio.match_score,
    "full_name": Portfolio.full_name,
    "professional_title": Portfolio.professional_title,
    "country": Portfolio.country,
    "location": Portfolio.location,
    "years_experience": Portfolio.years_experience,
    "scraped_at": Portfolio.scraped_at,
    "portfolio_url": Portfolio.portfolio_url,
    "website_status": Portfolio.website_status,
    "business_email": Portfolio.business_email,
    "business_phone": Portfolio.business_phone,
}


class PortfolioFilters(BaseModel):
    q: str | None = Field(default=None, max_length=200)
    countries: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    # Free text matched against the stated location (city, state / province, region).
    location: str | None = Field(default=None, max_length=120)
    skills: list[str] = Field(default_factory=list)
    min_score: int | None = Field(default=None, ge=0, le=100)
    max_score: int | None = Field(default=None, ge=0, le=100)
    favorite: bool | None = None
    # all = every scraped site, valid = accepted portfolios, rejected = scored below the bar
    validity: Literal["all", "valid", "rejected"] = "valid"
    website_status: Literal["active", "unavailable"] | None = None
    job_id: int | None = None
    has_email: bool | None = None
    has_phone: bool | None = None
    has_github: bool | None = None
    has_linkedin: bool | None = None
    has_resume: bool | None = None


def _like(value: str) -> str:
    escaped = value.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def apply_filters(query: Select, f: PortfolioFilters) -> Select:
    if f.validity == "valid":
        query = query.where(Portfolio.is_portfolio.is_(True))
    elif f.validity == "rejected":
        query = query.where(Portfolio.is_portfolio.is_(False))
    if f.q and f.q.strip():
        pattern = _like(f.q.strip())
        columns = (
            Portfolio.full_name, Portfolio.professional_title, Portfolio.portfolio_url, Portfolio.location,
            Portfolio.country, Portfolio.business_email, Portfolio.business_phone, Portfolio.skills_text, Portfolio.experience,
            Portfolio.matched_role,
        )
        query = query.where(or_(*(func.lower(cast(c, String)).like(pattern, escape="\\") for c in columns)))
    if f.countries:
        named = [c for c in f.countries if c != "Unknown"]
        conditions = []
        if named:
            conditions.append(Portfolio.country.in_(named))
        if "Unknown" in f.countries:
            conditions.append(Portfolio.country.is_(None))
        query = query.where(or_(*conditions))
    if f.roles:
        query = query.where(
            or_(
                *(
                    or_(
                        func.lower(Portfolio.professional_title).like(_like(role), escape="\\"),
                        func.lower(Portfolio.matched_role).like(_like(role), escape="\\"),
                    )
                    for role in f.roles
                )
            )
        )
    if f.location and f.location.strip():
        pattern = _like(f.location.strip())
        query = query.where(
            or_(
                func.lower(Portfolio.location).like(pattern, escape="\\"),
                func.lower(Portfolio.country).like(pattern, escape="\\"),
            )
        )
    for skill in f.skills:  # every selected skill must be present
        query = query.where(Portfolio.skills_text.like(_like(f",{skill},"), escape="\\"))
    if f.min_score is not None:
        query = query.where(Portfolio.match_score >= f.min_score)
    if f.max_score is not None:
        query = query.where(Portfolio.match_score <= f.max_score)
    if f.favorite is not None:
        query = query.where(Portfolio.favorite.is_(f.favorite))
    if f.website_status:
        query = query.where(Portfolio.website_status == f.website_status)
    if f.job_id is not None:
        query = query.where(Portfolio.job_id == f.job_id)
    for flag, column in (
        (f.has_email, Portfolio.business_email),
        (f.has_phone, Portfolio.business_phone),
        (f.has_github, Portfolio.github),
        (f.has_linkedin, Portfolio.linkedin),
        (f.has_resume, Portfolio.resume_url),
    ):
        if flag is True:
            query = query.where(column.is_not(None))
        elif flag is False:
            query = query.where(column.is_(None))
    return query


def filtered_query(f: PortfolioFilters, sort: str = "match_score", order: str = "desc") -> Select:
    column = SORTABLE.get(sort, Portfolio.match_score)
    direction = column.asc() if order == "asc" else column.desc()
    return apply_filters(select(Portfolio), f).order_by(direction.nulls_last(), Portfolio.id.desc())


def serialize(p: Portfolio, *, detail: bool = False) -> dict:
    data = {
        "id": p.id,
        "job_id": p.job_id,
        "portfolio_url": p.portfolio_url,
        "full_name": p.full_name,
        "professional_title": p.professional_title,
        "matched_role": p.matched_role,
        "country": p.country,
        "location": p.location,
        "skills": p.skills or [],
        "years_experience": p.years_experience,
        "github": p.github,
        "linkedin": p.linkedin,
        "contact_page": p.contact_page,
        "business_email": p.business_email,
        "business_phone": p.business_phone,
        "resume_url": p.resume_url,
        "website_status": p.website_status,
        "match_score": p.match_score,
        "score_label": (p.score_breakdown or {}).get("label"),
        "is_portfolio": p.is_portfolio,
        "favorite": p.favorite,
        "source_url": p.source_url,
        "scraped_at": p.scraped_at,
        "project_count": len(p.projects or []),
    }
    if detail:
        data.update(
            experience=p.experience,
            education=p.education or [],
            projects=p.projects or [],
            score_breakdown=p.score_breakdown or {},
            sources=p.sources or {},
            edited_fields=p.edited_fields or [],
            pages_scraped=p.pages_scraped or [],
            rendered_with=p.rendered_with,
            extraction_method=p.extraction_method,
        )
    return data
