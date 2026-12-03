"""URL discovery: turns raw search results into unique candidate websites.

Filters out result types that are never personal portfolios (job boards,
recruiters, template galleries, tutorials, directories, social networks) and
collapses every result to one entry per website.
"""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.services.criteria import SearchCriteria
from app.services.search.base import SearchResult
from app.services.url_utils import hosting_platform, normalize_url, site_key, site_root

BLOCKED_DOMAINS: frozenset[str] = frozenset(
    {
        # Job boards and recruitment
        "indeed.com", "glassdoor.com", "ziprecruiter.com", "monster.com", "dice.com", "wellfound.com",
        "angel.co", "simplyhired.com", "careerbuilder.com", "roberthalf.com", "hired.com", "toptal.com",
        "upwork.com", "fiverr.com", "freelancer.com", "turing.com", "arc.dev", "remoteok.com",
        "weworkremotely.com", "builtin.com", "lever.co", "greenhouse.io", "workable.com", "jobvite.com",
        "seek.com.au", "reed.co.uk", "naukri.com", "talent.com", "jooble.org", "levels.fyi", "otta.com",
        "ycombinator.com", "workatastartup.com", "randstad.com", "adecco.com", "hays.com", "guru.com",
        "peopleperhour.com", "flexjobs.com", "themuse.com", "salary.com", "payscale.com", "zippia.com",
        # Social networks and profile platforms (not personal websites)
        "linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
        "tiktok.com", "pinterest.com", "reddit.com", "quora.com", "threads.net", "mastodon.social",
        "github.com", "gitlab.com", "bitbucket.org", "stackoverflow.com", "stackexchange.com",
        "behance.net", "dribbble.com", "codepen.io", "kaggle.com", "about.me", "linktr.ee",
        "medium.com", "dev.to", "hashnode.com", "substack.com", "hackernoon.com", "polywork.com",
        "read.cv", "peerlist.io", "bento.me", "contra.com", "crunchbase.com", "zoominfo.com",
        "rocketreach.co", "signalhire.com", "apollo.io", "clutch.co", "goodfirms.co", "sortlist.com",
        # Tutorials, courses and reference sites
        "freecodecamp.org", "w3schools.com", "geeksforgeeks.org", "tutorialspoint.com", "udemy.com",
        "coursera.org", "codecademy.com", "edx.org", "pluralsight.com", "skillshare.com",
        "scrimba.com", "frontendmentor.io", "css-tricks.com", "smashingmagazine.com", "sitepoint.com",
        "digitalocean.com", "hubspot.com", "wikipedia.org", "wikihow.com", "theodinproject.com",
        "developer.mozilla.org", "khanacademy.org", "simplilearn.com", "springboard.com",
        # Template galleries, site builders and marketplaces
        "themeforest.net", "envato.com", "templatemonster.com", "html5up.net", "bootstrapmade.com",
        "colorlib.com", "wix.com", "squarespace.com", "webflow.com", "wordpress.com", "wordpress.org",
        "framer.com", "canva.com", "figma.com", "notion.so", "carrd.co", "hostinger.com", "godaddy.com",
        "creative-tim.com", "uideck.com", "templatemo.com", "tailwindui.com", "themewagon.com",
        "awwwards.com", "onepagelove.com", "bestfolios.com", "land-book.com", "producthunt.com",
        "vercel.com", "netlify.com", "pages.github.com", "google.com", "amazon.com", "apple.com",
        "microsoft.com", "npmjs.com", "pypi.org", "resume.io", "zety.com", "novoresume.com",
        "enhancv.com", "kickresume.com", "resumegenius.com", "myperfectresume.com",
    }
)

# Result titles that reveal the page is about portfolios rather than being one.
_BLOCKED_TITLE = re.compile(
    r"""\b(
        templates?|themes?|boilerplate|starter\s+kit|ui\s+kit|
        (best|top|awesome|inspiring|creative|stunning)\s+(\d+\s+)?[\w\s-]{0,40}?(portfolios|websites|examples)|
        \d+\s+(best\s+)?[\w\s-]{0,40}?(portfolios|portfolio\s+(websites|examples|ideas))|
        portfolio\s+(examples|ideas|inspiration|builder|maker|generator)|
        how\s+to\s+(build|create|make|write|design)\s+[\w\s-]{0,30}?(portfolio|resume)|
        jobs?\s+(in|at|board|openings|listings)|job\s+description|we(\s+are|'re)\s+hiring|careers?\s+at|
        salary|salaries|staffing|recruit(ing|ment|ers?)|hire\s+(top\s+)?[\w\s-]{0,30}?(developers|engineers|designers)|
        free\s+download|course|bootcamp|tutorial
    )\b""",
    re.I | re.X,
)
_DEMO_HOST = re.compile(r"(^|[-.])(demo|template|templates|theme|themes|example|sample|starter|preview)([-.]|$)", re.I)
_BLOCKED_PATH = re.compile(r"/(jobs?|careers?|templates?|themes?|pricing|courses?)(/|$)", re.I)


@dataclass(frozen=True)
class Candidate:
    """A website worth scraping."""

    url: str  # crawl entry point
    site_key: str
    title: str = ""
    snippet: str = ""
    platform: str | None = None


def _domain_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def is_blocked_domain(host: str, excluded: set[str] | frozenset[str] = frozenset()) -> bool:
    host = host.lower().removeprefix("www.")
    return any(_domain_matches(host, d) for d in BLOCKED_DOMAINS) or any(_domain_matches(host, d) for d in excluded)


def evaluate_result(
    result: SearchResult,
    criteria: SearchCriteria | None = None,
    excluded_domains: set[str] | None = None,
) -> tuple[Candidate | None, str | None]:
    """Return `(candidate, None)` or `(None, reason)` when the result is not worth scraping."""
    normalized = normalize_url(result.url)
    key = site_key(result.url) if normalized else None
    root = site_root(result.url) if normalized else None
    if not normalized or not key or not root:
        return None, "invalid URL"

    parts = urlsplit(normalized)
    host = parts.netloc.removeprefix("www.")
    excluded = set(excluded_domains or ())
    if criteria:
        excluded.update(criteria.excluded_domains)
    if is_blocked_domain(host, excluded):
        return None, "excluded domain"
    if host.endswith((".gov", ".mil")) or ".gov." in host:
        return None, "institutional domain"
    if criteria and criteria.website_domain and not host.endswith(criteria.website_domain.lstrip(".")):
        return None, "outside requested domain"

    platform = hosting_platform(host)
    if platform and _DEMO_HOST.search(host.removesuffix("." + platform)):
        return None, "demo or template site"
    if _BLOCKED_PATH.search(parts.path):
        return None, "non-portfolio page"

    text = f"{result.title} {result.snippet}"
    if result.title and _BLOCKED_TITLE.search(result.title):
        return None, "template, tutorial, listing or job page"
    if criteria:
        lowered = text.lower()
        for keyword in criteria.excluded_keywords:
            if keyword.lower() in lowered:
                return None, f"excluded keyword '{keyword}'"

    return Candidate(url=root, site_key=key, title=result.title, snippet=result.snippet, platform=platform), None


def candidate_from_url(url: str, excluded_domains: set[str] | None = None) -> tuple[Candidate | None, str | None]:
    """Candidate for a user-supplied URL (imports): only safety and exclusion checks apply."""
    normalized = normalize_url(url)
    key = site_key(url) if normalized else None
    root = site_root(url) if normalized else None
    if not normalized or not key or not root:
        return None, "invalid URL"
    host = urlsplit(normalized).netloc.removeprefix("www.")
    if is_blocked_domain(host, set(excluded_domains or ())):
        return None, "excluded domain"
    return Candidate(url=root, site_key=key, platform=hosting_platform(host)), None
