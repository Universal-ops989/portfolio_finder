"""End-to-end processing of one website: crawl -> extract -> (AI refine) -> classify."""
from dataclasses import dataclass, field

from app.services import llm
from app.services.classifier import Classification, classify, score_label
from app.services.criteria import SearchCriteria
from app.services.extractor import Extracted, extract
from app.services.scraper.browser import BrowserRenderer
from app.services.scraper.crawler import SiteScrape, scrape_site
from app.services.scraper.fetcher import Fetcher
from app.services.settings_service import RuntimeSettings


@dataclass
class SiteResult:
    scrape: SiteScrape
    data: Extracted | None = None
    classification: Classification | None = None
    extraction_method: str = "rules"
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.data is not None and self.classification is not None


def build_fetcher(settings: RuntimeSettings, **overrides) -> Fetcher:
    return Fetcher(
        timeout=settings.request_timeout,
        retry_limit=settings.retry_limit,
        request_delay=settings.request_delay,
        max_concurrency=settings.max_concurrency,
        **overrides,
    )


async def process_site(
    url: str,
    fetcher: Fetcher,
    settings: RuntimeSettings,
    *,
    criteria: SearchCriteria | None = None,
    renderer: BrowserRenderer | None = None,
) -> SiteResult:
    scrape = await scrape_site(url, fetcher, renderer=renderer, max_pages=settings.max_pages_per_site)
    result = SiteResult(scrape=scrape, notes=list(scrape.notes))
    if not scrape.ok:
        return result

    data = extract(
        scrape.pages,
        url,
        titles=criteria.titles if criteria else None,
        skills=criteria.skills if criteria else None,
        collect_phone=settings.collect_phone,
    )
    ai = None
    if settings.ai_enabled and settings.anthropic_api_key:
        ai = await llm.refine(data, api_key=settings.anthropic_api_key, model=settings.ai_model)
        if ai.applied:
            result.extraction_method = "rules+ai"
        elif ai.error:
            result.notes.append(f"AI extraction skipped: {ai.error}")

    min_score = criteria.min_score if criteria and criteria.min_score is not None else settings.min_score
    classification = classify(data, criteria, min_score)
    if ai is not None and ai.applied and ai.is_personal_portfolio is False:
        classification.penalties.append({"points": 30, "reason": f"AI review: {ai.reason or 'not a personal portfolio'}"})
        classification.score = max(0, classification.score - 30)
        classification.label = score_label(classification.score)
        classification.is_portfolio = False
    result.data = data
    result.classification = classification
    return result
