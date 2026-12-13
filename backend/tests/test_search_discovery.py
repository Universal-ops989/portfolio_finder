import httpx
import pytest

from app.services.criteria import SearchCriteria
from app.services.discovery import candidate_from_url, evaluate_result
from app.services.geo import country_code, country_in_text
from app.services.query_builder import CONTINUE_BATCH, build_queries, more_queries
from app.services.search import SearchError, SearchResult, create_provider
from app.services.url_utils import extract_urls, normalize_url, site_key, site_root

# --- URL utilities ---------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("HTTPS://WWW.Jane.Dev/About/?utm_source=x&id=2#top", "https://www.jane.dev/About?id=2"),
        ("jane.dev", "https://jane.dev/"),
        ("http://jane.dev:80/", "http://jane.dev/"),
        ("https://jane.dev//projects//", "https://jane.dev/projects"),
        ("mailto:jane@jane.dev", None),
        ("javascript:void(0)", None),
        ("ftp://jane.dev", None),
        ("http://localhost:3000", None),
        ("http://192.168.1.10/admin", None),
        ("http://127.0.0.1", None),
        ("", None),
    ],
)
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_site_key_and_root():
    assert site_key("https://www.jane.dev/about") == site_key("http://jane.dev") == "jane.dev"
    assert site_key("https://jane.github.io/portfolio/projects") == "jane.github.io/portfolio"
    assert site_key("https://jane.github.io/") == "jane.github.io"
    assert site_key("https://jane.vercel.app/work") == "jane.vercel.app"
    assert site_root("https://jane.dev/blog/post-1?x=1") == "https://jane.dev/"
    assert site_root("https://jane.github.io/portfolio/projects") == "https://jane.github.io/portfolio/"


def test_extract_urls_dedupes_and_handles_bare_domains():
    text = "See https://jane.dev, (https://jane.dev) and www.bob.io/work. Contact a@b.com or file.pdf"
    assert extract_urls(text) == ["https://jane.dev/", "https://www.bob.io/work"]
    assert extract_urls("jane.dev, bob.io/work\nresume.pdf me@x.com", allow_bare_domains=True) == [
        "https://jane.dev/",
        "https://bob.io/work",
    ]


# --- Geo -------------------------------------------------------------------


def test_country_lookup():
    assert country_code("united states") == "US"
    assert country_code("UK") == "GB"
    assert country_in_text("Austin, TX") == "United States"
    assert country_in_text("Toronto, Ontario") == "Canada"
    assert country_in_text("Berlin, Germany") == "Germany"
    assert country_in_text("London, UK") == "United Kingdom"
    assert country_in_text("somewhere nice") is None


# --- Query builder ---------------------------------------------------------


def test_build_queries_covers_roles_countries_and_hosts():
    criteria = SearchCriteria(
        titles=["Software Engineer", "Full Stack Developer"],
        countries=["United States", "Canada"],
        skills=["React", "Python", "Node.js"],
        portfolio_types=["personal", "github_pages", "vercel", "netlify"],
        excluded_keywords=["agency"],
        excluded_domains=["example.com"],
    )
    queries = build_queries(criteria)
    assert '"Software Engineer" "portfolio" "United States" -"agency" -site:example.com' in queries
    assert any(q.startswith('site:github.io "Full Stack Developer"') and '"Canada"' in q for q in queries)
    assert any("site:vercel.app" in q for q in queries) and any("site:netlify.app" in q for q in queries)
    assert any('"React" "Python"' in q for q in queries)
    assert len(queries) == len(set(queries))
    # The first few queries already span both roles and both countries.
    head = " ".join(queries[:4])
    assert all(term in head for term in ("Software Engineer", "Full Stack Developer", "United States", "Canada"))


def test_build_queries_domain_restriction_and_empty():
    queries = build_queries(SearchCriteria(titles=["Designer"], website_domain="https://www.Example.dev/x"))
    assert queries and all(q.startswith("site:example.dev ") for q in queries)
    assert build_queries(SearchCriteria()) == []
    assert build_queries(SearchCriteria(skills=["Rust"]))[0].startswith('"Rust developer"')


# --- Discovery filtering ---------------------------------------------------


@pytest.mark.parametrize(
    "url,title,reason",
    [
        ("https://www.linkedin.com/in/jane", "Jane Doe - Software Engineer", "excluded domain"),
        ("https://www.indeed.com/q-software-engineer-jobs.html", "Software Engineer Jobs", "excluded domain"),
        ("https://github.com/jane/portfolio", "jane/portfolio", "excluded domain"),
        ("https://blog.someone.dev/x", "25 Best Developer Portfolio Examples", "template, tutorial"),
        ("https://acme.io/", "Free Portfolio Template for Developers", "template, tutorial"),
        ("https://portfolio-template.vercel.app/", "John Doe", "demo or template site"),
        ("https://acme.io/careers/engineer", "Senior Engineer", "non-portfolio page"),
        ("https://skip.me/", "Jane Doe", "excluded domain"),
        ("https://agency.dev/", "Jane Doe | recruitment partner", "recruit"),
        ("https://jane.dev/", "Jane Doe from Acme Agency", "excluded keyword"),
    ],
)
def test_irrelevant_results_are_rejected(url, title, reason):
    criteria = SearchCriteria(titles=["Software Engineer"], excluded_keywords=["acme agency"])
    candidate, why = evaluate_result(SearchResult(url=url, title=title), criteria, {"skip.me"})
    assert candidate is None
    assert reason in why or "template" in why


def test_genuine_results_become_candidates():
    criteria = SearchCriteria(titles=["Software Engineer"])
    candidate, why = evaluate_result(
        SearchResult(url="https://www.janedoe.dev/about?utm_source=g", title="Jane Doe - Software Engineer"), criteria
    )
    assert why is None
    assert (candidate.url, candidate.site_key, candidate.platform) == ("https://www.janedoe.dev/", "janedoe.dev", None)

    candidate, _ = evaluate_result(SearchResult(url="https://jane.github.io/portfolio/#work", title="Jane"), criteria)
    assert (candidate.url, candidate.site_key, candidate.platform) == (
        "https://jane.github.io/portfolio/",
        "jane.github.io/portfolio",
        "github.io",
    )


def test_candidate_from_url():
    assert candidate_from_url("jane.dev/projects")[0].url == "https://jane.dev/"
    assert candidate_from_url("https://www.linkedin.com/in/jane")[1] == "excluded domain"
    assert candidate_from_url("http://10.0.0.5/")[1] == "invalid URL"


# --- Providers (HTTP mocked) -----------------------------------------------


async def test_brave_provider_requests_and_parses():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["token"] = request.headers["X-Subscription-Token"]
        return httpx.Response(
            200,
            json={"web": {"results": [{"url": "https://jane.dev", "title": "Jane", "description": "Engineer"}]}},
        )

    provider = create_provider("brave", "key-1", transport=httpx.MockTransport(handler))
    provider.min_interval = 0
    results = await provider.search('"software engineer" "portfolio"', page=2, country_code="US")
    await provider.aclose()
    assert results == [SearchResult(url="https://jane.dev", title="Jane", snippet="Engineer")]
    assert seen["token"] == "key-1"
    assert "offset=2" in seen["url"] and "count=20" in seen["url"] and "country=US" in seen["url"]


async def test_serper_provider_requests_and_parses():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        seen["key"] = request.headers["X-API-KEY"]
        return httpx.Response(200, json={"organic": [{"link": "https://bob.io", "title": "Bob", "snippet": "Dev"}]})

    provider = create_provider("serper", "key-2", transport=httpx.MockTransport(handler))
    provider.min_interval = 0
    results = await provider.search("query", page=0, country_code="CA")
    await provider.aclose()
    assert results == [SearchResult(url="https://bob.io", title="Bob", snippet="Dev")]
    assert seen["key"] == "key-2" and '"page":1' in seen["body"].replace(" ", "") and '"gl":"ca"' in seen["body"].replace(" ", "")


async def test_provider_errors():
    with pytest.raises(SearchError) as missing:
        create_provider("brave", "")
    assert missing.value.fatal

    provider = create_provider("brave", "bad", transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    provider.min_interval = 0
    with pytest.raises(SearchError) as rejected:
        await provider.search("q")
    assert rejected.value.fatal
    assert await provider.search("q", page=provider.max_pages) == []
    await provider.aclose()

    with pytest.raises(SearchError):
        create_provider("nope", "k")


async def test_out_of_credits_stops_the_search_and_says_why():
    # Serper reports an empty account as HTTP 400, not 402: every query would fail the same way.
    broke = httpx.MockTransport(lambda r: httpx.Response(400, json={"message": "Not enough credits", "statusCode": 400}))
    provider = create_provider("serper", "key", transport=broke)
    provider.min_interval = 0
    with pytest.raises(SearchError) as no_credits:
        await provider.search("q")
    assert no_credits.value.fatal and "Not enough credits" in str(no_credits.value)
    assert "Top up the Serper account" in str(no_credits.value)
    await provider.aclose()

    # Any other 400 concerns that query only, and now carries the provider's reason.
    bad_query = httpx.MockTransport(lambda r: httpx.Response(400, json={"message": "Query too long"}))
    provider = create_provider("serper", "key", transport=bad_query)
    provider.min_interval = 0
    with pytest.raises(SearchError) as rejected:
        await provider.search("q")
    assert not rejected.value.fatal and str(rejected.value) == "Serper returned HTTP 400 for this query: Query too long."
    await provider.aclose()


def test_search_test_endpoint_reports_missing_key(client):
    body = client.post("/api/settings/test-search", json={}).json()
    assert body["ok"] is False and "No API key" in body["message"]


def test_location_alone_is_enough_for_web_search():
    queries = build_queries(SearchCriteria(countries=["United States"], state="Oregon", portfolio_types=["personal", "github_pages"]))
    assert '"portfolio" "about me" "Oregon" "United States"' in queries
    assert 'site:github.io "portfolio" "Oregon" "United States"' in queries
    assert all('"Oregon"' in q and '""' not in q and "  " not in q for q in queries) and len(queries) >= 8
    assert build_queries(SearchCriteria(city="Austin"))[0] == '"portfolio" "about me" "Austin"'
    # Describing the person still works exactly as before, and nothing at all is still rejected.
    assert build_queries(SearchCriteria(titles=["Designer"], city="Austin"))[0] == '"Designer" "portfolio" "Austin"'
    assert build_queries(SearchCriteria()) == []
    assert SearchCriteria(state="Oregon", countries=["United States"]).summary() == "Portfolios in Oregon, United States"


def test_location_only_job_is_accepted(client):
    client.put("/api/settings", json={"serper_api_key": "test-key-12345678", "search_provider": "serper"})
    preview = client.post("/api/jobs/preview", json={"state": "Oregon"}).json()
    assert preview["queries"][0] == '"portfolio" "about me" "Oregon"'
    created = client.post("/api/jobs", json={"criteria": {"state": "Oregon"}, "start": False})
    assert created.status_code == 201 and created.json()["name"] == "Portfolios in Oregon"
    assert client.post("/api/jobs", json={"criteria": {}, "start": False}).status_code == 422


def test_more_queries_widen_a_used_up_search_with_the_same_criteria():
    criteria = SearchCriteria(
        state="NEW YORK", countries=["United States"], excluded_keywords=["template"],
        portfolio_types=["personal", "github_pages", "other_hosts"],
    )
    first = build_queries(criteria, "serper")
    batch = more_queries(criteria, "serper", first)
    assert len(batch) == CONTINUE_BATCH
    # The first phrasing is tried across the state's cities before anything else.
    assert batch[:3] == [
        '"portfolio" "about me" "New York City" -"template"',
        '"portfolio" "about me" "Brooklyn, NY" -"template"',
        '"portfolio" "about me" "Manhattan, NY" -"template"',
    ]
    # Every variation keeps the exclusions, and none repeats a query already run.
    everything = more_queries(criteria, "serper", first, limit=10**6)
    assert all(q.endswith('-"template"') for q in everything)
    assert len({q.lower() for q in everything}) == len(everything)
    assert not {q.lower() for q in everything} & {q.lower() for q in first}
    assert 'site:carrd.co "portfolio" "Buffalo, NY" -"template"' in everything
    # Continuing from the whole chain eventually runs out.
    assert more_queries(criteria, "serper", first + everything) == []


def test_more_queries_for_city_roles_and_github():
    city = SearchCriteria(titles=["Designer"], city="Austin", state="tx")
    batch = more_queries(city, "brave", build_queries(city, "brave"))
    assert batch[0] == '"Designer" "portfolio" "Austin, TX"'
    assert all("Austin" in q for q in more_queries(city, "brave", [], limit=10**6))
    # A place the app has no data for still gets more phrasings, but no invented places.
    abroad = SearchCriteria(city="Lagos")
    assert all(q.endswith('"Lagos"') for q in more_queries(abroad, "serper", build_queries(abroad), limit=10**6))

    github = SearchCriteria(state="Utah")
    gh_first = build_queries(github, "github")
    gh_more = more_queries(github, "github", gh_first, limit=10**6)
    assert gh_more[0] == 'users: type:user location:"Utah" language:"JavaScript" repos:>2'
    assert 'users: type:user location:"Provo" repos:>2' in gh_more
    assert not set(gh_more) & set(gh_first)


def test_city_in_requested_state_counts_as_location_match():
    from app.services.classifier import _relevance
    from app.services.extractor import Extracted

    data = Extracted(portfolio_url="https://jane.dev", text="Designer based in Brooklyn, NY")
    achieved, note = _relevance(data, SearchCriteria(state="New York"), data.text.lower())
    assert "city/state matches" in note and achieved > 0
