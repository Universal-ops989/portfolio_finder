import asyncio

import httpx
import pytest

from app.services.criteria import SearchCriteria
from app.services.query_builder import build_queries
from app.services.search import PROVIDERS, SearchError, create_provider


def _repo(owner, name, homepage=None, *, fork=False, pages=False, kind="User", description="My site"):
    return {
        "name": name, "homepage": homepage, "fork": fork, "archived": False, "has_pages": pages,
        "description": description, "html_url": f"https://github.com/{owner}/{name}",
        "owner": {"login": owner, "type": kind},
    }


class FakeGitHub:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.rate_limited = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        self.calls.append((request.url.path, q))
        if self.rate_limited:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "9999999999"})
        if request.url.path == "/search/users":
            return httpx.Response(200, json={"items": [{"login": "ana", "type": "User"}, {"login": "Bob", "type": "User"}]})
        if request.url.path == "/search/repositories" and "user:ana" in q:
            return httpx.Response(200, json={"items": [
                _repo("ana", "ana.github.io", "https://ana.dev"),
                _repo("Bob", "bob.github.io", pages=True),
                _repo("ana", "ana.github.io"),  # Pages disabled and no homepage: no live site
                _repo("ana", "someone-else.github.io", "https://not-hers.dev"),
                _repo("Bob", "bob.github.io", fork=True),
            ]})
        if request.url.path == "/search/repositories":
            return httpx.Response(200, json={"items": [
                _repo("cy", "portfolio", "https://cy.dev", description="Cy's portfolio"),
                _repo("dee", "portfolio", None, pages=True),
                _repo("acme", "portfolio", "https://acme.com", kind="Organization"),
                _repo("eve", "portfolio", "https://eve.dev", fork=True),
                _repo("fay", "portfolio", None),
            ]})
        if request.url.path == "/users/ana":
            return httpx.Response(200, json={"blog": "ana.codes", "name": "Ana Silva", "bio": "Engineer", "location": "Lisbon"})
        if request.url.path == "/users/Bob":
            return httpx.Response(200, json={"blog": "", "name": "Bob"})
        return httpx.Response(404)


@pytest.fixture()
def github(monkeypatch):
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda _s: real_sleep(0))
    return FakeGitHub()


def test_github_needs_no_key():
    assert PROVIDERS["github"].requires_key is False and PROVIDERS["brave"].requires_key is True
    provider = create_provider("github", "")
    assert provider.api_key == ""


async def test_user_search_resolves_personal_sites(github):
    provider = create_provider("github", "", transport=httpx.MockTransport(github.handler))
    results = await provider.search('users: type:user location:"Lisbon" language:"Python"', 0)
    await provider.aclose()
    assert [r.url for r in results] == ["https://ana.dev", "https://bob.github.io"]
    assert provider.exhausted is True  # fewer users than a full page
    assert github.calls[0] == ("/search/users", 'type:user location:"Lisbon" language:"Python"')
    assert github.calls[1][1] == "user:ana user:Bob github.io in:name"
    assert not any(path.startswith("/users/") for path, _ in github.calls)  # no profile reads without a token


async def test_token_adds_profile_websites(github):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return github.handler(request)

    provider = create_provider("github", "ghp_token", transport=httpx.MockTransport(handler))
    results = await provider.search('users: type:user location:"Lisbon"', 0)
    await provider.aclose()
    assert seen["auth"] == "Bearer ghp_token"
    assert [r.url for r in results] == ["https://ana.dev", "https://bob.github.io", "ana.codes"]
    assert results[-1].title == "Ana Silva - Engineer" and results[-1].snippet == "Lisbon"


async def test_repo_search_returns_linked_sites(github):
    provider = create_provider("github", "", transport=httpx.MockTransport(github.handler))
    results = await provider.search("repos: portfolio in:name,description,topics", 0)
    assert [r.url for r in results] == ["https://cy.dev", "https://dee.github.io/portfolio"]
    assert await provider.search("repos: portfolio", provider.max_pages) == []
    await provider.aclose()


async def test_long_rate_limit_is_reported_not_waited_out(github):
    github.rate_limited = True
    provider = create_provider("github", "", transport=httpx.MockTransport(github.handler))
    with pytest.raises(SearchError) as error:
        await provider.search("repos: portfolio", 0)
    await provider.aclose()
    assert error.value.fatal and "rate limit" in str(error.value) and "free GitHub token" in str(error.value)


def test_github_queries_use_location_and_stack():
    criteria = SearchCriteria(countries=["United States", "Canada"], skills=["Python", "React"], titles=["Engineer"])
    queries = build_queries(criteria, "github")
    assert 'users: type:user location:"USA" language:"Python" repos:>2' in queries
    assert 'users: type:user location:"Canada" language:"JavaScript" repos:>2' in queries
    assert all(q.startswith("users:") for q in queries) and len(queries) == 6

    city = build_queries(SearchCriteria(city="Austin", state="Texas", countries=["United States"]), "github")
    assert city == ['users: type:user location:"Austin" repos:>2']
    assert build_queries(SearchCriteria(state="Ontario"), "github") == ['users: type:user location:"Ontario" repos:>2']

    repos = build_queries(SearchCriteria(skills=["TypeScript", "Docker"], excluded_keywords=["template"]), "github")
    assert 'repos: portfolio in:name,description,topics language:"TypeScript" NOT "template"' in repos
    assert any('portfolio "Docker"' in q for q in repos) and all(q.startswith("repos:") for q in repos)
    assert build_queries(SearchCriteria(), "github") == []
    # Other providers are unaffected.
    assert build_queries(criteria, "brave")[0].startswith('"Engineer"')


async def test_github_job_needs_no_key_and_location_filter(client):
    preview = client.post("/api/jobs/preview", json={"city": "Lisbon", "skills": ["Python"], "provider": "github"}).json()
    assert preview["provider"] == "github" and preview["provider_configured"] is True
    assert preview["queries"] == ['users: type:user location:"Lisbon" language:"Python" repos:>2']
    providers = {p["value"]: p for p in client.get("/api/meta/options").json()["providers"]}
    assert providers["github"]["requires_key"] is False and providers["serper"]["requires_key"] is True
    assert client.put("/api/settings", json={"search_provider": "github"}).json()["search_provider"] == "github"
    assert client.get("/api/portfolios", params={"location": "lisbon"}).json()["total"] == 0
