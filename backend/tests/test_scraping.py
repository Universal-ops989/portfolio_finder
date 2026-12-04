import asyncio
from types import SimpleNamespace

import pytest

from app.services import llm
from app.services.classifier import classify, score_label
from app.services.criteria import SearchCriteria
from app.services.extractor import extract, looks_like_name, normalize_phone, prettify_role
from app.services.pipeline import process_site
from app.services.scraper.crawler import Page, needs_javascript, scrape_site, select_links
from app.services.scraper.fetcher import Fetcher
from app.services.settings_service import RuntimeSettings
from tests.fixtures import sites
from tests.fixtures.sites import FakeWeb


@pytest.fixture()
def web():
    return FakeWeb()


@pytest.fixture()
async def fetcher(web, monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    instance = Fetcher(transport=web.transport(), request_delay=0, retry_limit=2, user_agent="PortfolioFinderBot/1.0")
    yield instance
    await instance.aclose()


_real_sleep = asyncio.sleep


async def _no_sleep(_seconds):
    await _real_sleep(0)


# --- Fetcher -----------------------------------------------------------------


async def test_fetch_success_and_robots_checked_once(fetcher, web):
    first = await fetcher.fetch("https://janedoe.dev/")
    second = await fetcher.fetch("https://janedoe.dev/about")
    assert first.ok and first.status == 200 and "Jane Doe" in first.html
    assert second.ok
    assert web.requests.count("janedoe.dev/robots.txt") == 1


async def test_robots_disallow_is_respected(fetcher, web):
    blocked = await fetcher.fetch("https://blocked.dev/")
    assert not blocked.ok and blocked.restricted and "robots.txt" in blocked.error
    assert "blocked.dev/" not in web.requests  # the page itself was never requested
    private = await fetcher.fetch("https://janedoe.dev/private/notes")
    assert private.restricted


async def test_access_restrictions_are_reported_not_bypassed(fetcher, web):
    walled = await fetcher.fetch("https://walled.dev/")
    assert walled.restricted and not walled.ok and "challenge" in walled.error.lower()
    assert web.requests.count("walled.dev/") == 1  # no retries against a challenge


async def test_retries_then_success_and_failure(fetcher, web):
    web.flaky_remaining = 2
    assert (await fetcher.fetch("https://flaky.dev/")).ok
    assert web.requests.count("flaky.dev/") == 3

    down = await fetcher.fetch("https://down.dev/")
    assert not down.ok and down.error == "HTTP 503" and not down.restricted
    assert web.requests.count("down.dev/") == 3  # 1 try + retry_limit

    assert (await fetcher.fetch("https://gone.dev/")).error == "HTTP 404"
    assert web.requests.count("gone.dev/") == 1
    assert (await fetcher.fetch("https://unreachable.dev/")).error == "Could not connect to the site"
    assert "Not an HTML page" in (await fetcher.fetch("https://pdf.dev/")).error


async def test_redirects_followed_but_never_to_private_addresses(fetcher):
    redirected = await fetcher.fetch("https://redirect.dev/")
    assert redirected.ok and redirected.url == "https://janedoe.dev/"
    ssrf = await fetcher.fetch("https://ssrf.dev/")
    assert not ssrf.ok and ssrf.restricted and "non-public" in ssrf.error
    assert (await fetcher.fetch("http://127.0.0.1:8000/")).restricted


# --- Crawler -----------------------------------------------------------------


def test_select_links_prioritises_key_pages():
    links = select_links(sites.JANE_HOME, "https://janedoe.dev/", "https://janedoe.dev/", 5)
    assert links == [
        ("about", "https://janedoe.dev/about"),
        ("projects", "https://janedoe.dev/projects"),
        ("contact", "https://janedoe.dev/contact"),
    ]
    assert len(select_links(sites.JANE_HOME, "https://janedoe.dev/", "https://janedoe.dev/", 1)) == 1


def test_needs_javascript():
    assert needs_javascript(sites.SPA_SHELL)
    assert not needs_javascript(sites.JANE_HOME)


async def test_scrape_site_collects_pages(fetcher):
    scrape = await scrape_site("https://janedoe.dev/", fetcher, max_pages=6)
    assert [p.kind for p in scrape.pages] == ["home", "about", "projects", "contact"]
    assert scrape.rendered_with == "static"

    failed = await scrape_site("https://down.dev/", fetcher)
    assert not failed.ok and failed.error == "HTTP 503" and failed.http_status == 503


async def test_scrape_site_uses_browser_for_js_shells(fetcher):
    class FakeRenderer:
        unavailable_reason = None

        async def render(self, url):
            return sites.SPA_RENDERED

    scrape = await scrape_site("https://samlee.dev/", fetcher, renderer=FakeRenderer())
    assert scrape.rendered_with == "browser" and "Data Scientist" in scrape.pages[0].html

    without = await scrape_site("https://samlee.dev/", fetcher, renderer=None)
    assert without.rendered_with == "static" and any("JavaScript" in n for n in without.notes)


# --- Extraction --------------------------------------------------------------


def _jane():
    pages = [
        Page("https://janedoe.dev/", "home", sites.JANE_HOME),
        Page("https://janedoe.dev/about", "about", sites.JANE_ABOUT),
        Page("https://janedoe.dev/projects", "projects", sites.JANE_PROJECTS),
        Page("https://janedoe.dev/contact", "contact", sites.JANE_CONTACT),
    ]
    return extract(pages, "https://janedoe.dev/", titles=["Full Stack Developer"], skills=["React", "Python"])


def test_extract_full_profile():
    data = _jane()
    assert data.full_name == "Jane Doe"
    assert data.professional_title == "Senior Full-Stack Developer"
    assert data.matched_role == "Full Stack Developer"
    assert data.location == "Austin, TX" and data.country == "United States"
    assert data.years_experience == 8
    assert data.github == "https://github.com/janedoe"
    assert data.linkedin == "https://www.linkedin.com/in/jane-doe-dev"
    assert data.business_email == "hello@janedoe.dev"
    assert data.contact_page == "https://janedoe.dev/contact"
    assert data.resume_url == "https://janedoe.dev/files/jane-doe-resume.pdf"
    assert {"React", "TypeScript", "Python", "Node.js", "PostgreSQL", "Docker", "Go", "Kubernetes"} <= set(data.skills)
    assert "Java" not in data.skills  # not credited for "JavaScript"-style substrings
    assert any("University of Texas" in e for e in data.education)
    assert "Acme Corp" in data.experience
    names = [p["name"] for p in data.projects]
    assert names[:2] == ["TaskFlow", "PixelPerfect"]
    assert data.projects[0]["url"] == "https://github.com/janedoe/taskflow"
    assert data.projects[1]["url"] == "https://pixelperfect.example.org/"
    assert data.sources["business_email"].startswith("https://janedoe.dev/")
    assert data.has_intro and data.has_about and data.has_projects_section and data.has_experience_section


def test_published_phone_is_collected_only_when_enabled():
    data = _jane()
    assert data.business_phone == "+15125550100"  # from the tel: link in the footer
    assert data.sources["business_phone"] == "https://janedoe.dev/"

    pages = [Page("https://janedoe.dev/", "home", sites.JANE_HOME)]
    disabled = extract(pages, "https://janedoe.dev/", collect_phone=False)
    stored = " ".join(str(v) for k, v in vars(disabled).items() if k != "text")
    assert disabled.business_phone is None and "555" not in stored


def test_phone_needs_a_label_or_call_link():
    def phone(body):
        html = f"<html><body><h1>Hi, I'm Ana Silva</h1>{body}</body></html>"
        return extract([Page("https://ana.example.dev/", "home", html)], "https://ana.example.dev/").business_phone

    assert phone("<p>Phone: +351 912 345 678</p>") == "+351 912 345 678"
    assert phone("<p>Call me at (512) 555-0142 anytime.</p>") == "(512) 555-0142"
    assert phone('<a href="tel:%2B44%2020%207946%200958">Ring</a>') == "+44 20 7946 0958"
    # Unlabelled digit runs, years, ids and too-short numbers are not phone numbers.
    assert phone("<p>Worked 2019 - 2023 on order 4915123456789 for 1500000 users.</p>") is None
    assert phone("<p>Tel: 12345</p>") is None
    assert normalize_phone("2019 - 2023") is None and normalize_phone("0000000000") is None


def test_missing_fields_stay_empty():
    data = extract([Page("https://x.dev/", "home", "<html><title>Hello</title><body><p>Nothing here.</p></body></html>")], "https://x.dev/")
    assert data.full_name is None and data.professional_title is None and data.country is None
    assert data.business_email is None and data.github is None and data.skills == [] and data.projects == []


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Jane Doe", "Jane Doe"),
        ("JANE DOE", "Jane Doe"),
        ("Ludwig van Beethoven", "Ludwig van Beethoven"),
        ("Software Engineer", None),
        ("My Portfolio", None),
        ("Jane", None),
        ("Welcome to the Jungle Of Code Today", None),
    ],
)
def test_looks_like_name(value, expected):
    assert looks_like_name(value) == expected


def test_prettify_role():
    assert prettify_role("senior full-stack developer") == "Senior Full-Stack Developer"
    assert prettify_role("ui/ux designer") == "UI/UX Designer"


# --- Classification ----------------------------------------------------------


def test_genuine_portfolio_scores_high():
    criteria = SearchCriteria(titles=["Full Stack Developer"], skills=["React", "Python"], countries=["United States"])
    result = classify(_jane(), criteria, min_score=50)
    assert result.score >= 90 and result.is_portfolio and result.label == "Excellent match"
    assert result.components["relevance"]["score"] == 20
    assert result.penalties == []


def test_relevance_drops_when_criteria_do_not_match():
    matching = classify(_jane(), SearchCriteria(titles=["Full Stack Developer"], countries=["United States"]))
    other = classify(_jane(), SearchCriteria(titles=["Graphic Illustrator"], skills=["Figma"], countries=["Germany"]))
    assert other.components["relevance"]["score"] == 0
    assert other.score < matching.score


def test_agency_and_template_sites_are_rejected():
    agency = extract([Page("https://acme.agency/", "home", sites.AGENCY_HOME)], "https://acme.agency/")
    result = classify(agency, SearchCriteria(titles=["Web Developer"]))
    assert not result.is_portfolio and result.score < 50
    assert any("company voice" in p["reason"] for p in result.penalties)

    template = extract([Page("https://template.dev/", "home", sites.TEMPLATE_HOME)], "https://template.dev/")
    result = classify(template, None)
    assert not result.is_portfolio and any("template" in p["reason"] for p in result.penalties)


def test_required_fields_and_thresholds():
    criteria = SearchCriteria(titles=["Full Stack Developer"], required_fields=["business_email", "resume_url"])
    assert classify(_jane(), criteria).is_portfolio

    data = _jane()
    data.business_email = None
    result = classify(data, criteria)
    assert not result.is_portfolio and result.missing_required == ["business_email"]

    assert not classify(_jane(), None, min_score=101).is_portfolio
    assert [score_label(s) for s in (95, 75, 55, 10)] == ["Excellent match", "Strong match", "Moderate match", "Low relevance"]


def test_min_years_and_excluded_keywords_penalised():
    result = classify(_jane(), SearchCriteria(titles=["Developer"], min_years_experience=12, excluded_keywords=["kanban"]))
    reasons = " ".join(p["reason"] for p in result.penalties)
    assert "below the requested minimum" in reasons and "excluded keywords" in reasons


# --- Pipeline and optional AI step -------------------------------------------


async def test_process_site_end_to_end(fetcher):
    settings = RuntimeSettings(min_score=50)
    result = await process_site(
        "https://janedoe.dev/", fetcher, settings, criteria=SearchCriteria(titles=["Full Stack Developer"])
    )
    assert result.ok and result.classification.is_portfolio and result.extraction_method == "rules"
    assert result.data.full_name == "Jane Doe"

    failed = await process_site("https://walled.dev/", fetcher, settings)
    assert not failed.ok and failed.scrape.restricted


class _FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    async def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop_reason)


def _fake_client(parsed, stop_reason="end_turn"):
    messages = _FakeMessages(parsed, stop_reason)
    return SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=messages)), messages


async def test_ai_refine_only_accepts_values_present_on_the_site():
    data = extract([Page("https://samlee.dev/", "home", sites.SPA_RENDERED)], "https://samlee.dev/")
    data.professional_title = None
    data.location = None
    data.country = None
    parsed = llm.AIExtraction(
        is_personal_portfolio=True,
        reason="One person's work.",
        full_name="Samuel Leeson",  # not on the page: must be rejected
        professional_title="Data Scientist",
        location="Toronto, Canada",
        years_experience=15,  # not stated: must be rejected
        skills=["PyTorch", "Kubernetes"],  # Kubernetes is not on the page
        education=["PhD, MIT"],  # not on the page
    )
    client, messages = _fake_client(parsed)
    result = await llm.refine(data, api_key="k", model="claude-opus-5-5", client=client)
    assert result.applied and result.is_personal_portfolio is True
    assert data.full_name == "Sam Lee"
    assert data.professional_title == "Data Scientist"
    assert data.location == "Toronto, Canada" and data.country == "Canada"
    assert data.years_experience is None and data.education == []
    assert "Kubernetes" not in data.skills
    assert messages.calls[0]["fallbacks"] == "default" and messages.calls[0]["output_format"] is llm.AIExtraction

    refused_client, _ = _fake_client(None, stop_reason="refusal")
    refused = await llm.refine(data, api_key="k", model="claude-haiku-5-5", client=refused_client)
    assert not refused.applied and "declined" in refused.error


def test_intro_verbs_and_passing_mentions_are_not_names_or_locations():
    html = (
        "<html><head><title>overreacted</title></head><body><h1>What I'm Doing now</h1>"
        "<p>I'm Building things. Last year I spoke at a conference in Japan and travelled from Japan to Peru.</p>"
        "</body></html>"
    )
    data = extract([Page("https://blog.example.dev/", "home", html)], "https://blog.example.dev/")
    assert data.full_name is None and data.country is None and data.location is None

    html = "<html><body><p>Hi, I'm Ana. I'm a frontend developer from Lisbon, Portugal.</p></body></html>"
    data = extract([Page("https://ana.example.dev/", "home", html)], "https://ana.example.dev/")
    assert data.full_name == "Ana" and data.location == "Lisbon, Portugal" and data.country == "Portugal"
