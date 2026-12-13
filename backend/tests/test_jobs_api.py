import asyncio
import io
import json

import httpx
import pytest
from openpyxl import Workbook, load_workbook

from app.api.jobs import next_queries
from app.models import JobLog, JobStatus, SearchJob
from app.services.jobs import manager
from app.services.query_builder import CONTINUE_BATCH
from app.services.scraper.fetcher import Fetcher
from app.services.search import SearchError, SearchResult
from tests.fixtures.sites import FakeWeb

_real_sleep = asyncio.sleep


async def _no_sleep(_seconds):
    await _real_sleep(0)


class FakeProvider:
    label = "Fake Search"
    page_size = 4
    max_pages = 3

    def __init__(self, pages: dict[int, list[SearchResult]], fail: SearchError | None = None):
        self.pages, self.fail, self.calls, self.closed = pages, fail, [], False

    async def search(self, query, page=0, country_code=None):
        self.calls.append((query, page, country_code))
        if self.fail:
            raise self.fail
        return self.pages.get(page, []) if len(self.calls) <= len(self.pages) else []

    async def aclose(self):
        self.closed = True


RESULTS = {
    0: [
        SearchResult("https://janedoe.dev/about", "Jane Doe - Full Stack Developer", "Portfolio"),
        SearchResult("https://www.linkedin.com/in/jane", "Jane Doe | LinkedIn", ""),
        SearchResult("https://acme.agency/", "Acme Digital", "We build websites"),
        SearchResult("https://janedoe.dev/projects", "Projects - Jane Doe", ""),
    ],
    1: [
        SearchResult("https://template.dev/", "John Doe", ""),
        SearchResult("https://down.dev/", "Down Site", ""),
        SearchResult("https://blocked.dev/", "Blocked Person", ""),
        SearchResult("https://blog.x.dev/post", "10 Best Developer Portfolio Examples", ""),
    ],
}
CRITERIA = {"titles": ["Full Stack Developer"], "countries": ["United States"], "skills": ["React"], "max_results": 50}


@pytest.fixture()
async def api(db_url, monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    web = FakeWeb()
    provider = FakeProvider(RESULTS)
    monkeypatch.setattr(manager, "provider_factory", lambda name, key: provider)
    monkeypatch.setattr(
        manager,
        "fetcher_factory",
        lambda settings: Fetcher(transport=web.transport(), request_delay=0, retry_limit=1, user_agent="PortfolioFinderBot/1.0"),
    )
    manager.recover()
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        await client.put("/api/settings", json={"brave_api_key": "test-key-12345678", "use_browser": False, "max_concurrency": 3})
        client.web, client.provider = web, provider
        yield client
    await manager.shutdown()


async def wait_for(client, job_id, statuses=(JobStatus.COMPLETED, JobStatus.FAILED), timeout=10.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        job = (await client.get(f"/api/jobs/{job_id}")).json()
        if job["status"] in statuses:
            return job
        await _real_sleep(0.02)
    raise AssertionError(f"job {job_id} did not reach {statuses}: {job['status']}")


async def test_search_job_end_to_end(api):
    preview = (await api.post("/api/jobs/preview", json=CRITERIA)).json()
    assert preview["provider_configured"] and '"Full Stack Developer" "portfolio" "United States"' in preview["queries"]

    events = manager.bus.subscribe(1)
    created = await api.post("/api/jobs", json={"criteria": CRITERIA})
    assert created.status_code == 201
    job = await wait_for(api, created.json()["id"])
    progress = job["progress"]

    assert job["status"] == "completed" and progress["phase"] == "done" and progress["percent"] == 100
    assert progress["discovered"] == 5  # janedoe, acme, template, down, blocked
    assert progress["duplicates"] == 1  # second janedoe.dev result
    assert progress["filtered"] == 2  # linkedin + "best portfolio examples"
    assert progress["succeeded"] == 3 and progress["failed"] == 1 and progress["skipped"] == 1
    assert progress["valid"] == 1 and progress["remaining"] == 0
    assert api.provider.calls[0][2] == "US" and api.provider.closed

    kinds = set()
    while not events.empty():
        kinds.add(events.get_nowait()["event"])
    assert kinds == {"log", "progress", "site"}

    listing = (await api.get("/api/portfolios")).json()
    assert listing["total"] == 1 and listing["items"][0]["full_name"] == "Jane Doe"
    assert listing["items"][0]["match_score"] >= 90 and listing["items"][0]["country"] == "United States"
    everything = (await api.get("/api/portfolios", params={"validity": "all", "sort": "match_score", "order": "asc"})).json()
    assert everything["total"] == 3 and everything["items"][-1]["full_name"] == "Jane Doe"

    detail = (await api.get(f"/api/portfolios/{listing['items'][0]['id']}")).json()
    assert detail["projects"] and detail["score_breakdown"]["components"]["relevance"]["score"] > 0
    assert detail["sources"]["business_email"].startswith("https://janedoe.dev")

    sites = (await api.get(f"/api/jobs/{job['id']}/sites", params={"status": "failed,skipped"})).json()
    assert {s["url"]: s["status"] for s in sites["items"]} == {"https://down.dev/": "failed", "https://blocked.dev/": "skipped"}
    logs = (await api.get(f"/api/jobs/{job['id']}/logs")).json()
    assert any("Discovery finished" in entry["message"] for entry in logs)

    stats = (await api.get("/api/stats")).json()
    assert stats["totals"] == {
        "discovered": 5, "scraped": 3, "valid_portfolios": 1, "rejected": 2, "duplicates": 1, "failed": 2,
        "average_score": float(listing["items"][0]["match_score"]), "saved": 0, "jobs": 1,
    }
    assert stats["by_country"] == [{"label": "United States", "count": 1}]
    assert stats["by_role"] == [{"label": "Full Stack Developer", "count": 1}]

    # A second identical search finds nothing new: everything is a known duplicate.
    api.provider.calls.clear()
    rerun = await api.post(f"/api/jobs/{job['id']}/rerun")
    again = await wait_for(api, rerun.json()["id"])
    assert again["progress"]["duplicates"] >= 3 and again["progress"]["succeeded"] == 0


async def test_filters_favorites_bulk_and_export(api):
    job = await wait_for(api, (await api.post("/api/jobs", json={"criteria": CRITERIA})).json()["id"])
    jane = (await api.get("/api/portfolios")).json()["items"][0]

    async def count(**params):
        return (await api.get("/api/portfolios", params={"validity": "all", **params})).json()["total"]

    assert await count(q="jane") == 1 and await count(q="100%") == 0
    assert await count(skills=["react", "typescript"]) == 1 and await count(skills=["react", "cobol"]) == 0
    assert await count(countries=["United States"]) == 1 and await count(countries=["Unknown"]) == 2
    assert await count(min_score=80) == 1 and await count(max_score=49) == 2
    assert await count(has_email=True) == 1 and await count(has_github=False) == 2
    assert await count(roles=["full stack"]) == 1 and await count(job_id=job["id"]) == 3
    assert await count(validity="rejected") == 2

    assert (await api.patch(f"/api/portfolios/{jane['id']}", json={"favorite": True})).json()["favorite"] is True
    assert await count(favorite=True) == 1
    facets = (await api.get("/api/portfolios/facets")).json()
    assert {"value": "United States", "count": 1} in facets["countries"] and facets["jobs"][0]["value"] == job["id"]

    xlsx = await api.post("/api/export", json={"format": "xlsx", "scope": "all"})
    assert xlsx.status_code == 200 and xlsx.headers["x-export-count"] == "1"
    assert "attachment" in xlsx.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(xlsx.content))
    assert workbook.sheetnames == ["Portfolios", "Failed"]
    sheet = workbook["Portfolios"]
    headers = [c.value for c in sheet[1]]
    assert headers[:3] == ["Full Name", "Professional Title", "Portfolio URL"]
    assert sheet.cell(row=2, column=headers.index("Business Phone") + 1).value == "+15125550100"
    assert sheet[1][0].font.bold and sheet.freeze_panes == "A2" and sheet.auto_filter.ref
    url_cell = sheet.cell(row=2, column=headers.index("Portfolio URL") + 1)
    assert url_cell.value == "https://janedoe.dev/" and url_cell.hyperlink.target == "https://janedoe.dev/"
    assert sheet.column_dimensions["C"].width >= 12
    assert {row[0].value for row in workbook["Failed"].iter_rows(min_row=2)} == {"https://down.dev/", "https://blocked.dev/"}

    csv_text = (await api.post("/api/export", json={"format": "csv", "scope": "filtered", "filters": {"validity": "all"}})).text
    assert csv_text.lstrip("﻿").startswith("Full Name,") and csv_text.count("\n") == 4
    selected = await api.post("/api/export", json={"format": "json", "scope": "selected", "ids": [jane["id"]]})
    payload = json.loads(selected.content)
    assert payload["count"] == 1 and payload["portfolios"][0]["full_name"] == "Jane Doe"
    assert payload["portfolios"][0]["skills"] and payload["portfolios"][0]["business_phone"] == "+15125550100"
    assert await count(has_phone=True) == 1 and await count(q="5125550100") == 1
    txt = (await api.post("/api/export", json={"format": "txt", "scope": "filtered", "filters": {"validity": "rejected"}})).text
    assert "Full Name" not in txt and "Unknown" in txt
    assert (await api.post("/api/export", json={"format": "csv", "scope": "selected"})).status_code == 422

    bulk = await api.post("/api/portfolios/bulk", json={"ids": [jane["id"]], "action": "unfavorite"})
    assert bulk.json() == {"affected": 1} and await count(favorite=True) == 0
    assert (await api.delete(f"/api/portfolios/{jane['id']}")).status_code == 204
    assert await count() == 2


async def test_job_requires_key_and_reports_fatal_search_errors(api):
    assert (await api.post("/api/jobs", json={"criteria": {}})).status_code == 422
    api.provider.fail = SearchError("Fake Search rejected the API key (HTTP 401).", fatal=True)
    job = await wait_for(api, (await api.post("/api/jobs", json={"criteria": CRITERIA})).json()["id"])
    assert job["status"] == "failed" and "rejected the API key" in job["error"]

    await api.put("/api/settings", json={"brave_api_key": ""})
    missing = await api.post("/api/jobs", json={"criteria": CRITERIA})
    assert missing.status_code == 400 and "Settings" in missing.json()["detail"]


async def test_pause_resume_stop_and_persisted_progress(api, monkeypatch):
    gate = asyncio.Event()
    original = Fetcher.fetch

    async def slow_fetch(self, url):
        await gate.wait()
        return await original(self, url)

    monkeypatch.setattr(Fetcher, "fetch", slow_fetch)
    job_id = (await api.post("/api/jobs", json={"criteria": CRITERIA})).json()["id"]
    for _ in range(200):  # wait until discovery queued the sites and workers picked them up
        progress = (await api.get(f"/api/jobs/{job_id}")).json()["progress"]
        if progress["discovered"] == 5 and progress["current_sites"]:
            break
        await _real_sleep(0.01)
    assert progress["discovered"] == 5 and progress["processed"] == 0

    paused = (await api.post(f"/api/jobs/{job_id}/pause")).json()
    assert paused["status"] == "paused"
    assert (await api.post(f"/api/jobs/{job_id}/pause")).status_code == 200
    resumed = (await api.post(f"/api/jobs/{job_id}/resume")).json()
    assert resumed["status"] == "running"

    stopped = (await api.post(f"/api/jobs/{job_id}/stop")).json()
    assert stopped["status"] == "stopped" and stopped["progress"]["remaining"] == 5
    assert not manager.is_active(job_id)
    assert (await api.post(f"/api/jobs/{job_id}/pause")).status_code == 409

    # Continue from the persisted queue: discovery is not repeated.
    calls_before = len(api.provider.calls)
    gate.set()
    await api.post(f"/api/jobs/{job_id}/resume")
    finished = await wait_for(api, job_id)
    assert finished["progress"]["succeeded"] == 3 and finished["progress"]["remaining"] == 0
    assert len(api.provider.calls) == calls_before
    assert (await api.post(f"/api/jobs/{job_id}/resume")).status_code == 409


async def test_recover_marks_interrupted_jobs_resumable(api, db):
    db.add(SearchJob(name="Interrupted", source="search", status=JobStatus.RUNNING, criteria=CRITERIA, queries=["q"], provider="brave"))
    db.commit()
    manager.recover()
    job = (await api.get("/api/jobs")).json()["items"][0]
    assert job["status"] == "paused"
    finished = await wait_for(api, (await api.post(f"/api/jobs/{job['id']}/resume")).json()["id"])
    assert finished["status"] == "completed"


async def test_retry_failed_and_delete(api):
    api.web.flaky_remaining = 99
    started = await api.post("/api/import/start", json={"urls": ["https://flaky.dev", "janedoe.dev"]})
    assert started.status_code == 201
    job = await wait_for(api, started.json()["id"])
    assert job["source"] == "import" and job["progress"]["failed"] == 1 and job["progress"]["succeeded"] == 1

    api.web.flaky_remaining = 0
    retried = (await api.post(f"/api/jobs/{job['id']}/retry-failed")).json()
    assert retried["retried"] == 1
    job = await wait_for(api, job["id"])
    assert job["progress"]["failed"] == 0 and job["progress"]["succeeded"] == 2

    # flaky.dev serves the same person as janedoe.dev: de-duplication keeps one record.
    assert (await api.post("/api/portfolios/dedupe")).json() == {"removed": 1, "groups": 1}
    assert (await api.delete(f"/api/jobs/{job['id']}")).status_code == 204
    assert (await api.get("/api/jobs")).json()["total"] == 0
    assert (await api.get("/api/portfolios")).json()["total"] == 1  # extracted data survives job deletion


def _xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Name", "Site"])
    sheet.append(["Jane", "janedoe.dev"])
    sheet["B3"] = "Sam"
    sheet["B3"].hyperlink = "https://samlee.dev/work"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph("Portfolio: https://docx-person.dev and linkedin https://www.linkedin.com/in/x")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes() -> bytes:
    from pypdf import PdfWriter
    from pypdf.annotations import Link

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_annotation(page_number=0, annotation=Link(rect=(10, 10, 100, 30), url="https://pdf-person.dev/resume"))
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


async def test_import_parses_every_supported_format(api):
    files = [
        ("files", ("urls.txt", b"https://txt-person.dev\njanedoe.dev\nhttps://janedoe.dev/about?utm_source=x\nnot a url", "text/plain")),
        ("files", ("people.csv", b"name;website\nAnn;https://csv-person.dev\nBob;bob.io/portfolio\n", "text/csv")),
        ("files", ("data.json", json.dumps({"people": [{"url": "https://json-person.dev"}, {"site": "http://localhost:3000"}]}).encode(), "application/json")),
        ("files", ("sheet.xlsx", _xlsx_bytes(), "application/octet-stream")),
        ("files", ("resume.docx", _docx_bytes(), "application/octet-stream")),
        ("files", ("resume.pdf", _pdf_bytes(), "application/pdf")),
        ("files", ("archive.zip", b"PK", "application/zip")),
    ]
    parsed = (await api.post("/api/import/parse", files=files, data={"text": "extra-person.dev, https://txt-person.dev"})).json()
    by_name = {f["name"]: f for f in parsed["files"]}
    assert by_name["archive.zip"]["error"].startswith("Unsupported file type")
    assert all(by_name[name]["error"] is None and by_name[name]["urls"] >= 1 for name in by_name if name != "archive.zip")
    new = {item["url"] for item in parsed["items"] if item["status"] == "new"}
    assert new == {
        "https://txt-person.dev/", "https://janedoe.dev/", "https://csv-person.dev/", "https://bob.io/",
        "https://json-person.dev/", "https://samlee.dev/", "https://docx-person.dev/", "https://pdf-person.dev/",
        "https://extra-person.dev/",
    }
    assert [i["reason"] for i in parsed["items"] if i["status"] == "excluded"] == ["excluded domain"]
    assert parsed["counts"]["duplicates_removed"] >= 2 and parsed["counts"]["new"] == 9

    job = await wait_for(api, (await api.post("/api/import/start", json={"urls": ["janedoe.dev"]})).json()["id"])
    assert job["progress"]["valid"] == 1
    again = (await api.post("/api/import/parse", data={"text": "janedoe.dev"})).json()
    assert again["items"][0]["status"] == "existing"
    assert (await api.post("/api/import/start", json={"urls": ["janedoe.dev"]})).status_code == 422
    forced = await api.post("/api/import/start", json={"urls": ["janedoe.dev"], "rescrape_existing": True})
    assert (await wait_for(api, forced.json()["id"]))["progress"]["succeeded"] == 1
    assert (await api.get("/api/portfolios")).json()["total"] == 1


async def test_continue_search_starts_from_the_previous_checkpoint(api, db):
    class Paged:
        label, page_size, max_pages = "Fake Search", 4, 3

        def __init__(self):
            self.calls = []

        async def search(self, query, page=0, country_code=None):
            self.calls.append((query, page))
            return RESULTS.get(page, [])

        async def aclose(self):
            pass

    provider = Paged()
    manager.provider_factory = lambda name, key: provider
    criteria = {**CRITERIA, "max_results": 2}

    first = await wait_for(api, (await api.post("/api/jobs", json={"criteria": criteria})).json()["id"])
    assert first["progress"]["discovered"] == 2 and first["can_continue"] is True
    first_query = first["queries"][0]
    assert provider.calls == [(first_query, 0)]  # page 1 was read completely, then the limit stopped the search

    provider.calls.clear()
    response = await api.post(f"/api/jobs/{first['id']}/continue")
    assert response.status_code == 201 and response.json()["name"].endswith("(continued 1)")
    second = await wait_for(api, response.json()["id"])
    assert provider.calls[0] == (first_query, 1)  # not page 0 again
    assert second["progress"]["discovered"] == 2 and second["can_continue"] is True
    # The limit was hit in the middle of page 2, so the checkpoint stays on it for the next continuation.
    stored = db.get(SearchJob, second["id"])
    assert (stored.query_index, stored.query_page) == (0, 1)

    provider.calls.clear()
    third = await wait_for(api, (await api.post(f"/api/jobs/{second['id']}/continue")).json()["id"])
    assert provider.calls[0] == (first_query, 1) and third["name"].endswith("(continued 2)")
    # Only blocked.dev was still unread. Sites stored as portfolios, and down.dev which an earlier
    # job already failed to reach, are skipped as duplicates rather than queued again.
    assert third["progress"]["discovered"] == 1 and third["progress"]["duplicates"] >= 2

    # Once every query has been read to the end, continuing runs new variations of the same
    # criteria (here: the states of the requested country), after the queries already run.
    exhausted = db.get(SearchJob, third["id"])
    exhausted.query_index = len(exhausted.queries)
    db.commit()
    assert (await api.get(f"/api/jobs/{third['id']}")).json()["can_continue"] is True
    provider.calls.clear()
    fourth = await wait_for(api, (await api.post(f"/api/jobs/{third['id']}/continue")).json()["id"])
    old_queries = exhausted.queries
    new_queries = fourth["queries"][len(old_queries):]
    assert fourth["queries"][: len(old_queries)] == old_queries and len(new_queries) == CONTINUE_BATCH
    assert not {q.lower() for q in new_queries} & {q.lower() for q in old_queries}
    assert provider.calls[0] == (new_queries[0], 0) and '"Alabama"' in new_queries[0]
    assert fourth["criteria"] == first["criteria"]

    # When every variation has been run too, continuing is refused with an explanation.
    done = db.get(SearchJob, fourth["id"])
    done.queries = done.queries + next_queries(done, limit=10**6)
    done.query_index = len(done.queries)
    db.commit()
    assert (await api.get(f"/api/jobs/{fourth['id']}")).json()["can_continue"] is False
    refused = await api.post(f"/api/jobs/{fourth['id']}/continue")
    assert refused.status_code == 409 and "every variation" in refused.json()["detail"]
    imported = await wait_for(api, (await api.post("/api/import/start", json={"urls": ["janedoe.dev"], "rescrape_existing": True})).json()["id"])
    assert imported["can_continue"] is False
    assert (await api.post(f"/api/jobs/{imported['id']}/continue")).status_code == 409


async def test_manual_edits_validate_and_survive_a_rescrape(api):
    await wait_for(api, (await api.post("/api/import/start", json={"urls": ["janedoe.dev"]})).json()["id"])
    jane = (await api.get("/api/portfolios")).json()["items"][0]
    url = f"/api/portfolios/{jane['id']}"
    before = (await api.get(url)).json()
    assert before["edited_fields"] == [] and before["sources"]["business_email"]

    edited = await api.patch(url, json={
        "location": "  Portland,   Oregon ", "business_phone": "(503) 555-0142", "business_email": "",
        "linkedin": "linkedin.com/in/jane-doe", "skills": ["Rust", "rust", " Go "], "years_experience": 12,
        "full_name": before["full_name"],  # unchanged values are not recorded as edits
    })
    assert edited.status_code == 200
    after = edited.json()
    assert after["location"] == "Portland, Oregon" and after["business_phone"] == "(503) 555-0142"
    assert after["business_email"] is None and after["linkedin"] == "https://linkedin.com/in/jane-doe"
    assert after["skills"] == ["Rust", "Go"] and after["years_experience"] == 12
    assert set(after["edited_fields"]) == {"location", "business_phone", "business_email", "linkedin", "skills", "years_experience"}
    assert "business_email" not in after["sources"] and after["match_score"] == before["match_score"]
    listing = (await api.get("/api/portfolios", params={"skills": ["rust"], "location": "oregon"})).json()
    assert listing["total"] == 1

    # A favourite toggle on its own changes nothing else.
    starred = (await api.patch(url, json={"favorite": True})).json()
    assert starred["favorite"] is True and starred["location"] == "Portland, Oregon"

    for bad in ({"business_email": "not-an-email"}, {"business_phone": "12"}, {"github": "not a url"}, {"years_experience": 400}):
        assert (await api.patch(url, json=bad)).status_code == 422

    # Re-scraping refreshes everything except the fields that were corrected by hand.
    job = await wait_for(api, (await api.post(f"{url}/rescrape")).json()["job_id"])
    assert job["progress"]["succeeded"] == 1
    fresh = (await api.get(url)).json()
    assert fresh["location"] == "Portland, Oregon" and fresh["business_email"] is None and fresh["skills"] == ["Rust", "Go"]
    assert fresh["full_name"] == before["full_name"] and fresh["sources"]["full_name"]
    assert "location" not in fresh["sources"]


class _UniquePerQuery:
    """One new website per query (page 1 only), for the queries `answers` accepts."""

    label, page_size, max_pages = "Fake Search", 4, 3

    def __init__(self, answers=lambda query: True):
        self.answers, self.calls, self.seen = answers, [], {}

    async def search(self, query, page=0, country_code=None):
        self.calls.append((query, page))
        if page or not self.answers(query):
            return []
        n = self.seen.setdefault(query, len(self.seen))
        return [SearchResult(f"https://person{n}.dev/", f"Person {n} - Designer", "Portfolio")]

    async def aclose(self):
        pass


def _logs(db, job_id):
    db.expire_all()
    return [row.message for row in db.query(JobLog).filter(JobLog.job_id == job_id)]


async def test_auto_continue_runs_new_variations_until_the_maximum(api, db):
    provider = _UniquePerQuery()
    manager.provider_factory = lambda name, key: provider
    criteria = {"city": "Lagos", "max_results": 10, "auto_continue": True}

    preview = (await api.post("/api/jobs/preview", json=criteria)).json()
    assert len(preview["queries"]) == 6 and preview["more_variations"] == 20

    job = await wait_for(api, (await api.post("/api/jobs", json={"criteria": criteria})).json()["id"])
    # The 6 generated queries found 6 websites; auto-continue added variations to the same job
    # and stopped as soon as the maximum was reached.
    assert job["status"] == "completed" and job["progress"]["discovered"] == 10
    assert len(job["queries"]) == 26 and len(provider.calls) == 10
    assert job["queries"][:6] == preview["queries"]
    assert any("Auto-continue: running 20 more variations" in m for m in _logs(db, job["id"]))

    # Without the option the same search stops after its own queries.
    provider.seen.clear()
    plain = await wait_for(api, (await api.post("/api/jobs", json={"criteria": {**criteria, "auto_continue": False}})).json()["id"])
    assert len(plain["queries"]) == 6 and plain["can_continue"] is True


async def test_auto_continue_gives_up_after_batches_that_find_nothing(api, db):
    from app.services.query_builder import build_queries
    from app.services.criteria import SearchCriteria

    criteria = {"state": "New York", "max_results": 500, "auto_continue": True}
    first = set(build_queries(SearchCriteria(**criteria), "brave"))
    provider = _UniquePerQuery(answers=lambda query: query in first)
    manager.provider_factory = lambda name, key: provider

    job = await wait_for(api, (await api.post("/api/jobs", json={"criteria": criteria})).json()["id"])
    assert job["status"] == "completed" and job["progress"]["discovered"] == len(first)
    # Two batches of variations found nothing new, so no third batch was added.
    assert len(job["queries"]) == len(first) + 2 * CONTINUE_BATCH
    assert any("Auto-continue stopped" in m for m in _logs(db, job["id"]))
    # Manual Continue search is still offered for the remaining variations.
    assert job["can_continue"] is True
