"""Search jobs: creation, control, progress and the live event stream."""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db, new_session
from app.models import JobLog, JobStatus, SearchJob, Site
from app.services import settings_service
from app.services.criteria import REQUIRABLE_FIELDS, SearchCriteria
from app.services.geo import COUNTRIES
from app.services.jobs import job_progress, manager
from app.services.lexicon import SKILLS
from app.services.query_builder import CONTINUE_BATCH, build_queries, more_queries
from app.services.search import PROVIDERS

router = APIRouter(prefix="/api", tags=["jobs"])

ROLE_SUGGESTIONS = [
    "Software Engineer", "Full Stack Developer", "Frontend Developer", "Backend Developer", "Web Developer",
    "Mobile Developer", "iOS Developer", "Android Developer", "DevOps Engineer", "Cloud Engineer",
    "Data Scientist", "Data Engineer", "Data Analyst", "Machine Learning Engineer", "AI Engineer",
    "Security Engineer", "QA Engineer", "Game Developer", "Embedded Engineer", "UI/UX Designer",
    "Product Designer", "Graphic Designer", "Product Manager", "Technical Writer",
]
PORTFOLIO_TYPES = [
    {"value": "personal", "label": "Personal website (custom domain)"},
    {"value": "github_pages", "label": "GitHub Pages"},
    {"value": "vercel", "label": "Vercel"},
    {"value": "netlify", "label": "Netlify"},
    {"value": "other_hosts", "label": "Other hosts (Cloudflare Pages, GitLab Pages, Firebase, Render)"},
]


class JobCreate(BaseModel):
    criteria: SearchCriteria
    name: str | None = Field(default=None, max_length=255)
    start: bool = True


def serialize_job(db: Session, job: SearchJob) -> dict:
    return {
        "id": job.id,
        "name": job.name,
        "source": job.source,
        "status": job.status,
        "provider": job.provider,
        "criteria": job.criteria,
        "queries": job.queries,
        "error": job.error,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "can_continue": can_continue(job),
        "progress": job_progress(db, job, live_elapsed=manager.live_elapsed(job), current=manager.current(job.id)),
    }


def can_continue(job: SearchJob) -> bool:
    """A finished search with result pages still unread, or new query variations left to run."""
    if job.source != "search" or job.status != JobStatus.COMPLETED:
        return False
    return job.query_index < len(job.queries or []) or bool(next_queries(job, limit=1))


def next_queries(job: SearchJob, provider: str | None = None, limit: int = CONTINUE_BATCH) -> list[str]:
    """Variations of a search's criteria that none of its queries covered yet."""
    try:
        criteria = SearchCriteria(**(job.criteria or {}))
    except ValueError:
        return []
    return more_queries(criteria, provider or job.provider or criteria.provider, job.queries or [], limit)


def get_job_or_404(db: Session, job_id: int) -> SearchJob:
    job = db.get(SearchJob, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/meta/options")
def options() -> dict:
    """Reference data for the search form."""
    return {
        "countries": sorted(COUNTRIES),
        "skills": sorted(SKILLS) + ["Go", "R", "C", "Swift"],
        "roles": ROLE_SUGGESTIONS,
        "portfolio_types": PORTFOLIO_TYPES,
        "required_fields": list(REQUIRABLE_FIELDS),
        "providers": [
            {"value": name, "label": cls.label, "requires_key": cls.requires_key} for name, cls in PROVIDERS.items()
        ],
    }


@router.post("/jobs/preview")
def preview(criteria: SearchCriteria, db: Session = Depends(get_db)) -> dict:
    """Show the queries a search would run, without running it."""
    settings = settings_service.load(db)
    provider = criteria.provider or settings.search_provider
    queries = build_queries(criteria, provider)
    page_size = PROVIDERS[provider].page_size
    # With auto-continue, every variation may run until max_results is reached.
    variations = len(more_queries(criteria, provider, queries, limit=100_000)) if criteria.auto_continue else 0
    return {
        "queries": queries,
        "provider": provider,
        "provider_configured": bool(settings.provider_key(provider)) or not PROVIDERS[provider].requires_key,
        "more_variations": variations,
        "max_api_requests": min(
            (len(queries) + variations) * PROVIDERS[provider].max_pages, -(-criteria.max_results * 3 // page_size)
        ),
    }


@router.post("/jobs", status_code=201)
async def create_job(payload: JobCreate, db: Session = Depends(get_db)) -> dict:
    settings = settings_service.load(db)
    criteria = payload.criteria
    provider = criteria.provider or settings.search_provider
    queries = build_queries(criteria, provider)
    if not queries:
        raise HTTPException(422, "Describe who you are looking for (title, skill or keyword) or where (country, state or city).")
    if PROVIDERS[provider].requires_key and not settings.provider_key(provider):
        raise HTTPException(
            400, f"No API key is configured for {PROVIDERS[provider].label}. Add one on the Settings page."
        )
    job = SearchJob(
        name=payload.name or criteria.summary(),
        source="search",
        provider=provider,
        criteria=criteria.model_dump(),
        queries=queries,
    )
    db.add(job)
    db.commit()
    if payload.start:
        manager.start(job.id)
        await asyncio.sleep(0)
        db.refresh(job)
    return serialize_job(db, job)


@router.get("/jobs")
def list_jobs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    total = db.scalar(select(func.count()).select_from(SearchJob))
    jobs = db.scalars(select(SearchJob).order_by(SearchJob.id.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [serialize_job(db, job) for job in jobs]}


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    return serialize_job(db, get_job_or_404(db, job_id))


@router.get("/jobs/{job_id}/logs")
def job_logs(job_id: int, limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db)) -> list[dict]:
    get_job_or_404(db, job_id)
    rows = db.scalars(select(JobLog).where(JobLog.job_id == job_id).order_by(JobLog.id.desc()).limit(limit)).all()
    return [{"id": r.id, "ts": r.ts, "level": r.level, "message": r.message} for r in reversed(rows)]


@router.get("/jobs/{job_id}/sites")
def job_sites(
    job_id: int,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    get_job_or_404(db, job_id)
    query = select(Site).where(Site.job_id == job_id)
    if status:
        query = query.where(Site.status.in_(status.split(",")))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Site.updated_at.desc(), Site.id.desc()).limit(limit).offset(offset)).all()
    return {
        "total": total,
        "items": [
            {
                "id": s.id,
                "url": s.url,
                "title": s.title,
                "status": s.status,
                "error": s.error,
                "http_status": s.http_status,
                "attempts": s.attempts,
                "portfolio_id": s.portfolio_id,
                "updated_at": s.updated_at,
            }
            for s in rows
        ],
    }


@router.post("/jobs/{job_id}/start")
@router.post("/jobs/{job_id}/resume")
async def start_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = get_job_or_404(db, job_id)
    if job.status == JobStatus.COMPLETED:
        raise HTTPException(409, "This job has already completed. Use re-run to search again.")
    manager.start(job_id)
    await asyncio.sleep(0.05)
    db.refresh(job)
    return serialize_job(db, job)


@router.post("/jobs/{job_id}/pause")
async def pause_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = get_job_or_404(db, job_id)
    if not manager.pause(job_id):
        raise HTTPException(409, "This job is not running.")
    db.refresh(job)
    return serialize_job(db, job)


@router.post("/jobs/{job_id}/stop")
async def stop_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = get_job_or_404(db, job_id)
    await manager.stop(job_id)
    db.refresh(job)
    return serialize_job(db, job)


@router.post("/jobs/{job_id}/retry-failed")
async def retry_failed(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = get_job_or_404(db, job_id)
    retried = manager.retry_failed(job_id)
    await asyncio.sleep(0.05)
    db.refresh(job)
    return {"retried": retried, "job": serialize_job(db, job)}


@router.post("/jobs/{job_id}/rerun", status_code=201)
async def rerun_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    """Create and start a new job with the same criteria."""
    original = get_job_or_404(db, job_id)
    if original.source != "search":
        raise HTTPException(409, "Only search jobs can be re-run. Import the URLs again instead.")
    return await create_job(JobCreate(criteria=SearchCriteria(**original.criteria), name=original.name), db)


@router.post("/jobs/{job_id}/continue", status_code=201)
async def continue_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    """Start a new job that carries on from where a finished search stopped.

    The new job uses the same criteria. If result pages are still unread, it
    begins at the previous job's checkpoint (query and result page) instead of
    the first page. If every page has been read, it runs the next batch of query
    variations of the same criteria (cities of the requested state, more
    phrasings, more hosts) that no earlier query covered. Either way it discovers
    the next batch of websites up to the same maximum.
    """
    previous = get_job_or_404(db, job_id)
    if previous.source != "search":
        raise HTTPException(409, "Only search jobs can be continued.")
    if previous.status != JobStatus.COMPLETED:
        raise HTTPException(409, "This job has not finished. Use resume to carry on with it.")
    settings = settings_service.load(db)
    provider = previous.provider or settings.search_provider
    queries = list(previous.queries or [])
    query_index, query_page = previous.query_index, previous.query_page
    if query_index >= len(queries):
        extra = next_queries(previous, provider)
        if not extra:
            raise HTTPException(
                409,
                "This search has already read every available result page and every variation of its "
                "criteria. Change the stack, city or keywords to find more portfolios.",
            )
        query_index, query_page = len(queries), 0
        queries += extra
    if PROVIDERS[provider].requires_key and not settings.provider_key(provider):
        raise HTTPException(
            400, f"No API key is configured for {PROVIDERS[provider].label}. Add one on the Settings page."
        )
    base_name = previous.name.split(" (continued")[0]
    part = db.scalar(select(func.count()).select_from(SearchJob).where(SearchJob.name.like(f"{base_name} (continued%"))) or 0
    job = SearchJob(
        name=f"{base_name} (continued {part + 1})"[:255],
        source="search",
        provider=provider,
        criteria=previous.criteria,
        queries=queries,
        query_index=query_index,
        query_page=query_page,
    )
    db.add(job)
    db.commit()
    manager.start(job.id)
    await asyncio.sleep(0)
    db.refresh(job)
    return serialize_job(db, job)


@router.delete("/jobs/{job_id}", status_code=204)
async def delete_job(job_id: int, db: Session = Depends(get_db)) -> None:
    """Delete a job and its queue. Portfolios already extracted are kept."""
    job = get_job_or_404(db, job_id)
    await manager.stop(job_id)
    db.refresh(job)
    db.delete(job)
    db.commit()


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: int, request: Request) -> StreamingResponse:
    """Server-Sent Events: `snapshot` first, then `progress`, `log` and `site` events."""
    with new_session() as db:
        job = get_job_or_404(db, job_id)
        snapshot = {
            "progress": job_progress(db, job, live_elapsed=manager.live_elapsed(job), current=manager.current(job_id)),
            "logs": [
                {"id": r.id, "ts": r.ts.isoformat(), "level": r.level, "message": r.message}
                for r in reversed(
                    db.scalars(select(JobLog).where(JobLog.job_id == job_id).order_by(JobLog.id.desc()).limit(200)).all()
                )
            ],
        }
    queue = manager.bus.subscribe(job_id)

    def frame(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"

    async def stream():
        try:
            yield frame("snapshot", snapshot)
            while True:
                if await request.is_disconnected():
                    break
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield frame(message["event"], message["data"])
        finally:
            manager.bus.unsubscribe(job_id, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
