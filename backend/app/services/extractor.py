"""Rule-based extraction of professional information from scraped pages.

Every value comes from text or links actually present on the site. Fields that
cannot be found stay None / empty - nothing is guessed. A phone number is only
taken when the owner published it for contact (a tel: link or a labelled
number), and only when that option is enabled. Street addresses are never
collected.
"""
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from app.services import geo
from app.services.lexicon import (
    AMBIGUOUS_PATTERNS,
    NAME_PARTICLES,
    NON_NAME_WORDS,
    ROLE_PATTERN,
    SECTION_KINDS,
    SKILL_PATTERNS,
)
from app.services.scraper.crawler import Page
from app.services.url_utils import normalize_url

HEADINGS = ("h1", "h2", "h3", "h4", "h5")
_BLOCKS = {"p", "li", "div", "td", "th", "dd", "dt", "blockquote", "figcaption", "section", "article", *HEADINGS}
_SKIP_PARENTS = {"script", "style", "noscript", "template", "svg", "head", "title"}

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")
_JUNK_EMAIL_DOMAINS = (
    "example.com", "example.org", "domain.com", "email.com", "yourdomain.com", "sentry.io", "wixpress.com",
    "sentry-next.wixpress.com", "godaddy.com", "mysite.com", "yoursite.com", "test.com", "company.com",
)
_JUNK_EMAIL_LOCALS = {"you", "your", "name", "yourname", "youremail", "email", "user", "username", "noreply", "no-reply"}
_ASSET_SUFFIX = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js)$", re.I)

_GITHUB = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))(?:[/?#]|$)", re.I)
_GITHUB_RESERVED = {
    "features", "sponsors", "topics", "orgs", "about", "login", "join", "marketplace", "apps", "site",
    "pricing", "collections", "explore", "settings", "notifications", "search", "trending", "enterprise",
    "readme", "security", "contact", "customer-stories", "team", "signup", "new", "issues", "pulls",
}
_LINKEDIN = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:in|pub)/([^/?#\s]+)", re.I)
_RESUME_WORD = re.compile(r"(?<![a-z])(resume|résumé|cv|curriculum[ -]vitae)(?![a-z])", re.I)

_NAME_TOKEN = re.compile(r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’.-]*")
_NAME_SEQ = r"[A-ZÀ-ÖØ-Þ][\w'’.-]*(?:\s+(?:[A-ZÀ-ÖØ-Þ][\w'’.-]*|de|del|van|von|da|di|bin|al|la|le)){0,3}"
_INTRO_NAME = re.compile(rf"(?:\bI[’']m|\bI am|\b[Mm]y name is|\b[Tt]his is)\s+({_NAME_SEQ})")
_NOT_A_NAME_AFTER_INTRO = {
    "currently", "passionate", "working", "looking", "available", "glad", "happy", "excited", "here",
    "always", "also", "based", "from", "really", "just", "still", "open", "interested", "proud", "now",
}
_POSSESSIVE_TITLE = re.compile(r"^(.{3,40}?)[’']s\s+(portfolio|website|site|blog|home\s?page|personal|corner|space)\b", re.I)
_TITLE_SEPARATORS = re.compile(r"\s+[|–—·•:~/-]\s+|\s*[|–—·•]\s*|\s+-\s*|:\s+")

_FIRST_PERSON = re.compile(r"\b(I|I[’']m|I[’']ve|my|me|myself)\b")
_INTRO_PHRASE = re.compile(
    r"\b(I[’']m|I am|my name is|about me|I build|I design|I create|I develop|I work|I love|I enjoy|"
    r"I specialize|I[’']ve been|my work|my projects|my portfolio|my resume)\b",
    re.I,
)
_COMPANY_VOICE = re.compile(
    r"\b(we are|we're|we help|we build|we offer|we provide|our team|our clients|our services|our customers|"
    r"our mission|our company|our products?)\b",
    re.I,
)
_TEMPLATE_MARKERS = re.compile(
    r"(lorem ipsum|your name here|\[your name\]|replace this text|buy (this|the) (template|theme)|"
    r"download (this|the) (template|theme)|free (portfolio|html|bootstrap) template|"
    r"premium (template|theme)|this is a demo|demo (site|content) for|template preview|"
    r"edit this (page|section) in|john doe)",
    re.I,
)
_COMMERCIAL_MARKERS = re.compile(
    r"(request a quote|add to cart|free trial|book a demo|start (your )?free|pricing plans|"
    r"sign up (for|now|today)|apply now|job openings|open positions|we(’|'| a)re hiring|"
    r"browse jobs|post a job|subscribe to our newsletter|shopping cart|our pricing)",
    re.I,
)

_YEARS = re.compile(
    r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?)\.?(?:\s+of)?(?:\s+(?:professional|industry|hands[- ]on|work|working|"
    r"relevant|commercial|software|development|engineering|design|combined|total|overall))*\s+experience\b|"
    r"\b(?:over|more than|nearly|almost|around|about)\s+(\d{1,2})\s+years\b|"
    r"\bexperience\s+(?:of\s+)?(\d{1,2})\s*\+?\s*years\b",
    re.I,
)
_DEGREE = re.compile(
    r"\b(B\.?\s?Sc?\.?|B\.?A\.?|B\.?Tech|B\.?E\.?|B\.?Eng|M\.?\s?Sc?\.?|M\.?A\.?|M\.?Tech|M\.?Eng|MBA|Ph\.?D|"
    r"Bachelor(?:'s|s)?|Master(?:'s|s)?|Doctorate|Diploma|Associate(?:'s)? Degree|Degree in|Bootcamp|"
    r"University|College|Institute of|School of|Academy|Polytechnic|Universit[àéy]|Universidad|Hochschule)\b",
    re.I,
)
_DATED = re.compile(r"\b(19[89]\d|20[0-4]\d)\b|\bpresent\b", re.I)
_LOCATION_SEQ = r"(?:the\s+)?([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’-]+(?:(?:,\s*|\s+)[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’-]+){0,4})"
_LOCATION_STRONG = re.compile(
    rf"(?:\b(?:based|located|living|residing|headquartered)\s+(?:in|out of)|\b(?:live|lives|reside|work)\s+in|"
    rf"\bcurrently\s+in|📍|\bLocation\s*:)\s*{_LOCATION_SEQ}"
)
# "from <place>" is only trusted right after a self-description ("I'm a developer from Lisbon, Portugal").
_LOCATION_WEAK = re.compile(
    rf"\b(?:I[’']m|I am|I come|I hail|developer|engineer|designer|programmer|scientist|student)\b"
    rf"[^.!?\n]{{0,60}}?\bfrom\s+{_LOCATION_SEQ}"
)
_NAV_WORDS = {
    "home", "about", "about me", "contact", "blog", "github", "linkedin", "twitter", "resume", "cv", "view all",
    "see more", "read more", "learn more", "live demo", "live", "demo", "source", "source code", "code",
    "view project", "view", "visit", "website", "more", "back", "next", "previous", "all", "menu", "skip to content",
    "projects", "work", "email", "instagram", "youtube", "facebook", "view code", "live site", "case study",
}
_ROLE_ACRONYMS = {"ui/ux": "UI/UX", "ux/ui": "UX/UI", "ui": "UI", "ux": "UX", "qa": "QA", "ai": "AI", "ml": "ML",
                  "ios": "iOS", "devops": "DevOps", "bi": "BI", "3d": "3D", "php": "PHP", ".net": ".NET",
                  "javascript": "JavaScript", "typescript": "TypeScript", "wordpress": "WordPress",
                  "sr": "Sr", "sr.": "Sr.", "jr": "Jr", "jr.": "Jr.", "node.js": "Node.js", "nodejs": "Node.js"}


@dataclass
class Extracted:
    portfolio_url: str
    full_name: str | None = None
    professional_title: str | None = None
    matched_role: str | None = None
    country: str | None = None
    location: str | None = None
    skills: list[str] = field(default_factory=list)
    experience: str | None = None
    years_experience: int | None = None
    github: str | None = None
    linkedin: str | None = None
    contact_page: str | None = None
    business_email: str | None = None
    business_phone: str | None = None
    resume_url: str | None = None
    education: list[str] = field(default_factory=list)
    projects: list[dict] = field(default_factory=list)
    source_url: str | None = None
    sources: dict[str, str] = field(default_factory=dict)
    pages_scraped: list[dict] = field(default_factory=list)
    # Signals for the classifier (not persisted as fields).
    has_intro: bool = False
    has_about: bool = False
    has_projects_section: bool = False
    has_experience_section: bool = False
    has_skills_section: bool = False
    first_person: int = 0
    company_voice: int = 0
    template_markers: list[str] = field(default_factory=list)
    commercial_markers: list[str] = field(default_factory=list)
    mentions_portfolio: bool = False
    name_in_domain: bool = False
    text: str = ""

    def set(self, name: str, value, source: str) -> None:
        setattr(self, name, value)
        self.sources[name] = source


@dataclass
class _Section:
    kind: str
    title: str
    lines: list[str] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)  # sub-headed entries: name / description / url
    anchors: list[tuple[str, str]] = field(default_factory=list)  # (text, absolute url)

    @property
    def text(self) -> str:
        return " ".join(self.lines)


@dataclass
class _Doc:
    url: str
    kind: str
    soup: BeautifulSoup
    title: str
    description: str
    text: str
    headings: list[str]
    sections: list[_Section]
    links: list[tuple[str, str]]  # (text, absolute url) for every anchor


def _squash(value: str) -> str:
    return " ".join(value.split())


def _section_kind(title: str) -> str | None:
    title = title.replace("-", " ").replace("_", " ")
    for kind, pattern in SECTION_KINDS:
        if pattern.search(title):
            return kind
    return None


def _is_visible(node: NavigableString) -> bool:
    parent = node.parent
    return parent is not None and parent.name not in _SKIP_PARENTS


def _block_of(node: NavigableString) -> Tag | None:
    for parent in node.parents:
        if parent.name in _BLOCKS:
            return parent
    return None


def _collect(elements, base_url: str, kind: str, title: str, stop_level: int, skip: Tag | None) -> _Section:
    """Walk document order from a heading, gathering lines, sub-headed items and anchors."""
    section = _Section(kind=kind, title=title)
    current_block: Tag | None = None
    item: dict | None = None
    budget = 6000
    for element in elements:
        if isinstance(element, Tag):
            if element.name in HEADINGS and element is not skip:
                level = int(element.name[1])
                if stop_level and level <= stop_level:
                    break
                name = _squash(element.get_text(" ", strip=True))
                if 2 <= len(name) <= 90:
                    item = {"name": name, "description": "", "url": None}
                    link = element.find("a", href=True) or element.find_parent("a", href=True)
                    if link:
                        item["url"] = normalize_url(urljoin(base_url, link["href"]))
                    section.items.append(item)
                continue
            if element.name == "a" and element.get("href"):
                href = element["href"].strip()
                if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    url = normalize_url(urljoin(base_url, href))
                    if url:
                        section.anchors.append((_squash(element.get_text(" ", strip=True)), url))
                        if item is not None and not item["url"]:
                            item["url"] = url
            continue
        if not isinstance(element, NavigableString) or not _is_visible(element):
            continue
        if skip is not None and skip in element.parents:
            continue
        chunk = _squash(str(element))
        if not chunk:
            continue
        budget -= len(chunk)
        if budget < 0:
            break
        block = _block_of(element)
        heading_parent = next((p for p in element.parents if p.name in HEADINGS), None)
        if heading_parent is not None:
            continue  # already captured as an item name
        if block is not None and block is current_block and section.lines:
            section.lines[-1] = f"{section.lines[-1]} {chunk}"
        else:
            section.lines.append(chunk)
            current_block = block
        if item is not None and len(item["description"]) < 320:
            item["description"] = _squash(f"{item['description']} {chunk}")[:320]
    return section


def _parse(page: Page) -> _Doc:
    soup = BeautifulSoup(page.html, "lxml")
    title = _squash(soup.title.get_text(" ", strip=True)) if soup.title else ""
    description = ""
    for attrs in ({"name": "description"}, {"property": "og:description"}):
        meta = soup.find("meta", attrs=attrs)
        if meta and meta.get("content"):
            description = _squash(meta["content"])
            break
    links = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")) or not href:
            continue
        url = normalize_url(urljoin(page.url, href))
        if url:
            links.append((_squash(anchor.get_text(" ", strip=True)), url))

    body = soup.body or soup
    text = _squash(" ".join(str(s) for s in body.find_all(string=True) if _is_visible(s)))[:60_000]
    headings = [_squash(h.get_text(" ", strip=True)) for h in body.find_all(HEADINGS)]

    sections: list[_Section] = []
    for heading in body.find_all(HEADINGS):
        heading_title = _squash(heading.get_text(" ", strip=True))
        if not heading_title or len(heading_title) > 70:
            continue
        kind = _section_kind(heading_title)
        if kind:
            sections.append(
                _collect(heading.next_elements, page.url, kind, heading_title, int(heading.name[1]), heading)
            )
    found = {s.kind for s in sections}
    for element in body.find_all(["section", "div", "article", "main", "footer"], id=True):
        kind = _section_kind(str(element.get("id", "")))
        if kind and kind not in found:
            found.add(kind)
            sections.append(_collect(element.descendants, page.url, kind, str(element["id"]), 0, None))
    return _Doc(page.url, page.kind, soup, title, description, text, headings, sections, links)


# -- individual fields --------------------------------------------------------


def _json_ld_person(doc: _Doc) -> dict | None:
    for script in doc.soup.find_all("script", type=re.compile("ld\\+json", re.I)):
        try:
            data = json.loads(script.string or script.get_text() or "")
        except (ValueError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                types = node.get("@type")
                types = types if isinstance(types, list) else [types]
                if "Person" in types:
                    return node
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
    return None


def looks_like_name(value: str) -> str | None:
    """Return the cleaned value when it plausibly is a person's full name."""
    value = _squash(value).strip(" -–—|·•,.:;!\"'()")
    if not value or len(value) > 40 or any(ch.isdigit() for ch in value) or "@" in value:
        return None
    if value.isupper() or value.islower():
        value = " ".join(t if t.lower() in NAME_PARTICLES else t.capitalize() for t in value.split())
    tokens = value.split()
    # "Rahul Kumar INTRODUCTION": a trailing all-caps word is a heading that ran into the name.
    while len(tokens) > 2 and tokens[-1].isupper() and len(tokens[-1]) > 3:
        tokens.pop()
    value = " ".join(tokens)
    if not 2 <= len(tokens) <= 4:
        return None
    for token in tokens:
        bare = token.strip(".,")
        if bare.lower() in NAME_PARTICLES:
            continue
        if bare.lower() in NON_NAME_WORDS or not _NAME_TOKEN.fullmatch(bare) or len(bare) < 2 and not token.endswith("."):
            return None
    # Product and technology names ("Tailwind CSS", "Spring Boot") are not people.
    if any(pattern.fullmatch(token.strip(".,")) for token in tokens for _, pattern in SKILL_PATTERNS):
        return None
    return value


def _domain_label(url: str) -> str:
    host = urlsplit(url).netloc.removeprefix("www.")
    return re.sub(r"[^a-z]", "", host.split(".")[0].lower())


def _name_matches_domain(name: str, url: str) -> bool:
    label = _domain_label(url)
    tokens = [re.sub(r"[^a-z]", "", t.lower()) for t in name.split()]
    return any(len(t) >= 3 and t in label for t in tokens)


def _extract_name(home: _Doc, docs: list[_Doc], person: dict | None, out: Extracted) -> None:
    candidates: list[tuple[int, str, str]] = []  # (score, name, source url)

    def add(score: int, raw: str | None, source: str, *, allow_single: bool = False) -> None:
        if not raw:
            return
        name = looks_like_name(raw)
        if not name and allow_single:
            token = _squash(raw).split()[0] if _squash(raw) else ""
            lowered = token.lower()
            # "I'm Doing ..." / "I'm Building ..." are verbs, not first names.
            if (
                _NAME_TOKEN.fullmatch(token)
                and lowered not in NON_NAME_WORDS | _NOT_A_NAME_AFTER_INTRO
                and len(token) > 2
                and not lowered.endswith("ing")
            ):
                name, score = token, score - 50
        if name:
            if _name_matches_domain(name, out.portfolio_url):
                score += 25
            candidates.append((score, name, source))

    if person and isinstance(person.get("name"), str):
        add(100, person["name"], home.url)
    for doc in docs:
        if doc.kind not in ("home", "about"):
            continue
        for match in _INTRO_NAME.finditer(doc.text[:6000]):
            tokens = []
            for token in match.group(1).split():
                if token in ("I", "I'm", "I’m", "My"):
                    break
                # A full stop ends the sentence unless it follows an initial ("Josh W. Comeau").
                sentence_end = token.endswith(".") and len(token) > 2
                tokens.append(token.rstrip(".") if sentence_end else token)
                if sentence_end:
                    break
            while tokens and tokens[-1].lower().strip(".,") in NON_NAME_WORDS | _NOT_A_NAME_AFTER_INTRO:
                tokens.pop()
            if tokens and tokens[0].lower() not in _NOT_A_NAME_AFTER_INTRO:
                add(80, " ".join(tokens), doc.url, allow_single=True)
    possessive = _POSSESSIVE_TITLE.match(home.title)
    if possessive:
        add(62, possessive.group(1), home.url)
    for segment in _TITLE_SEPARATORS.split(home.title):
        add(60, segment, home.url)
    og_title = home.soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        for segment in _TITLE_SEPARATORS.split(og_title["content"]):
            add(58, segment, home.url)
    for heading in home.soup.find_all("h1")[:3]:
        add(55, heading.get_text(" ", strip=True), home.url)
    author = home.soup.find("meta", attrs={"name": "author"})
    if author and author.get("content"):
        add(50, author["content"], home.url)
    site_name = home.soup.find("meta", attrs={"property": "og:site_name"})
    if site_name and site_name.get("content"):
        add(40, site_name["content"], home.url)

    if candidates:
        score, name, source = max(candidates, key=lambda c: c[0])
        out.set("full_name", name, source)
        out.name_in_domain = _name_matches_domain(name, out.portfolio_url)


def prettify_role(raw: str) -> str:
    words = []
    for word in _squash(raw).replace(" / ", "/").split():
        lowered = word.lower()
        if lowered in _ROLE_ACRONYMS:
            words.append(_ROLE_ACRONYMS[lowered])
        elif word.islower() or word.isupper():
            words.append("-".join(part.capitalize() for part in word.split("-")))
        else:
            words.append(word)
    return " ".join(words)


def _normalize_role(value: str) -> str:
    value = re.sub(r"[-/_]", " ", value.lower())
    value = re.sub(r"\bfullstack\b", "full stack", value)
    value = re.sub(r"\bfrontend\b", "front end", value)
    value = re.sub(r"\bbackend\b", "back end", value)
    return _squash(value)


def _extract_title(home: _Doc, docs: list[_Doc], person: dict | None, titles: list[str], out: Extracted) -> None:
    about = next((d for d in docs if d.kind == "about"), None)
    zones: list[tuple[str, str]] = []
    if person and isinstance(person.get("jobTitle"), str):
        zones.append((person["jobTitle"], home.url))
    zones += [(home.title, home.url), (home.description, home.url)]
    zones += [(h, home.url) for h in home.headings[:10]]
    zones.append((home.text[:900], home.url))
    if about:
        zones.append((about.text[:1200], about.url))
    zones.append((home.text[900:4000], home.url))

    for text, source in zones:
        match = ROLE_PATTERN.search(text or "")
        if match:
            out.set("professional_title", prettify_role(match.group(0)), source)
            break

    if titles:
        haystack = _normalize_role(" ".join(text for text, _ in zones))
        own = set(_normalize_role(out.professional_title or "").split())
        for wanted in titles:
            normalized = _normalize_role(wanted)
            if normalized and (normalized in haystack or (own and set(normalized.split()) <= own)):
                out.matched_role = wanted
                break


def _extract_skills(docs: list[_Doc], wanted: list[str], out: Extracted) -> None:
    counts: Counter[str] = Counter()
    for doc in docs:
        text = doc.text
        for name, pattern in SKILL_PATTERNS:
            hits = len(pattern.findall(text))
            if hits:
                counts[name] += hits
        skills_text = " ".join(s.text for s in doc.sections if s.kind == "skills")
        if doc.kind == "skills":
            skills_text += " " + text
        if skills_text:
            for name, pattern in SKILL_PATTERNS:
                if pattern.search(skills_text):
                    counts[name] += 3
            for name, pattern in AMBIGUOUS_PATTERNS:
                if pattern.search(skills_text):
                    counts[name] += 3
        for skill in wanted:
            if skill in counts or any(skill.lower() == known.lower() for known in counts):
                continue
            custom = re.compile(rf"(?<![\w+#.-]){re.escape(skill)}(?![\w+#-])", re.I)
            hits = len(custom.findall(text))
            if hits and len(skill) > 2:
                counts[skill] += hits
    # "React Native" also matches "React"; "Java" must not be credited for "JavaScript" (handled by boundaries).
    if counts.get("React Native") and counts.get("React", 0) <= counts["React Native"]:
        counts.pop("React", None)
    out.skills = [name for name, _ in counts.most_common(40)]
    if out.skills:
        source = next((d.url for d in docs if any(s.kind == "skills" for s in d.sections)), docs[0].url)
        out.sources["skills"] = source


def _extract_location(docs: list[_Doc], person: dict | None, out: Extracted) -> None:
    if person and isinstance(person.get("address"), dict):
        address = person["address"]
        country = address.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        parts = [address.get("addressLocality"), address.get("addressRegion"), country]
        location = ", ".join(str(p) for p in parts if isinstance(p, str) and p.strip())
        if location:
            out.set("location", location, docs[0].url)
            resolved = geo.country_in_text(location) or (
                geo.canonical_country(country) if isinstance(country, str) else None
            )
            if resolved:
                out.set("country", resolved, docs[0].url)
            return
    for doc in docs:
        if doc.kind not in ("home", "about", "contact"):
            continue
        for match in _LOCATION_STRONG.finditer(doc.text):
            location = geo.trim_location(match.group(1))
            if len(location) < 3 or location.split()[0].lower() in NON_NAME_WORDS:
                continue
            out.set("location", location, doc.url)
            country = geo.country_in_text(location)
            if country:
                out.set("country", country, doc.url)
            return
    for doc in docs:
        if doc.kind not in ("home", "about", "contact"):
            continue
        for match in _LOCATION_WEAK.finditer(doc.text[:8000]):
            location = geo.trim_location(match.group(1))
            country = geo.country_in_text(location)
            # "from"/"in" are only trusted when the phrase resolves to a known country or region.
            if country and "," in location or country and geo.canonical_country(location):
                out.set("location", location, doc.url)
                out.set("country", country, doc.url)
                return


def _extract_links(home: _Doc, docs: list[_Doc], out: Extracted) -> None:
    github: Counter[str] = Counter()
    github_source: dict[str, str] = {}
    for doc in docs:
        for _, url in doc.links:
            match = _GITHUB.match(url)
            if match and match.group(1).lower() not in _GITHUB_RESERVED:
                user = match.group(1)
                is_profile = urlsplit(url).path.strip("/").lower() == user.lower()
                github[user] += 3 if is_profile else 1
                github_source.setdefault(user, doc.url)
            if not out.linkedin:
                linkedin = _LINKEDIN.match(url)
                if linkedin:
                    out.set("linkedin", f"https://www.linkedin.com/in/{linkedin.group(1).rstrip('/')}", doc.url)
    if github:
        user = github.most_common(1)[0][0]
        out.set("github", f"https://github.com/{user}", github_source[user])

    # Contact page: a dedicated page we fetched, else a contact section on the home page.
    contact = next((d for d in docs if d.kind == "contact"), None)
    if contact:
        out.set("contact_page", contact.url, contact.url)
    elif any(s.kind == "contact" for s in home.sections):
        anchor = home.soup.find(id=re.compile(r"contact", re.I))
        suffix = f"#{anchor['id']}" if anchor is not None and anchor.get("id") else ""
        out.set("contact_page", f"{home.url}{suffix}", home.url)

    # Resume: a link whose label or target says so; PDFs win.
    resumes: list[tuple[int, str, str]] = []
    for doc in docs:
        for text, url in doc.links:
            path = urlsplit(url).path
            if _RESUME_WORD.search(text) or _RESUME_WORD.search(path.replace("-", " ").replace("_", " ")):
                if _GITHUB.match(url) or "linkedin.com" in url:
                    continue
                resumes.append((0 if path.lower().endswith(".pdf") else 1, url, doc.url))
    if resumes:
        _, url, source = min(resumes, key=lambda r: r[0])
        out.set("resume_url", url, source)


def _valid_email(address: str) -> bool:
    address = address.lower()
    local, _, domain = address.partition("@")
    if not local or not domain or _ASSET_SUFFIX.search(address):
        return False
    if local in _JUNK_EMAIL_LOCALS or any(domain == d or domain.endswith("." + d) for d in _JUNK_EMAIL_DOMAINS):
        return False
    return not re.fullmatch(r"[0-9a-f]{16,}", local)


def _extract_email(docs: list[_Doc], out: Extracted) -> None:
    """Email the owner published for contact: mailto links first, then plain text on key pages."""
    site_domain = urlsplit(out.portfolio_url).netloc.removeprefix("www.")
    candidates: list[tuple[int, str, str]] = []
    for doc in docs:
        for anchor in doc.soup.find_all("a", href=re.compile(r"^mailto:", re.I)):
            address = anchor["href"][7:].split("?")[0].strip().lower()
            if _EMAIL.fullmatch(address) and _valid_email(address):
                rank = 0 if address.endswith("@" + site_domain) else 1
                candidates.append((rank, address, doc.url))
        if doc.kind in ("home", "about", "contact"):
            for address in _EMAIL.findall(doc.text):
                address = address.lower().rstrip(".")
                if _valid_email(address):
                    rank = 2 if address.endswith("@" + site_domain) else 3
                    candidates.append((rank, address, doc.url))
    if candidates:
        _, address, source = min(candidates, key=lambda c: c[0])
        out.set("business_email", address, source)


_PHONE_LABELLED = re.compile(
    r"(?:\b(?:phone|tel|telephone|mobile|cell|call(?: me)?(?: at| on)?|whatsapp)\b\.?\s*(?:number)?\s*[:\-–]?\s*|[☎📞📱]\s*)"
    r"(\+?\(?\d[\d\s().\-]{6,20}\d)",
    re.I,
)


def normalize_phone(raw: str) -> str | None:
    """Tidy a published phone number; None when it does not look like one."""
    raw = " ".join(raw.replace("\u00a0", " ").split()).strip(" .-")
    digits = re.sub(r"\D", "", raw)
    if not 8 <= len(digits) <= 15 or len(set(digits)) < 3:
        return None
    if re.fullmatch(r"(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}", raw):  # "2019 - 2023" is a date range
        return None
    cleaned = re.sub(r"[^\d+()\s.\-]", "", raw)
    return ("+" if cleaned.startswith("+") else "") + re.sub(r"\s+", " ", cleaned.lstrip("+")).strip()


def _extract_phone(docs: list[_Doc], out: Extracted) -> None:
    """Phone number the owner published for contact: tel: links first, then labelled numbers."""
    for doc in docs:
        if doc.kind not in ("home", "contact", "about"):
            continue
        for anchor in doc.soup.find_all("a", href=re.compile(r"^tel:", re.I)):
            phone = normalize_phone(unquote(anchor["href"][4:]))
            if phone:
                out.set("business_phone", phone, doc.url)
                return
    for doc in sorted(docs, key=lambda d: d.kind != "contact"):
        if doc.kind not in ("home", "contact", "about"):
            continue
        for match in _PHONE_LABELLED.finditer(doc.text):
            phone = normalize_phone(match.group(1))
            if phone:
                out.set("business_phone", phone, doc.url)
                return


def _extract_experience(docs: list[_Doc], out: Extracted) -> None:
    years: list[tuple[int, str]] = []
    for doc in docs:
        for match in _YEARS.finditer(doc.text):
            value = int(next(g for g in match.groups() if g))
            if 0 < value <= 50:
                years.append((value, doc.url))
                if not out.experience:
                    start = max(doc.text.rfind(".", 0, match.start()) + 1, match.start() - 160)
                    end = doc.text.find(".", match.end())
                    end = min(end + 1 if end != -1 else len(doc.text), match.end() + 200)
                    out.sources["experience"] = doc.url
                    out.experience = _squash(doc.text[start:end])
    if years:
        value, source = max(years, key=lambda y: y[0])
        out.set("years_experience", value, source)
    for doc in docs:
        # A real work history mentions dates; this keeps blog categories named "Career" out.
        section = next(
            (s for s in doc.sections if s.kind == "experience" and len(s.text) > 40 and _DATED.search(s.text)),
            None,
        )
        if section:
            out.has_experience_section = True
            summary = " · ".join(line for line in section.lines if len(line) > 2)[:900]
            out.set("experience", summary, doc.url)
            break
    if any(d.kind in ("experience", "resume") and _DATED.search(d.text) for d in docs):
        out.has_experience_section = True


def _extract_education(docs: list[_Doc], out: Extracted) -> None:
    entries: list[str] = []
    source = None
    for doc in docs:
        for section in (s for s in doc.sections if s.kind == "education"):
            names = [item["name"] for item in section.items]
            lines = [line for line in names + section.lines if 4 <= len(line) <= 220]
            picked = [line for line in lines if _DEGREE.search(line)]
            for line in picked:
                if line not in entries:
                    entries.append(line)
            source = source or doc.url
    if not entries:
        for doc in docs:
            if doc.kind not in ("home", "about", "resume", "experience"):
                continue
            for sentence in re.split(r"(?<=[.!?])\s+", doc.text[:20_000]):
                if 12 <= len(sentence) <= 220 and re.search(
                    r"\b(Bachelor|Master|Ph\.?D|B\.?Sc|M\.?Sc|B\.?Tech|MBA|degree in|graduated from|studied at|"
                    r"studying at|student at)\b",
                    sentence,
                    re.I,
                ):
                    entries.append(_squash(sentence))
                    source = source or doc.url
                    break
    if entries:
        out.set("education", entries[:6], source or docs[0].url)


def _extract_projects(docs: list[_Doc], out: Extracted) -> None:
    projects: list[dict] = []
    seen: set[str] = set()
    source = None

    def add(name: str, description: str = "", url: str | None = None, page: str = "") -> None:
        nonlocal source
        name = _squash(name)
        key = name.lower()
        if not (2 <= len(name) <= 90) or key in seen or key in _NAV_WORDS or _section_kind(name) and len(name) < 25:
            return
        if out.full_name and key == out.full_name.lower():
            return
        seen.add(key)
        source = source or page
        projects.append({"name": name, "description": description[:300] or None, "url": url})

    for doc in docs:
        for section in (s for s in doc.sections if s.kind == "projects"):
            out.has_projects_section = True
            if section.items:
                for item in section.items:
                    add(item["name"], item["description"], item["url"], doc.url)
            else:
                for text, url in section.anchors:
                    if 3 <= len(text) <= 70:
                        add(text, "", url, doc.url)
    project_page = next((d for d in docs if d.kind == "projects"), None)
    if project_page is not None:
        out.has_projects_section = True
        if len(projects) < 2:
            body = project_page.soup.body or project_page.soup
            whole = _collect(body.descendants, project_page.url, "projects", "", 0, None)
            for item in whole.items:
                add(item["name"], item["description"], item["url"], project_page.url)
    if projects:
        out.set("projects", projects[:15], source or docs[0].url)


# -- entry point --------------------------------------------------------------


def extract(
    pages: list[Page],
    root_url: str,
    *,
    titles: list[str] | None = None,
    skills: list[str] | None = None,
    collect_phone: bool = True,
) -> Extracted:
    """Build a structured record from the scraped pages of one site."""
    out = Extracted(portfolio_url=root_url)
    docs = [_parse(page) for page in pages]
    if not docs:
        return out
    home = docs[0]
    out.source_url = home.url
    out.pages_scraped = [{"url": d.url, "kind": d.kind} for d in docs]
    out.text = " ".join(d.text for d in docs)[:120_000]

    person = _json_ld_person(home)
    _extract_name(home, docs, person, out)
    _extract_title(home, docs, person, titles or [], out)
    _extract_skills(docs, skills or [], out)
    _extract_location(docs, person, out)
    _extract_links(home, docs, out)
    _extract_email(docs, out)
    if collect_phone:
        _extract_phone(docs, out)
    _extract_experience(docs, out)
    _extract_education(docs, out)
    _extract_projects(docs, out)

    kinds = {s.kind for d in docs for s in d.sections}
    out.has_about = "about" in kinds or any(d.kind == "about" for d in docs)
    out.has_skills_section = "skills" in kinds or any(d.kind == "skills" for d in docs)
    out.has_intro = bool(_INTRO_PHRASE.search(home.text[:5000]))
    out.first_person = len(_FIRST_PERSON.findall(out.text))
    out.company_voice = len(_COMPANY_VOICE.findall(out.text))
    # Placeholder content only counts on the home page: a blog post may legitimately mention "lorem ipsum".
    markers = Counter(m.group(0).lower() for m in _TEMPLATE_MARKERS.finditer(home.text))
    if markers.get("lorem ipsum", 0) < 2 and len(markers) == 1:
        markers.pop("lorem ipsum", None)
    if out.full_name and out.full_name.lower() != "john doe":
        markers.pop("john doe", None)
    out.template_markers = sorted(markers)
    out.commercial_markers = sorted({m.group(0).lower() for m in _COMMERCIAL_MARKERS.finditer(out.text)})
    out.mentions_portfolio = bool(re.search(r"\bportfolio\b", f"{home.title} {home.description} {home.text[:3000]}", re.I))
    return out
