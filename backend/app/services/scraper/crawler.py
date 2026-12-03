"""Crawls the handful of pages on a site that matter for a portfolio."""
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.services.scraper.browser import BrowserRenderer
from app.services.scraper.fetcher import Fetcher
from app.services.url_utils import normalize_url, same_site

# Page kinds in crawl priority order, with the words that identify their links.
PAGE_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("about", re.compile(r"\b(about|about-me|aboutme|bio|who-i-am|me)\b", re.I)),
    ("projects", re.compile(r"\b(projects?|work|works|portfolio|case-studies|showcase|creations)\b", re.I)),
    ("experience", re.compile(r"\b(experience|career|background|journey|timeline)\b", re.I)),
    ("resume", re.compile(r"\b(resume|résumé|cv|curriculum)\b", re.I)),
    ("skills", re.compile(r"\b(skills?|stack|tech|technologies|toolbox|uses)\b", re.I)),
    ("contact", re.compile(r"\b(contact|contact-me|get-in-touch|hire-me|hire)\b", re.I)),
)
_NON_HTML = re.compile(
    r"\.(pdf|docx?|pptx?|xlsx?|zip|rar|gz|png|jpe?g|gif|svg|webp|ico|mp4|mp3|webm|css|js|json|xml|txt)$", re.I
)
_APP_ROOT = re.compile(r"""<div[^>]+id=["'](root|app|__next|__nuxt|___gatsby|svelte)["'][^>]*>\s*</div>""", re.I)


@dataclass
class Page:
    url: str
    kind: str  # home | about | projects | experience | resume | skills | contact
    html: str


@dataclass
class SiteScrape:
    root_url: str
    pages: list[Page] = field(default_factory=list)
    error: str | None = None
    restricted: bool = False
    http_status: int | None = None
    rendered_with: str = "static"
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.pages)


def visible_text_length(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    return len(soup.get_text(" ", strip=True))


def needs_javascript(html: str) -> bool:
    """Heuristic: the server sent an (almost) empty shell that a script fills in."""
    if "<script" not in html.lower():
        return False
    length = visible_text_length(html)
    return length < 200 or (length < 600 and bool(_APP_ROOT.search(html)))


def classify_link(href: str, text: str) -> str | None:
    path = urlsplit(href).path.lower().rstrip("/")
    last_segment = path.rsplit("/", 1)[-1]
    label = " ".join(text.lower().split())
    for kind, pattern in PAGE_KINDS:
        if pattern.search(last_segment) or (label and len(label) <= 30 and pattern.search(label)):
            return kind
    return None


def select_links(html: str, base_url: str, root_url: str, limit: int) -> list[tuple[str, str]]:
    """Pick at most one internal link per page kind, best candidates first."""
    soup = BeautifulSoup(html, "lxml")
    base_tag = soup.find("base", href=True)
    base = urljoin(base_url, base_tag["href"]) if base_tag else base_url
    home = normalize_url(base_url)
    best: dict[str, tuple[int, str]] = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = normalize_url(urljoin(base, href))
        if not url or url == home or _NON_HTML.search(urlsplit(url).path) or not same_site(url, root_url):
            continue
        kind = classify_link(url, anchor.get_text(" ", strip=True))
        if not kind:
            continue
        depth = urlsplit(url).path.count("/") + (5 if urlsplit(url).query else 0)
        if kind not in best or depth < best[kind][0]:
            best[kind] = (depth, url)
    ordered = [(kind, best[kind][1]) for kind, _ in PAGE_KINDS if kind in best]
    seen: set[str] = set()
    unique = []
    for kind, url in ordered:
        if url not in seen:
            seen.add(url)
            unique.append((kind, url))
    return unique[: max(0, limit)]


async def scrape_site(
    root_url: str,
    fetcher: Fetcher,
    *,
    renderer: BrowserRenderer | None = None,
    max_pages: int = 6,
) -> SiteScrape:
    """Fetch the home page and the most relevant sub-pages of a site."""
    result = SiteScrape(root_url=root_url)
    home = await fetcher.fetch(root_url)
    result.http_status = home.status
    if not home.ok:
        result.error = home.error
        result.restricted = home.restricted
        return result

    home_html = home.html or ""
    use_browser = False
    if needs_javascript(home_html):
        if renderer is None:
            result.notes.append("Site appears to need JavaScript; browser rendering is disabled.")
        else:
            rendered = await renderer.render(home.url)
            if rendered and visible_text_length(rendered) > visible_text_length(home_html):
                home_html = rendered
                use_browser = True
                result.rendered_with = "browser"
            elif renderer.unavailable_reason:
                result.notes.append(renderer.unavailable_reason)
    result.pages.append(Page(url=home.url, kind="home", html=home_html))

    for kind, url in select_links(home_html, home.url, root_url, max_pages - 1):
        page = await fetcher.fetch(url)
        if not page.ok:
            if page.restricted:
                result.notes.append(f"Skipped {url}: {page.error}")
            continue
        html = page.html or ""
        if use_browser and renderer is not None and needs_javascript(html):
            html = await renderer.render(page.url) or html
        result.pages.append(Page(url=page.url, kind=kind, html=html))
    return result
