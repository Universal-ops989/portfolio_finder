"""File import: extract URLs from uploads and queue them for scraping."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Portfolio, SearchJob, Site
from app.services import settings_service
from app.services.discovery import candidate_from_url
from app.services.importer import MAX_FILE_BYTES, ImportError_, urls_from_file
from app.services.jobs import manager
from app.services.url_utils import extract_urls

router = APIRouter(prefix="/api/import", tags=["import"])

MAX_URLS_PER_IMPORT = 5000


def _review(db: Session, urls: list[str]) -> dict:
    """Collapse URLs to one entry per website and label each as new, existing or excluded."""
    excluded = set(settings_service.load(db).excluded_domains)
    items: list[dict] = []
    seen: set[str] = set()
    duplicates = 0
    for url in urls:
        candidate, reason = candidate_from_url(url, excluded)
        if candidate is None:
            items.append({"url": url, "site_key": None, "status": "excluded", "reason": reason})
            continue
        if candidate.site_key in seen:
            duplicates += 1
            continue
        seen.add(candidate.site_key)
        items.append({"url": candidate.url, "site_key": candidate.site_key, "status": "new", "reason": None})
    keys = [item["site_key"] for item in items if item["site_key"]]
    existing: set[str] = set()
    for start in range(0, len(keys), 500):
        existing.update(db.scalars(select(Portfolio.site_key).where(Portfolio.site_key.in_(keys[start : start + 500]))))
    for item in items:
        if item["site_key"] in existing:
            item["status"] = "existing"
            item["reason"] = "already in the database"
    return {
        "items": items,
        "counts": {
            "found": len(urls),
            "new": sum(i["status"] == "new" for i in items),
            "existing": sum(i["status"] == "existing" for i in items),
            "excluded": sum(i["status"] == "excluded" for i in items),
            "duplicates_removed": duplicates,
        },
    }


def create_import_job(db: Session, urls: list[str], *, name: str | None = None, force: bool = False) -> SearchJob:
    review = _review(db, urls)
    wanted = {"new", "existing"} if force else {"new"}
    selected = [item for item in review["items"] if item["status"] in wanted][:MAX_URLS_PER_IMPORT]
    if not selected:
        raise HTTPException(422, "No new portfolio URLs to scrape. They are all excluded or already in the database.")
    job = SearchJob(
        name=name or f"Import of {len(selected)} URL{'s' if len(selected) != 1 else ''}",
        source="import",
        criteria={"force": force, "url_count": len(selected)},
        queries=[],
        discovery_done=True,
        duplicates=review["counts"]["duplicates_removed"] + (0 if force else review["counts"]["existing"]),
        filtered=review["counts"]["excluded"],
    )
    db.add(job)
    db.flush()
    db.add_all(Site(job_id=job.id, url=item["url"], site_key=item["site_key"]) for item in selected)
    db.commit()
    return job


@router.post("/parse")
async def parse_upload(
    files: list[UploadFile] = File(default_factory=list),
    text: str = Form(""),
    db: Session = Depends(get_db),
) -> dict:
    """Extract URLs from uploaded files and/or pasted text, without queueing anything yet."""
    urls: list[str] = []
    file_reports: list[dict] = []
    for upload in files:
        content = await upload.read(MAX_FILE_BYTES + 1)
        try:
            found = urls_from_file(upload.filename or "", content)
            file_reports.append({"name": upload.filename, "urls": len(found), "error": None})
            urls.extend(found)
        except ImportError_ as exc:
            file_reports.append({"name": upload.filename, "urls": 0, "error": str(exc)})
    if text.strip():
        urls.extend(extract_urls(text, allow_bare_domains=True))
    unique = list(dict.fromkeys(urls))
    review = _review(db, unique)
    review["counts"]["found"] = len(urls)
    review["counts"]["duplicates_removed"] += len(urls) - len(unique)
    return {"files": file_reports, **review}


class ImportStart(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=MAX_URLS_PER_IMPORT)
    name: str | None = Field(default=None, max_length=255)
    rescrape_existing: bool = False


@router.post("/start", status_code=201)
async def start_import(payload: ImportStart, db: Session = Depends(get_db)) -> dict:
    from app.api.jobs import serialize_job

    job = create_import_job(db, payload.urls, name=payload.name, force=payload.rescrape_existing)
    manager.start(job.id)
    return serialize_job(db, job)
