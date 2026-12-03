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


def build_queries(criteria: SearchCriteria) -> list[str]:
    """Generate queries, interleaved so early queries already cover every role and country."""
    roles = criteria.role_terms
    if not roles:
        roles = [f"{s} developer" for s in criteria.skills[:3]]
    if not roles:
        return []

    extra_keywords = criteria.keywords[:2] if criteria.titles else []
    suffix_parts = [_quote(k) for k in extra_keywords]
    suffix_parts += [f"-{_quote(k)}" for k in criteria.excluded_keywords[:4]]
    suffix_parts += [f"-site:{d}" for d in criteria.excluded_domains[:4]]
    suffix = " ".join(suffix_parts)

    locations = _locations(criteria)
    skill_group = " ".join(_quote(s) for s in criteria.skills[:2])

    def finish(*parts: str) -> str:
        return " ".join(p for p in (*parts, suffix) if p).strip()

    # One stream of queries per (template family); streams are round-robined below.
    streams: list[list[str]] = []

    if criteria.website_domain:
        domain = criteria.website_domain.lstrip(".")
        for template in PERSONAL_TEMPLATES[:3]:
            streams.append(
                [finish(f"site:{domain}", template.format(role=r), loc) for r in roles for loc in locations]
            )
    else:
        if "personal" in criteria.portfolio_types:
            for template in PERSONAL_TEMPLATES:
                streams.append([finish(template.format(role=r), loc) for r in roles for loc in locations])
            if skill_group:
                streams.append(
                    [finish(_quote(r), skill_group, '"portfolio"', loc) for r in roles for loc in locations]
                )
            for skill in criteria.skills[:4]:
                streams.append([finish(_quote(r), _quote(skill), '"personal website"') for r in roles])
        for portfolio_type in criteria.portfolio_types:
            for host in HOSTS_BY_TYPE.get(portfolio_type, ()):
                for template in HOST_TEMPLATES:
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
