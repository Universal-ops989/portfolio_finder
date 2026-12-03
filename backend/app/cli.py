"""Command-line helpers.

    python -m app.cli scrape https://example.dev [more urls...]

Scrapes the given sites with the current settings and prints the extracted
record and score as JSON, without touching the database queue.
"""
import argparse
import asyncio
import json
import sys
from dataclasses import asdict

from app import database
from app.config import get_config
from app.services import settings_service
from app.services.discovery import candidate_from_url
from app.services.pipeline import build_fetcher, process_site
from app.services.scraper.browser import BrowserRenderer

_SIGNAL_FIELDS = (
    "text", "has_intro", "has_about", "has_projects_section", "has_experience_section", "has_skills_section",
    "first_person", "company_voice", "template_markers", "commercial_markers", "mentions_portfolio", "name_in_domain",
)


async def _scrape(urls: list[str], use_browser: bool) -> list[dict]:
    database.run_migrations()
    with database.session_scope() as db:
        settings = settings_service.load(db)
    fetcher = build_fetcher(settings)
    renderer = BrowserRenderer(user_agent=get_config().user_agent) if use_browser and settings.use_browser else None
    output = []
    try:
        for url in urls:
            candidate, reason = candidate_from_url(url, set(settings.excluded_domains))
            if candidate is None:
                output.append({"url": url, "error": reason})
                continue
            result = await process_site(candidate.url, fetcher, settings, renderer=renderer)
            if not result.ok:
                output.append({"url": candidate.url, "error": result.scrape.error, "notes": result.notes})
                continue
            record = {k: v for k, v in asdict(result.data).items() if k not in _SIGNAL_FIELDS}
            record.update(
                match_score=result.classification.score,
                is_portfolio=result.classification.is_portfolio,
                score_breakdown=result.classification.breakdown(),
                rendered_with=result.scrape.rendered_with,
                notes=result.notes,
            )
            output.append(record)
    finally:
        await fetcher.aclose()
        if renderer is not None:
            await renderer.aclose()
    return output


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    scrape = commands.add_parser("scrape", help="Scrape one or more sites and print the extracted data")
    scrape.add_argument("urls", nargs="+")
    scrape.add_argument("--no-browser", action="store_true", help="Never use Playwright rendering")
    args = parser.parse_args()
    if args.command == "scrape":
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(asyncio.run(_scrape(args.urls, not args.no_browser)), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
