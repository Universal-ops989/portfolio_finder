"""Turns search criteria into a diverse, ordered list of search-engine queries."""
from collections.abc import Iterable, Iterator
from itertools import zip_longest

from app.services import geo
from app.services.criteria import SearchCriteria

MAX_QUERIES = 200

# Phrases that tend to appear on genuine personal portfolio sites.
PERSONAL_TEMPLATES = (
    '"{role}" "portfolio"',
    '"{role}" "about me"',
    '"{role}" "personal website"',
    '"{role}" "my projects" "resume"',
    '"{role}" "hi, i\'m"',
)
HOST_TEMPLATES = (
    'site:{host} "{role}" "portfolio"',
    'site:{host} "{role}" "about me"',
)
# Used when only a location is given: phrases typical of any personal portfolio.
GENERIC_PERSONAL_TEMPLATES = (
    '"portfolio" "about me"',
    '"personal website" "portfolio"',
    '"my portfolio" "resume"',
    '"portfolio" "developer" "hi, i\'m"',
    '"portfolio" "designer" "about me"',
    '"portfolio" "engineer" "projects"',
)
GENERIC_HOST_TEMPLATES = (
    'site:{host} "portfolio"',
    'site:{host} "about me" "projects"',
)
HOSTS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "github_pages": ("github.io",),
    "vercel": ("vercel.app",),
    "netlify": ("netlify.app",),
    "other_hosts": ("pages.dev", "gitlab.io", "web.app", "onrender.com"),
}


def _quote(value: str) -> str:
    return '"' + value.replace('"', "").strip() + '"'


def _locations(criteria: SearchCriteria) -> list[str]:
    local = " ".join(_quote(p) for p in (criteria.city, criteria.state) if p)
    if criteria.countries:
        return [f"{local} {_quote(c)}".strip() for c in criteria.countries]
    return [local] if local else [""]


# Skill -> GitHub "language:" value. Frameworks map to the language their projects are written in.
GITHUB_LANGUAGES: dict[str, str] = {
    "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java", "go": "Go",
    "golang": "Go", "rust": "Rust", "c#": "C#", "c++": "C++", "c": "C", "php": "PHP", "ruby": "Ruby",
    "swift": "Swift", "kotlin": "Kotlin", "dart": "Dart", "scala": "Scala", "html": "HTML", "css": "CSS",
    "r": "R", "elixir": "Elixir", "haskell": "Haskell", "lua": "Lua", "perl": "Perl", "solidity": "Solidity",
    "vue.js": "Vue", "vue": "Vue", "svelte": "Svelte", "bash": "Shell", "matlab": "MATLAB",
    "objective-c": "Objective-C",
    "react": "JavaScript", "node.js": "JavaScript", "express": "JavaScript", "react native": "JavaScript",
    "next.js": "TypeScript", "angular": "TypeScript", "nestjs": "TypeScript", "django": "Python",
    "flask": "Python", "fastapi": "Python", "pandas": "Python", "pytorch": "Python", "tensorflow": "Python",
    "machine learning": "Python", "ruby on rails": "Ruby", "laravel": "PHP", "spring boot": "Java",
    ".net": "C#", "flutter": "Dart", "android": "Kotlin", "ios": "Swift",
}
# How people commonly write a country in their GitHub profile location.
_GITHUB_COUNTRY_ALIASES: dict[str, tuple[str, ...]] = {
    "United States": ("United States", "USA"),
    "United Kingdom": ("United Kingdom", "UK", "England"),
    "United Arab Emirates": ("United Arab Emirates", "UAE", "Dubai"),
    "Netherlands": ("Netherlands", "Amsterdam"),
    "South Korea": ("South Korea", "Korea", "Seoul"),
}


def _github_queries(criteria: SearchCriteria) -> list[str]:
    """Queries for the GitHub provider.

    With a location, developers are searched by where their profile says they
    are (`users:`). Without one, portfolio repositories are searched (`repos:`).
    The stack narrows both through GitHub's `language:` qualifier.
    """
    languages: list[str] = []
    other_skills: list[str] = []
    for skill in criteria.skills:
        language = GITHUB_LANGUAGES.get(skill.lower())
        if language and language not in languages:
            languages.append(language)
        if skill.lower() not in GITHUB_LANGUAGES or GITHUB_LANGUAGES[skill.lower()].lower() != skill.lower():
            other_skills.append(skill)
    language_filters: list[str] = [f' language:"{name}"' for name in languages[:5]] or [""]

    if criteria.city:
        places = [criteria.city]
    elif criteria.state:
        places = [criteria.state]
    else:
        places = [alias for country in criteria.countries for alias in _GITHUB_COUNTRY_ALIASES.get(country, (country,))]

    queries: list[str] = []
    if places:
        # Round-robin over places first so every location is covered early.
        for language in language_filters:
            for place in places:
                queries.append(f"users: type:user location:{_quote(place)}{language} repos:>2")
    else:
        exclusions = "".join(f" NOT {_quote(k)}" for k in criteria.excluded_keywords[:2])
        scope = " in:name,description,topics"
        topics = ["portfolio"] + [f"portfolio {_quote(k)}" for k in (criteria.keywords[:3] + other_skills[:3])]
        if criteria.role_terms or criteria.skills or criteria.keywords:
            for topic in topics:
                for language in language_filters:
                    queries.append(f"repos: {topic}{scope}{language}{exclusions}")
            for language in language_filters:
                queries.append(f'repos: "personal website"{scope}{language}{exclusions}')
    seen: set[str] = set()
    return [q for q in queries if not (q in seen or seen.add(q))][:MAX_QUERIES]


def build_queries(criteria: SearchCriteria, provider: str | None = None) -> list[str]:
    """Generate queries, interleaved so early queries already cover every role and country."""
    if provider == "github":
        return _github_queries(criteria)
    roles = criteria.role_terms
    if not roles:
        roles = [f"{s} developer" for s in criteria.skills[:3]]
    locations = _locations(criteria)
    # "Who" is optional: with only a location, search for any personal portfolio there.
    generic = not roles
    if generic and locations == [""]:
        return []
    if generic:
        roles = [""]
    personal_templates = GENERIC_PERSONAL_TEMPLATES if generic else PERSONAL_TEMPLATES
    host_templates = GENERIC_HOST_TEMPLATES if generic else HOST_TEMPLATES

    extra_keywords = criteria.keywords[:2] if criteria.titles else []
    suffix_parts = [_quote(k) for k in extra_keywords]
    suffix_parts += [f"-{_quote(k)}" for k in criteria.excluded_keywords[:4]]
    suffix_parts += [f"-site:{d}" for d in criteria.excluded_domains[:4]]
    suffix = " ".join(suffix_parts)

    skill_group = "" if generic else " ".join(_quote(s) for s in criteria.skills[:2])

    def finish(*parts: str) -> str:
        return " ".join(p for p in (*parts, suffix) if p).strip()

    # One stream of queries per (template family); streams are round-robined below.
    streams: list[list[str]] = []

    if criteria.website_domain:
        domain = criteria.website_domain.lstrip(".")
        for template in personal_templates[:3]:
            streams.append(
                [finish(f"site:{domain}", template.format(role=r), loc) for r in roles for loc in locations]
            )
    else:
        if "personal" in criteria.portfolio_types:
            for template in personal_templates:
                streams.append([finish(template.format(role=r), loc) for r in roles for loc in locations])
            if skill_group:
                streams.append(
                    [finish(_quote(r), skill_group, '"portfolio"', loc) for r in roles for loc in locations]
                )
            for skill in [] if generic else criteria.skills[:4]:
                streams.append([finish(_quote(r), _quote(skill), '"personal website"') for r in roles])
        for portfolio_type in criteria.portfolio_types:
            for host in HOSTS_BY_TYPE.get(portfolio_type, ()):
                for template in host_templates:
                    streams.append(
                        [
                            finish(template.format(host=host, role=r), loc)
                            for r in roles
                            for loc in locations
                        ]
                    )

    queries: list[str] = []
    seen: set[str] = set()
    # Start each stream at a different role/location so the first queries are varied.
    streams = [s[i % len(s):] + s[: i % len(s)] for i, s in enumerate(streams) if s]
    for group in zip_longest(*streams):
        for query in group:
            if query and query.lower() not in seen:
                seen.add(query.lower())
                queries.append(query)
    return queries[:MAX_QUERIES]


# --- Continuing a search ------------------------------------------------------
# Once a search has read every result page of its queries, "Continue search" asks
# for the next batch of variations of the same criteria: the same phrases in the
# cities of the requested state (or the states of the requested country), extra
# phrasings, and extra hosting platforms. Every variation keeps the original
# criteria (who, where, exclusions); queries a previous job already ran are skipped.

CONTINUE_BATCH = 50

EXTRA_PERSONAL_TEMPLATES = (
    '"{role}" "my work" "about me"',
    '"{role}" "selected work"',
    '"{role}" "case studies" "portfolio"',
    '"{role}" "contact me" "portfolio"',
    '"{role}" "freelance" "portfolio"',
    '"{role}" "resume" "projects"',
)
EXTRA_GENERIC_TEMPLATES = (
    '"my work" "about me" "contact"',
    '"selected work" "portfolio"',
    '"case studies" "portfolio" "about me"',
    '"portfolio" "contact me" "resume"',
    '"freelance" "portfolio" "about me"',
    '"portfolio" "software engineer"',
    '"portfolio" "web developer"',
    '"portfolio" "full stack developer"',
    '"portfolio" "frontend developer"',
    '"portfolio" "data scientist"',
    '"portfolio" "ux designer"',
    '"portfolio" "product designer"',
    '"portfolio" "graphic designer"',
    '"portfolio" "photographer"',
    '"portfolio" "illustrator"',
    '"portfolio" "architect"',
    '"portfolio" "writer"',
    '"portfolio" "video editor"',
    '"portfolio" "marketing"',
    '"portfolio" "artist"',
)
# Further no-code / static hosts, searched when "Other hosts" is selected.
EXTRA_HOSTS = ("framer.website", "webflow.io", "carrd.co", "wixsite.com", "notion.site", "firebaseapp.com", "surge.sh")
# Splits a GitHub location search by language, since each query returns at most 500 people.
GITHUB_SPLIT_LANGUAGES = (
    "JavaScript", "TypeScript", "Python", "HTML", "Java", "C#", "Go", "PHP", "Ruby", "CSS",
    "C++", "Swift", "Kotlin", "Dart", "Rust", "Vue",
)


def _normalized(query: str) -> str:
    return " ".join(query.lower().split())


def _more_locations(criteria: SearchCriteria) -> list[list[str]]:
    """Narrower places inside the requested location, as groups of quoted query fragments.

    Groups are in priority order: every phrase is tried across the first group
    before any place of the next group.
    """
    region = geo.canonical_region(criteria.state)
    abbr = geo.region_abbreviation(region) if region else None
    if criteria.city:
        return [[_quote(f"{criteria.city}, {abbr}")]] if abbr else []
    if region:
        cities = geo.REGION_CITIES.get(region, ())
        # "Brooklyn, NY" first; then "Brooklyn" "New York" for pages that spell the state out.
        short = [_quote(c) if region.lower() in c.lower() else _quote(f"{c}, {abbr}") for c in cities]
        spelled = [f"{_quote(c)} {_quote(region)}" for c in cities if region.lower() not in c.lower()]
        return [short, spelled]
    if criteria.state:
        return []
    regions_group: list[str] = []
    cities_group: list[str] = []
    for country in criteria.countries:
        regions = geo.country_regions(country)
        regions_group += [_quote(r) for r in regions]
    for country in criteria.countries:
        for r in geo.country_regions(country):
            abbr = geo.region_abbreviation(r)
            cities_group += [_quote(f"{c}, {abbr}") for c in geo.REGION_CITIES.get(r, ()) if r.lower() not in c.lower()]
    return [regions_group, cities_group]


def _template_major(templates: list[str], locations: list[str], finish) -> Iterator[str]:
    """Each template across every location before the next template, so a batch covers many places."""
    for template in templates:
        for loc in locations:
            yield finish(template, loc)


def _search_engine_variations(criteria: SearchCriteria) -> Iterator[str]:
    roles = criteria.role_terms or [f"{s} developer" for s in criteria.skills[:3]]
    generic = not roles
    base_locations = _locations(criteria)
    if generic and base_locations == [""]:
        return
    roles = roles or [""]
    location_groups = [g for g in _more_locations(criteria) if g]
    new_locations = [loc for group in location_groups for loc in group]

    suffix_parts = [_quote(k) for k in (criteria.keywords[:2] if criteria.titles else [])]
    suffix_parts += [f"-{_quote(k)}" for k in criteria.excluded_keywords[:4]]
    suffix_parts += [f"-site:{d}" for d in criteria.excluded_domains[:4]]
    suffix = " ".join(suffix_parts)
    site = f"site:{criteria.website_domain.lstrip('.')}" if criteria.website_domain else ""

    def finish(phrase: str, loc: str) -> str:
        return " ".join(p for p in (site, phrase, loc, suffix) if p).strip()

    def phrases(templates: tuple[str, ...]) -> list[str]:
        return [t.format(role=r) for t in templates for r in roles]

    if generic:
        base_personal, extra_personal = phrases(GENERIC_PERSONAL_TEMPLATES), phrases(EXTRA_GENERIC_TEMPLATES)
    else:
        base_personal, extra_personal = phrases(PERSONAL_TEMPLATES), phrases(EXTRA_PERSONAL_TEMPLATES)
    host_templates = GENERIC_HOST_TEMPLATES if generic else HOST_TEMPLATES
    base_hosts: list[str] = []
    extra_hosts: list[str] = []
    if not site:
        for portfolio_type in criteria.portfolio_types:
            for host in HOSTS_BY_TYPE.get(portfolio_type, ()):
                base_hosts += [t.format(host=host, role=r) for t in host_templates for r in roles]
        if "other_hosts" in criteria.portfolio_types:
            extra_hosts = [t.format(host=h, role=r) for h in EXTRA_HOSTS for t in host_templates for r in roles]
    if "personal" not in criteria.portfolio_types and not site:
        base_personal, extra_personal = [], []

    for group in location_groups:
        yield from _template_major(base_personal, group, finish)
    yield from _template_major(extra_personal, base_locations, finish)
    yield from _template_major(extra_personal, new_locations, finish)
    yield from _template_major(base_hosts, new_locations, finish)
    yield from _template_major(extra_hosts, base_locations + new_locations, finish)


def _github_variations(criteria: SearchCriteria) -> Iterator[str]:
    given = [f' language:"{GITHUB_LANGUAGES[s.lower()]}"' for s in criteria.skills if s.lower() in GITHUB_LANGUAGES]
    splits = [""] if given else [f' language:"{name}"' for name in GITHUB_SPLIT_LANGUAGES]
    languages = list(dict.fromkeys(given[:5])) or [""]
    if criteria.city:
        places, more_places = [criteria.city], []
    elif criteria.state:
        places, more_places = [criteria.state], list(geo.region_cities(criteria.state))
    else:
        places = [a for c in criteria.countries for a in _GITHUB_COUNTRY_ALIASES.get(c, (c,))]
        more_places = [r for c in criteria.countries for r in geo.country_regions(c)]
    if not places:
        return
    query = "users: type:user location:{place}{language} repos:>2"
    for language in languages:
        for split in splits:
            for place in places:
                yield query.format(place=_quote(place), language=language or split)
    for language in languages:
        for split in [""] + [s for s in splits if s]:
            for place in more_places:
                yield query.format(place=_quote(place), language=language or split)


def more_queries(
    criteria: SearchCriteria, provider: str | None, already: Iterable[str], limit: int = CONTINUE_BATCH
) -> list[str]:
    """The next `limit` query variations of a search that are not in `already`."""
    seen = {_normalized(q) for q in already}
    variations = _github_variations(criteria) if provider == "github" else _search_engine_variations(criteria)
    out: list[str] = []
    for query in variations:
        key = _normalized(query)
        if key in seen:
            continue
        seen.add(key)
        out.append(query)
        if len(out) >= limit:
            break
    return out
