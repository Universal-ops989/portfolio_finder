"""Command-line helpers.

    python -m app.cli scrape https://example.dev [more urls...]
        Scrape sites with the built-in engine and print the extracted records as JSON.

    python -m app.cli crawl urls.txt [--save] [-o results.json]
        Bulk-crawl a list of URLs with Scrapy. --save stores the results in the
        database (as a completed import job) so they appear in the dashboard.
"""
import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

from app import database
from app.config import get_config
from app.models import JobStatus, SearchJob, Site
from app.services import settings_service
from app.services.discovery import candidate_from_url
from app.services.jobs import save_result
from app.services.pipeline import SiteResult, build_fetcher, process_site
from app.services.scraper.browser import BrowserRenderer
from app.services.url_utils import extract_urls

_SIGNAL_FIELDS = (
    "text", "has_intro", "has_about", "has_projects_section", "has_experience_section", "has_skills_section",
    "first_person", "company_voice", "template_markers", "commercial_markers", "mentions_portfolio", "name_in_domain",
)


def _record(url: str, result: SiteResult) -> dict:
    if not result.ok:
        return {"url": url, "error": result.scrape.error, "notes": result.notes}
    record = {k: v for k, v in asdict(result.data).items() if k not in _SIGNAL_FIELDS}
    record.update(
        match_score=result.classification.score,
        is_portfolio=result.classification.is_portfolio,
        score_breakdown=result.classification.breakdown(),
        rendered_with=result.scrape.rendered_with,
        notes=result.notes,
    )
    return record


def _load_settings():
    database.run_migrations()
    with database.session_scope() as db:
        return settings_service.load(db)


async def _scrape(urls: list[str], use_browser: bool) -> list[dict]:
    settings = _load_settings()
    fetcher = build_fetcher(settings)
    renderer = BrowserRenderer(user_agent=get_config().user_agent) if use_browser and settings.use_browser else None
    output = []
    try:
        for url in urls:
            candidate, reason = candidate_from_url(url, set(settings.excluded_domains))
            if candidate is None:
                output.append({"url": url, "error": reason})
                continue
            output.append(_record(candidate.url, await process_site(candidate.url, fetcher, settings, renderer=renderer)))
    finally:
        await fetcher.aclose()
        if renderer is not None:
            await renderer.aclose()
    return output


def _crawl(path: str, save: bool) -> list[dict]:
    from app.scrapy_crawler import crawl

    settings = _load_settings()
    urls = extract_urls(Path(path).read_text(encoding="utf-8", errors="ignore"), allow_bare_domains=True)
    results = crawl(urls, settings)
    if save and results:
        with database.session_scope() as db:
            job = SearchJob(
                name=f"Scrapy crawl of {len(results)} sites",
                source="import",
                status=JobStatus.COMPLETED,
                criteria={"force": True, "url_count": len(results)},
                queries=[],
                discovery_done=True,
                started_at=database.utcnow(),
                finished_at=database.utcnow(),
            )
            db.add(job)
            db.flush()
            for key, result in results:
                site = Site(job_id=job.id, url=result.scrape.root_url, site_key=key, attempts=1)
                db.add(site)
                db.flush()
                save_result(db, job, site, result)
    return [_record(result.scrape.root_url, result) for _key, result in results]


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    scrape = commands.add_parser("scrape", help="Scrape one or more sites and print the extracted data")
    scrape.add_argument("urls", nargs="+")
    scrape.add_argument("--no-browser", action="store_true", help="Never use Playwright rendering")
    crawl = commands.add_parser("crawl", help="Bulk-crawl a file of URLs with Scrapy")
    crawl.add_argument("file", help="Text file containing URLs")
    crawl.add_argument("--save", action="store_true", help="Store results in the database")
    crawl.add_argument("-o", "--output", help="Write JSON results to this file instead of stdout")
    args = parser.parse_args()

    if args.command == "scrape":
        output = asyncio.run(_scrape(args.urls, not args.no_browser))
    else:
        output = _crawl(args.file, args.save)
    text = json.dumps(output, indent=2, ensure_ascii=False, default=str)
    if getattr(args, "output", None):
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Wrote {len(output)} results to {args.output}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
