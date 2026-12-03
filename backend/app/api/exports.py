"""Export endpoint."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Portfolio, Site, SiteStatus
from app.services import exporter
from app.services.portfolio_query import PortfolioFilters, filtered_query

router = APIRouter(prefix="/api/export", tags=["export"])


class ExportRequest(BaseModel):
    format: Literal["xlsx", "csv", "json", "txt"] = "xlsx"
    # all = every valid portfolio, filtered = the given filters, selected = the given ids
    scope: Literal["all", "filtered", "selected"] = "all"
    ids: list[int] = Field(default_factory=list, max_length=20000)
    filters: PortfolioFilters = Field(default_factory=PortfolioFilters)
    sort: str = "match_score"
    order: Literal["asc", "desc"] = "desc"


@router.post("")
def export(payload: ExportRequest, db: Session = Depends(get_db)) -> Response:
    if payload.scope == "selected":
        if not payload.ids:
            raise HTTPException(422, "Select at least one portfolio to export.")
        portfolios = db.scalars(
            select(Portfolio).where(Portfolio.id.in_(payload.ids)).order_by(Portfolio.match_score.desc())
        ).all()
    else:
        filters = payload.filters if payload.scope == "filtered" else PortfolioFilters()
        portfolios = db.scalars(filtered_query(filters, payload.sort, payload.order)).all()

    failed: list[Site] = []
    if payload.format == "xlsx" and payload.scope != "selected":
        query = select(Site).where(Site.status.in_((SiteStatus.FAILED, SiteStatus.SKIPPED)))
        if payload.scope == "filtered" and payload.filters.job_id is not None:
            query = query.where(Site.job_id == payload.filters.job_id)
        failed = list(db.scalars(query.order_by(Site.updated_at.desc()).limit(20000)).all())

    content = exporter.export(payload.format, list(portfolios), failed)
    filename = f"portfolios-{datetime.now():%Y%m%d-%H%M%S}.{payload.format}"
    return Response(
        content=content,
        media_type=exporter.MEDIA_TYPES[payload.format],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Count": str(len(portfolios)),
            "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Count",
        },
    )
