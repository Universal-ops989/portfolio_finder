"""Scrapy-based bulk crawler for offline batch runs.

The web application scrapes with its own asyncio engine; this module offers the
same extraction and scoring on top of Scrapy for large URL lists run from the
command line (`python -m app.cli crawl urls.txt --save`). It obeys robots.txt
and uses Scrapy's auto-throttling.
"""
from dataclasses import dataclass, field

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.http import TextResponse

from app.config import get_config
from app.services.classifier import classify
from app.services.discovery import candidate_from_url
from app.services.extractor import extract
from app.services.pipeline import SiteResult
from app.services.scraper.crawler import Page, SiteScrape, select_links
from app.services.settings_service import RuntimeSettings


@dataclass
class _SiteState:
    root_url: str
    site_key: str
    pages: list[Page] = field(default_factory=list)
    pending: int = 0
    done: bool = False


class PortfolioSpider(scrapy.Spider):
    name = "portfolios"

    def __init__(self, urls: list[str], settings_snapshot: RuntimeSettings, results: list, **kwargs):
        super().__init__(**kwargs)
        self.urls = urls
        self.snapshot = settings_snapshot
        self.results = results  # list of (site_key, SiteResult)

    def _requests(self):
        seen: set[str] = set()
        for url in self.urls:
            candidate, _reason = candidate_from_url(url, set(self.snapshot.excluded_domains))
            if candidate is None or candidate.site_key in seen:
                continue
            seen.add(candidate.site_key)
            state = _SiteState(root_url=candidate.url, site_key=candidate.site_key)
            yield scrapy.Request(candidate.url, callback=self.parse_home, errback=self.home_failed, meta={"state": state})

    async def start(self):  # Scrapy >= 2.13
        for request in self._requests():
            yield request

    def start_requests(self):  # older Scrapy
        yield from self._requests()

    def parse_home(self, response):
        state: _SiteState = response.meta["state"]
        if not isinstance(response, TextResponse):
            self._record_failure(state, "Not an HTML page", response.status)
            return
        state.pages.append(Page(url=response.url, kind="home", html=response.text))
        links = select_links(response.text, response.url, state.root_url, self.snapshot.max_pages_per_site - 1)
        state.pending = len(links)
        if not links:
            self._finish(state)
            return
        for kind, url in links:
            yield scrapy.Request(
                url, callback=self.parse_page, errback=self.page_failed, meta={"state": state, "kind": kind}
            )

    def parse_page(self, response):
        state: _SiteState = response.meta["state"]
        if isinstance(response, TextResponse):
            state.pages.append(Page(url=response.url, kind=response.meta["kind"], html=response.text))
        self._page_done(state)

    def page_failed(self, failure):
        self._page_done(failure.request.meta["state"])

    def home_failed(self, failure):
        response = getattr(failure.value, "response", None)
        reason = f"HTTP {response.status}" if response is not None else failure.type.__name__
        self._record_failure(failure.request.meta["state"], reason, getattr(response, "status", None))

    def _page_done(self, state: _SiteState) -> None:
        state.pending -= 1
        if state.pending <= 0:
            self._finish(state)

    def _record_failure(self, state: _SiteState, reason: str, status: int | None) -> None:
        if state.done:
            return
        state.done = True
        scrape = SiteScrape(root_url=state.root_url, error=reason, http_status=status)
        self.results.append((state.site_key, SiteResult(scrape=scrape)))

    def _finish(self, state: _SiteState) -> None:
        if state.done:
            return
        state.done = True
        data = extract(state.pages, state.root_url, collect_phone=self.snapshot.collect_phone)
        classification = classify(data, None, self.snapshot.min_score)
        scrape = SiteScrape(root_url=state.root_url, pages=state.pages, http_status=200)
        self.results.append((state.site_key, SiteResult(scrape=scrape, data=data, classification=classification)))


def crawl(urls: list[str], settings: RuntimeSettings) -> list[tuple[str, SiteResult]]:
    """Blocking crawl of `urls`. Returns one result per distinct website."""
    results: list[tuple[str, SiteResult]] = []
    process = CrawlerProcess(
        settings={
            "USER_AGENT": get_config().user_agent,
            "ROBOTSTXT_OBEY": True,
            "CONCURRENT_REQUESTS": max(1, settings.max_concurrency * 2),
            "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
            "DOWNLOAD_DELAY": settings.request_delay,
            "DOWNLOAD_TIMEOUT": settings.request_timeout,
            "DOWNLOAD_MAXSIZE": 3_000_000,
            "RETRY_TIMES": settings.retry_limit,
            "AUTOTHROTTLE_ENABLED": True,
            "REDIRECT_MAX_TIMES": 5,
            "COOKIES_ENABLED": False,
            "TELNETCONSOLE_ENABLED": False,
            "MEMUSAGE_ENABLED": False,
            "LOG_LEVEL": "WARNING",
        }
    )
    process.crawl(PortfolioSpider, urls=urls, settings_snapshot=settings, results=results)
    process.start()
    return results
