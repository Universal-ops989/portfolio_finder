"""Background job queue: discovery and scraping with pause / resume / stop.

All progress lives in the database (query checkpoint and one row per
discovered site), so a job interrupted by a restart continues where it
stopped. Live updates are fanned out to Server-Sent-Events subscribers.
"""
import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_config
from app.database import session_scope, utcnow
from app.models import JobLog, JobStatus, Portfolio, SearchJob, Site, SiteStatus
from app.services import settings_service
from app.services.criteria import SearchCriteria
from app.services.discovery import evaluate_result
from app.services.geo import country_code
from app.services.pipeline import SiteResult, build_fetcher, process_site
from app.services.query_builder import more_queries
from app.services.scraper.browser import BrowserRenderer
from app.services.scraper.fetcher import Fetcher
from app.services.search import SearchError, SearchProvider, create_provider
from app.services.settings_service import RuntimeSettings

logger = logging.getLogger(__name__)

MAX_LOG_ROWS_PER_JOB = 2000
# Auto-continue gives up after this many batches of variations in a row found no new website.
AUTO_CONTINUE_IDLE_BATCHES = 2


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class EventBus:
    """In-process pub/sub keyed by job id."""

    def __init__(self) -> None:
        self._subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, job_id: int) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subscribers[job_id].add(queue)
        return queue

    def unsubscribe(self, job_id: int, queue: asyncio.Queue) -> None:
        self._subscribers[job_id].discard(queue)
        if not self._subscribers[job_id]:
            self._subscribers.pop(job_id, None)

    def publish(self, job_id: int, event: str, data: dict) -> None:
        for queue in list(self._subscribers.get(job_id, ())):
            try:
                queue.put_nowait({"event": event, "data": data})
            except asyncio.QueueFull:
                pass  # a slow client misses an update; the next progress event catches it up


def site_counts(db: Session, job_id: int) -> dict[str, int]:
    rows = db.execute(select(Site.status, func.count()).where(Site.job_id == job_id).group_by(Site.status)).all()
    return {status: count for status, count in rows}


def job_progress(db: Session, job: SearchJob, *, live_elapsed: float | None = None, current: dict | None = None) -> dict:
    counts = site_counts(db, job.id)
    discovered = sum(counts.values())
    succeeded = counts.get(SiteStatus.DONE, 0)
    failed = counts.get(SiteStatus.FAILED, 0)
    skipped = counts.get(SiteStatus.SKIPPED, 0)
    remaining = counts.get(SiteStatus.QUEUED, 0) + counts.get(SiteStatus.PROCESSING, 0)
    processed = succeeded + failed + skipped
    valid = db.scalar(
        select(func.count()).select_from(Portfolio).where(Portfolio.job_id == job.id, Portfolio.is_portfolio.is_(True))
    )
    target = discovered
    if job.source == "search" and not job.discovery_done:
        target = max(discovered, int((job.criteria or {}).get("max_results") or 0))
    finished = job.status == JobStatus.COMPLETED
    percent = 100.0 if finished else (round(100 * processed / target, 1) if target else 0.0)
    if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.STOPPED):
        phase = "done"
    elif job.source == "search" and not job.discovery_done:
        phase = "discovering"
    else:
        phase = "scraping"
    current = current or {}
    return {
        "job_id": job.id,
        "status": job.status,
        "phase": phase,
        "current_query": current.get("query"),
        "current_sites": current.get("sites", []),
        "queries_total": len(job.queries or []),
        "query_index": min(job.query_index, len(job.queries or [])),
        "discovered": discovered,
        "processed": processed,
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "remaining": remaining,
        "valid": valid or 0,
        "duplicates": job.duplicates,
        "filtered": job.filtered,
        "percent": min(percent, 100.0),
        "elapsed_seconds": round(live_elapsed if live_elapsed is not None else job.elapsed_seconds, 1),
        "error": job.error,
    }


def save_result(db: Session, job: SearchJob, site: Site, result: SiteResult) -> Portfolio | None:
    """Persist the outcome of processing one site. Returns the stored portfolio, if any."""
    site.http_status = result.scrape.http_status
    existing = db.scalar(select(Portfolio).where(Portfolio.site_key == site.site_key))
    if not result.ok:
        site.status = SiteStatus.SKIPPED if result.scrape.restricted else SiteStatus.FAILED
        site.error = result.scrape.error or "No readable pages"
        if existing is not None and not result.scrape.restricted:
            existing.website_status = "unavailable"
        return None

    data, classification = result.data, result.classification
    assert data is not None and classification is not None
    portfolio = existing or Portfolio(site_key=site.site_key, portfolio_url=site.url)
    if existing is None:
        db.add(portfolio)
    portfolio.job_id = job.id
    portfolio.portfolio_url = site.url
    edited = set(portfolio.edited_fields or [])  # corrected by hand: keep the user's value
    for name in (
        "full_name", "professional_title", "matched_role", "country", "location", "experience",
        "years_experience", "github", "linkedin", "contact_page", "business_email", "business_phone", "resume_url", "source_url",
    ):
        if name not in edited:
            setattr(portfolio, name, getattr(data, name))
    if "skills" not in edited:
        portfolio.skills = list(data.skills)
        portfolio.skills_text = "," + ",".join(s.lower() for s in data.skills) + "," if data.skills else ""
    if "education" not in edited:
        portfolio.education = list(data.education)
    portfolio.projects = list(data.projects)
    portfolio.sources = {field: url for field, url in data.sources.items() if field not in edited}
    portfolio.pages_scraped = list(data.pages_scraped)
    portfolio.website_status = "active"
    portfolio.match_score = classification.score
    portfolio.score_breakdown = classification.breakdown()
    portfolio.is_portfolio = classification.is_portfolio
    portfolio.rendered_with = result.scrape.rendered_with
    portfolio.extraction_method = result.extraction_method
    portfolio.scraped_at = utcnow()
    db.flush()
    site.status = SiteStatus.DONE
    site.error = None
    site.portfolio_id = portfolio.id
    return portfolio


class JobRunner:
    def __init__(self, job_id: int, manager: "JobManager"):
        self.job_id = job_id
        self.manager = manager
        self.task: asyncio.Task | None = None
        self._resume = asyncio.Event()
        self._resume.set()
        self._stop_requested = False
        self._clock_started: float | None = None
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._current_query: str | None = None
        self._current_sites: dict[int, str] = {}
        self._last_progress = 0.0

    # -- helpers --------------------------------------------------------------

    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    def live_elapsed(self, stored: float) -> float:
        return stored + (time.monotonic() - self._clock_started if self._clock_started is not None else 0.0)

    def _bank_clock(self, job: SearchJob) -> None:
        if self._clock_started is not None:
            job.elapsed_seconds += time.monotonic() - self._clock_started
            self._clock_started = None

    def _current(self) -> dict:
        return {"query": self._current_query, "sites": list(self._current_sites.values())}

    def log(self, message: str, level: str = "info") -> None:
        with session_scope() as db:
            row = JobLog(job_id=self.job_id, level=level, message=message[:2000])
            db.add(row)
            db.flush()
            payload = {"id": row.id, "ts": _iso(row.ts), "level": level, "message": row.message}
        self.manager.bus.publish(self.job_id, "log", payload)

    def emit_progress(self, *, force: bool = True) -> None:
        now = time.monotonic()
        if not force and now - self._last_progress < 0.5:
            return
        self._last_progress = now
        with session_scope() as db:
            job = db.get(SearchJob, self.job_id)
            if job is None:
                return
            payload = job_progress(db, job, live_elapsed=self.live_elapsed(job.elapsed_seconds), current=self._current())
        self.manager.bus.publish(self.job_id, "progress", payload)

    async def _gate(self) -> None:
        """Block while paused; abort the caller when the job is being stopped."""
        await self._resume.wait()
        if self._stop_requested:
            raise asyncio.CancelledError

    # -- control --------------------------------------------------------------

    def pause(self) -> None:
        if self.paused:
            return
        self._resume.clear()
        with session_scope() as db:
            job = db.get(SearchJob, self.job_id)
            if job:
                self._bank_clock(job)
                job.status = JobStatus.PAUSED
        self.log("Job paused. Sites already in progress will finish.", "warning")
        self.emit_progress()

    def resume(self) -> None:
        if not self.paused:
            return
        with session_scope() as db:
            job = db.get(SearchJob, self.job_id)
            if job:
                job.status = JobStatus.RUNNING
        self._clock_started = time.monotonic()
        self._resume.set()
        self.log("Job resumed.")
        self.emit_progress()

    async def stop(self) -> None:
        self._stop_requested = True
        self._resume.set()
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass

    # -- main loop ------------------------------------------------------------

    async def run(self) -> None:
        fetcher: Fetcher | None = None
        renderer: BrowserRenderer | None = None
        final_status = JobStatus.COMPLETED
        error: str | None = None
        try:
            with session_scope() as db:
                job = db.get(SearchJob, self.job_id)
                if job is None:
                    return
                settings = settings_service.load(db)
                criteria = SearchCriteria(**job.criteria) if job.source == "search" else None
                force = bool((job.criteria or {}).get("force"))
                job.status = JobStatus.RUNNING
                job.error = None
                job.finished_at = None
                job.started_at = job.started_at or utcnow()
                # Sites that were mid-flight when a previous run ended go back to the queue.
                db.execute(
                    update(Site)
                    .where(Site.job_id == self.job_id, Site.status == SiteStatus.PROCESSING)
                    .values(status=SiteStatus.QUEUED)
                )
                queued = db.scalars(
                    select(Site.id).where(Site.job_id == self.job_id, Site.status == SiteStatus.QUEUED).order_by(Site.id)
                ).all()
                needs_discovery = job.source == "search" and not job.discovery_done
            self._clock_started = time.monotonic()
            for site_id in queued:
                self._queue.put_nowait(site_id)
            self.log("Job started." if not queued else f"Job started with {len(queued)} sites already queued.")
            self.emit_progress()

            fetcher = self.manager.fetcher_factory(settings)
            if settings.use_browser:
                renderer = self.manager.renderer_factory(settings)

            workers = [
                asyncio.create_task(self._worker(fetcher, renderer, settings, criteria))
                for _ in range(max(1, settings.max_concurrency))
            ]
            try:
                if needs_discovery and criteria is not None:
                    error = await self._discover(settings, criteria, force)
                await self._queue.join()
            finally:
                for worker in workers:
                    worker.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
            if error:
                with session_scope() as db:
                    if not db.scalar(select(func.count()).select_from(Site).where(Site.job_id == self.job_id)):
                        final_status = JobStatus.FAILED
        except asyncio.CancelledError:
            final_status = JobStatus.STOPPED
        except Exception as exc:  # keep the job record truthful even on unexpected errors
            logger.exception("Job %s crashed", self.job_id)
            final_status = JobStatus.FAILED
            error = f"Unexpected error: {exc.__class__.__name__}: {exc}"
        finally:
            if fetcher is not None:
                await fetcher.aclose()
            if renderer is not None:
                await renderer.aclose()
            self._current_query = None
            self._current_sites.clear()
            with session_scope() as db:
                job = db.get(SearchJob, self.job_id)
                if job is not None:
                    self._bank_clock(job)
                    db.execute(
                        update(Site)
                        .where(Site.job_id == self.job_id, Site.status == SiteStatus.PROCESSING)
                        .values(status=SiteStatus.QUEUED)
                    )
                    job.status = final_status
                    job.error = error
                    if final_status != JobStatus.STOPPED:
                        job.finished_at = utcnow()
            messages = {
                JobStatus.COMPLETED: ("Job completed." + (f" Note: {error}" if error else ""), "warning" if error else "success"),
                JobStatus.STOPPED: ("Job stopped. It can be resumed later.", "warning"),
                JobStatus.FAILED: (f"Job failed: {error}", "error"),
            }
            self.log(*messages[final_status])
            self.emit_progress()
            self.manager._runner_finished(self)

    async def _discover(self, settings: RuntimeSettings, criteria: SearchCriteria, force: bool) -> str | None:
        """Run search queries from the stored checkpoint. Returns an error message, if any."""
        with session_scope() as db:
            job = db.get(SearchJob, self.job_id)
            provider_name = job.provider or settings.search_provider
            queries = list(job.queries or [])
        try:
            provider: SearchProvider = self.manager.provider_factory(provider_name, settings.provider_key(provider_name))
        except SearchError as exc:
            self.log(str(exc), "error")
            return str(exc)

        excluded = set(settings.excluded_domains)
        region = country_code(criteria.countries[0]) if len(criteria.countries) == 1 else None
        error: str | None = None
        idle_batches, batch_start = 0, None
        try:
            while True:
                await self._gate()
                with session_scope() as db:
                    job = db.get(SearchJob, self.job_id)
                    discovered = db.scalar(select(func.count()).select_from(Site).where(Site.job_id == self.job_id))
                    index, page = job.query_index, job.query_page
                if discovered >= criteria.max_results:
                    break
                if index >= len(queries):
                    if not criteria.auto_continue:
                        break
                    # Auto-continue: append the next variations of the same criteria to this job.
                    idle_batches = idle_batches + 1 if batch_start is not None and discovered == batch_start else 0
                    if idle_batches >= AUTO_CONTINUE_IDLE_BATCHES:
                        self.log(
                            f"Auto-continue stopped: the last {AUTO_CONTINUE_IDLE_BATCHES} batches of variations "
                            "found no new websites.",
                            "warning",
                        )
                        break
                    extra = more_queries(criteria, provider_name, queries)
                    if not extra:
                        self.log("Auto-continue finished: every variation of this search has been run.")
                        break
                    queries += extra
                    batch_start = discovered
                    with session_scope() as db:
                        db.get(SearchJob, self.job_id).queries = list(queries)
                    self.log(
                        f"All queries read with {discovered} of {criteria.max_results} websites found. "
                        f"Auto-continue: running {len(extra)} more variations of this search."
                    )
                    self.emit_progress()
                    continue
                query = queries[index]
                self._current_query = query
                self.emit_progress(force=False)
                try:
                    results = await provider.search(query, page, region)
                except SearchError as exc:
                    self.log(f"Search failed for {query}: {exc}", "error")
                    if exc.fatal:
                        error = str(exc)
                        break
                    results = None

                added = 0
                with session_scope() as db:
                    job = db.get(SearchJob, self.job_id)
                    known = set(db.scalars(select(Site.site_key).where(Site.job_id == self.job_id)).all())
                    new_ids: list[Site] = []
                    hit_limit = False
                    for result in results or []:
                        candidate, _reason = evaluate_result(result, criteria, excluded)
                        if candidate is None:
                            job.filtered += 1
                            continue
                        # Known from earlier jobs: stored as a portfolio, or tried before and
                        # unreachable / access-restricted. ("Retry failed" on that job retries those.)
                        already_stored = not force and (
                            db.scalar(select(Portfolio.id).where(Portfolio.site_key == candidate.site_key))
                            or db.scalar(
                                select(Site.id).where(
                                    Site.site_key == candidate.site_key,
                                    Site.job_id != self.job_id,
                                    Site.status.in_((SiteStatus.FAILED, SiteStatus.SKIPPED)),
                                )
                            )
                        )
                        if candidate.site_key in known or already_stored:
                            job.duplicates += 1
                            continue
                        if discovered + added >= criteria.max_results:
                            hit_limit = True
                            break
                        known.add(candidate.site_key)
                        site = Site(
                            job_id=self.job_id,
                            url=candidate.url,
                            site_key=candidate.site_key,
                            title=(candidate.title or None) and candidate.title[:500],
                            snippet=candidate.snippet or None,
                            query=query[:1000],
                        )
                        db.add(site)
                        new_ids.append(site)
                        added += 1
                    known_end = getattr(provider, "exhausted", None)
                    exhausted = results is None or (
                        known_end if known_end is not None else len(results) < max(1, provider.page_size // 2)
                    )
                    if hit_limit:
                        # Unread results remain on this page: keep the checkpoint here so a
                        # continuation of this search picks them up.
                        pass
                    elif exhausted or page + 1 >= provider.max_pages:
                        job.query_index, job.query_page = index + 1, 0
                    else:
                        job.query_page = page + 1
                    db.flush()
                    ids = [site.id for site in new_ids]
                for site_id in ids:
                    self._queue.put_nowait(site_id)
                if results is not None:
                    self.log(f"{query} (page {page + 1}): {len(results)} results, {added} new sites")
                self.emit_progress()
        finally:
            await provider.aclose()
            self._current_query = None
        with session_scope() as db:
            job = db.get(SearchJob, self.job_id)
            job.discovery_done = True
            total = db.scalar(select(func.count()).select_from(Site).where(Site.job_id == self.job_id))
        self.log(f"Discovery finished: {total} websites queued.")
        self.emit_progress()
        return error

    async def _worker(self, fetcher: Fetcher, renderer, settings: RuntimeSettings, criteria: SearchCriteria | None) -> None:
        while True:
            site_id = await self._queue.get()
            try:
                await self._gate()
                with session_scope() as db:
                    site = db.get(Site, site_id)
                    if site is None or site.status != SiteStatus.QUEUED:
                        continue
                    site.status = SiteStatus.PROCESSING
                    site.attempts += 1
                    url = site.url
                self._current_sites[site_id] = url
                self.emit_progress(force=False)
                try:
                    result = await process_site(url, fetcher, settings, criteria=criteria, renderer=renderer)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Processing %s failed", url)
                    with session_scope() as db:
                        site = db.get(Site, site_id)
                        site.status = SiteStatus.FAILED
                        site.error = f"{exc.__class__.__name__}: {exc}"[:500]
                    self.log(f"{url}: unexpected error ({exc.__class__.__name__})", "error")
                    continue
                with session_scope() as db:
                    job = db.get(SearchJob, self.job_id)
                    site = db.get(Site, site_id)
                    portfolio = save_result(db, job, site, result)
                    status, site_error = site.status, site.error
                    summary = None
                    if portfolio is not None:
                        summary = {
                            "id": portfolio.id,
                            "name": portfolio.full_name,
                            "title": portfolio.professional_title,
                            "score": portfolio.match_score,
                            "is_portfolio": portfolio.is_portfolio,
                        }
                if summary:
                    who = " - ".join(p for p in (summary["name"], summary["title"]) if p) or "no name found"
                    verdict = "portfolio" if summary["is_portfolio"] else "not a match"
                    self.log(f"{url}: {who} (score {summary['score']}, {verdict})", "success" if summary["is_portfolio"] else "info")
                else:
                    self.log(f"{url}: {site_error}", "warning" if status == SiteStatus.SKIPPED else "error")
                for note in result.notes:
                    self.log(f"{url}: {note}", "warning")
                self.manager.bus.publish(
                    self.job_id, "site", {"id": site_id, "url": url, "status": status, "error": site_error, "portfolio": summary}
                )
            except asyncio.CancelledError:
                with session_scope() as db:
                    site = db.get(Site, site_id)
                    if site is not None and site.status == SiteStatus.PROCESSING:
                        site.status = SiteStatus.QUEUED
                raise
            finally:
                self._current_sites.pop(site_id, None)
                self._queue.task_done()
                self.emit_progress(force=False)


class JobManager:
    def __init__(self) -> None:
        self.bus = EventBus()
        self.runners: dict[int, JobRunner] = {}
        # Overridable for tests.
        self.provider_factory: Callable[[str, str], SearchProvider] = create_provider
        self.fetcher_factory: Callable[[RuntimeSettings], Fetcher] = build_fetcher
        self.renderer_factory: Callable[[RuntimeSettings], BrowserRenderer] = lambda settings: BrowserRenderer(
            user_agent=get_config().user_agent, timeout=max(settings.request_timeout, 20.0)
        )

    def _runner_finished(self, runner: JobRunner) -> None:
        if self.runners.get(runner.job_id) is runner:
            self.runners.pop(runner.job_id, None)

    def is_active(self, job_id: int) -> bool:
        return job_id in self.runners

    def live_elapsed(self, job: SearchJob) -> float:
        runner = self.runners.get(job.id)
        return runner.live_elapsed(job.elapsed_seconds) if runner else job.elapsed_seconds

    def current(self, job_id: int) -> dict:
        runner = self.runners.get(job_id)
        return runner._current() if runner else {}

    def start(self, job_id: int) -> None:
        """Start (or continue) a job. No-op when it is already running."""
        if job_id in self.runners:
            self.runners[job_id].resume()
            return
        runner = JobRunner(job_id, self)
        self.runners[job_id] = runner
        runner.task = asyncio.create_task(runner.run(), name=f"job-{job_id}")

    def pause(self, job_id: int) -> bool:
        runner = self.runners.get(job_id)
        if runner is None:
            return False
        runner.pause()
        return True

    async def stop(self, job_id: int) -> None:
        runner = self.runners.get(job_id)
        if runner is not None:
            await runner.stop()
            return
        with session_scope() as db:
            job = db.get(SearchJob, job_id)
            if job is not None and job.status in (JobStatus.PAUSED, JobStatus.PENDING, JobStatus.RUNNING):
                job.status = JobStatus.STOPPED

    def retry_failed(self, job_id: int) -> int:
        """Re-queue failed sites (not ones skipped for access restrictions) and continue the job."""
        with session_scope() as db:
            sites = db.scalars(select(Site).where(Site.job_id == job_id, Site.status == SiteStatus.FAILED)).all()
            for site in sites:
                site.status = SiteStatus.QUEUED
                site.error = None
            count = len(sites)
        if count:
            runner = self.runners.get(job_id)
            if runner is not None:
                with session_scope() as db:
                    ids = db.scalars(select(Site.id).where(Site.job_id == job_id, Site.status == SiteStatus.QUEUED)).all()
                for site_id in ids:
                    runner._queue.put_nowait(site_id)
                runner.resume()
            else:
                self.start(job_id)
        return count

    def recover(self) -> None:
        """After a restart, mark jobs that were running as paused so they can be resumed."""
        with session_scope() as db:
            interrupted = db.scalars(select(SearchJob).where(SearchJob.status.in_(JobStatus.ACTIVE))).all()
            for job in interrupted:
                job.status = JobStatus.PAUSED
                db.add(JobLog(job_id=job.id, level="warning", message="Server restarted while this job was running. Resume to continue."))
            db.execute(update(Site).where(Site.status == SiteStatus.PROCESSING).values(status=SiteStatus.QUEUED))
            # Keep the log table bounded.
            for (job_id,) in db.execute(
                select(JobLog.job_id).group_by(JobLog.job_id).having(func.count() > MAX_LOG_ROWS_PER_JOB)
            ).all():
                cutoff = db.scalar(
                    select(JobLog.id).where(JobLog.job_id == job_id).order_by(JobLog.id.desc()).offset(MAX_LOG_ROWS_PER_JOB).limit(1)
                )
                if cutoff:
                    db.query(JobLog).filter(JobLog.job_id == job_id, JobLog.id <= cutoff).delete()

    async def shutdown(self) -> None:
        """Stop all runners at server shutdown, leaving their jobs resumable."""
        for runner in list(self.runners.values()):
            await runner.stop()
            with session_scope() as db:
                job = db.get(SearchJob, runner.job_id)
                if job is not None and job.status == JobStatus.STOPPED:
                    job.status = JobStatus.PAUSED


manager = JobManager()
