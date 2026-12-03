"""Dashboard statistics."""
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.jobs import serialize_job
from app.database import get_db, utcnow
from app.models import Portfolio, SearchJob, Site, SiteStatus

router = APIRouter(prefix="/api/stats", tags=["stats"])

SCORE_BANDS = (("Excellent (90-100)", 90, 100), ("Strong (70-89)", 70, 89), ("Moderate (50-69)", 50, 69), ("Low (0-49)", 0, 49))


@router.get("")
def stats(db: Session = Depends(get_db)) -> dict:
    site_counts = dict(db.execute(select(Site.status, func.count()).group_by(Site.status)).all())
    valid = Portfolio.is_portfolio.is_(True)
    total_portfolios = db.scalar(select(func.count()).select_from(Portfolio))
    valid_count = db.scalar(select(func.count()).select_from(Portfolio).where(valid))
    average = db.scalar(select(func.avg(Portfolio.match_score)).where(valid))

    by_country = db.execute(
        select(Portfolio.country, func.count()).where(valid).group_by(Portfolio.country).order_by(func.count().desc())
    ).all()
    roles: Counter[str] = Counter()
    for matched, title in db.execute(select(Portfolio.matched_role, Portfolio.professional_title).where(valid)):
        roles[matched or title or "Unknown"] += 1

    scores = [s for (s,) in db.execute(select(Portfolio.match_score))]
    distribution = [
        {"label": label, "count": sum(low <= s <= high for s in scores)} for label, low, high in SCORE_BANDS
    ]

    since = utcnow() - timedelta(days=13)
    per_day: Counter[str] = Counter()
    for (scraped_at,) in db.execute(select(Portfolio.scraped_at).where(valid, Portfolio.scraped_at >= since)):
        per_day[scraped_at.date().isoformat()] += 1
    timeline = [
        {"date": (since + timedelta(days=i)).date().isoformat(), "count": per_day.get((since + timedelta(days=i)).date().isoformat(), 0)}
        for i in range(14)
    ]

    recent = db.scalars(select(SearchJob).order_by(SearchJob.id.desc()).limit(5)).all()
    return {
        "totals": {
            "discovered": sum(site_counts.values()),
            "scraped": site_counts.get(SiteStatus.DONE, 0),
            "valid_portfolios": valid_count,
            "rejected": total_portfolios - valid_count,
            "duplicates": db.scalar(select(func.coalesce(func.sum(SearchJob.duplicates), 0))),
            "failed": site_counts.get(SiteStatus.FAILED, 0) + site_counts.get(SiteStatus.SKIPPED, 0),
            "average_score": round(float(average), 1) if average is not None else None,
            "saved": db.scalar(select(func.count()).select_from(Portfolio).where(Portfolio.favorite.is_(True))),
            "jobs": db.scalar(select(func.count()).select_from(SearchJob)),
        },
        "by_country": [{"label": c or "Unknown", "count": n} for c, n in by_country[:12]],
        "by_role": [{"label": r, "count": n} for r, n in roles.most_common(10)],
        "score_distribution": distribution,
        "timeline": timeline,
        "recent_jobs": [serialize_job(db, job) for job in recent],
    }
