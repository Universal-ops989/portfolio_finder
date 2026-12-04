"""Turns search criteria into a diverse, ordered list of search-engine queries."""
from itertools import zip_longest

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
