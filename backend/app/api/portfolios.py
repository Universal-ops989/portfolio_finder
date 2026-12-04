"""Portfolio database: listing with filters, details, favourites, clean-up."""
from collections import Counter, defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Portfolio, SearchJob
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


class PortfolioUpdate(BaseModel):
    favorite: bool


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
    portfolio.favorite = payload.favorite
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
