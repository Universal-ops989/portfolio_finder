# API reference

Base URL: `http://localhost:8000`. All request and response bodies are JSON unless noted.
Interactive documentation with full schemas is served by the backend at `/docs` (Swagger UI) and `/redoc`; the OpenAPI document is at `/openapi.json`.

Errors use standard HTTP status codes with a body of `{"detail": "message"}` (or a list of validation errors for `422`).

## System

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Liveness check and number of running jobs |
| GET | `/api/meta/options` | Reference data for the search form: countries, skills, roles, portfolio types, requirable fields, providers |
| GET | `/api/stats` | Dashboard statistics: totals, results by country and role, score distribution, 14-day timeline, recent jobs |

## Settings

| Method | Path | Description |
|---|---|---|
| GET | `/api/settings` | Current settings. Secrets are returned only as `{configured, hint, source}` |
| PUT | `/api/settings` | Partial update. For `brave_api_key`, `serper_api_key`, `github_api_key`, `anthropic_api_key`: send a value to store it, `""` to delete it, omit to keep it |
| POST | `/api/settings/test-search` | Runs one query against the provider to verify the key. Body: `{"provider": "brave" \| "serper" \| "github", "query": "..."}` (both optional) |

Settings fields: `search_provider`, `max_results` (1–5000), `max_concurrency` (1–32), `request_delay` seconds (0–60), `request_timeout` seconds (2–120), `retry_limit` (0–6), `min_score` (0–100), `excluded_domains`, `max_pages_per_site` (1–20), `use_browser`, `collect_phone`, `ai_enabled`, `ai_model`.

## Jobs

A job is either a search (`source: "search"`) or a URL import (`source: "import"`).
Statuses: `pending`, `running`, `paused`, `stopped`, `completed`, `failed`.

| Method | Path | Description |
|---|---|---|
| POST | `/api/jobs/preview` | Body: search criteria. Returns the generated queries without running them |
| POST | `/api/jobs` | Body: `{"criteria": {...}, "name": "...", "start": true}`. Creates and starts a search |
| GET | `/api/jobs?limit=&offset=` | Jobs, newest first, each with a `progress` object |
| GET | `/api/jobs/{id}` | One job |
| GET | `/api/jobs/{id}/logs?limit=` | Activity log |
| GET | `/api/jobs/{id}/sites?status=&limit=&offset=` | Queue entries; `status` is a comma-separated list of `queued,processing,done,failed,skipped` |
| POST | `/api/jobs/{id}/start` | Start a pending job |
| POST | `/api/jobs/{id}/pause` | Pause (sites in flight finish first) |
| POST | `/api/jobs/{id}/resume` | Resume a paused, stopped, failed or interrupted job from its checkpoint |
| POST | `/api/jobs/{id}/stop` | Stop; unfinished sites return to the queue |
| POST | `/api/jobs/{id}/retry-failed` | Re-queue failed sites (not ones skipped for access restrictions) |
| POST | `/api/jobs/{id}/continue` | New job with the same criteria, to fetch the next batch. Starts at the finished job's checkpoint while result pages are unread; otherwise appends the next 50 query variations (cities of the state, more phrasings and hosts) not run yet. `409` when every page and every variation has been read |
| POST | `/api/jobs/{id}/rerun` | New job with the same criteria, from the first page |
| DELETE | `/api/jobs/{id}` | Delete the job and its queue. Extracted portfolios are kept |
| GET | `/api/jobs/{id}/events` | Server-Sent Events stream (see below) |

### Search criteria

```json
{
  "titles": ["Software Engineer"],
  "keywords": [],
  "skills": ["React", "Python", "Node.js"],
  "countries": ["United States"],
  "state": null,
  "city": null,
  "min_years_experience": null,
  "portfolio_types": ["personal", "github_pages", "vercel", "netlify", "other_hosts"],
  "website_domain": null,
  "max_results": 1000,
  "auto_continue": false,
  "required_fields": ["business_email"],
  "excluded_keywords": ["agency"],
  "excluded_domains": ["example.com"],
  "min_score": null,
  "provider": null
}
```

Either describe who to find (`titles`, `keywords` or `skills`) or where (`countries`, `state` or `city`); one of the two is enough. `provider` is `brave`, `serper`, `github` or `null` for the configured default. With `auto_continue`, a search that has read every query before reaching `max_results` appends the next variations of its criteria (as `POST /api/jobs/{id}/continue` would) and keeps going, until `max_results` is reached, no variation is left, or two batches in a row find no new website. `POST /api/jobs/preview` then also returns `more_variations`, and `max_api_requests` includes them. `required_fields` may contain `full_name`, `professional_title`, `location`, `skills`, `projects`, `github`, `linkedin`, `business_email`, `business_phone`, `resume_url`.

### Progress object

```json
{
  "job_id": 1, "status": "running", "phase": "discovering",
  "current_query": "\"Software Engineer\" \"portfolio\" \"United States\"",
  "current_sites": ["https://example.dev/"],
  "queries_total": 15, "query_index": 2,
  "discovered": 120, "processed": 80, "succeeded": 70, "failed": 6, "skipped": 4,
  "remaining": 40, "valid": 55, "duplicates": 12, "filtered": 31,
  "percent": 8.0, "elapsed_seconds": 95.2, "error": null
}
```

### Event stream

`GET /api/jobs/{id}/events` responds with `text/event-stream`:

| Event | Data |
|---|---|
| `snapshot` | `{"progress": {...}, "logs": [...]}` sent once on connect |
| `progress` | A progress object |
| `log` | `{"id", "ts", "level": "info" \| "success" \| "warning" \| "error", "message"}` |
| `site` | `{"id", "url", "status": "done" \| "failed" \| "skipped", "error", "portfolio": {"id", "name", "title", "score", "is_portfolio"} \| null}` |

A comment line is sent every 15 seconds to keep the connection open.

## Portfolios

| Method | Path | Description |
|---|---|---|
| GET | `/api/portfolios` | Paginated list. See query parameters below |
| GET | `/api/portfolios/facets` | Distinct countries, skills, roles and jobs for filter controls |
| GET | `/api/portfolios/{id}` | Full record including projects, education, score breakdown and the source page of each field |
| PATCH | `/api/portfolios/{id}` | Partial update; send only what changes. `favorite`, or a manual correction of `full_name`, `professional_title`, `country`, `location`, `experience`, `years_experience`, `business_email`, `business_phone`, `github`, `linkedin`, `contact_page`, `resume_url`, `skills`, `education`. `null` or `""` clears a field. Corrected fields are listed in `edited_fields` and are kept when the site is re-scraped; the match score is not recalculated |
| DELETE | `/api/portfolios/{id}` | Delete one record |
| POST | `/api/portfolios/bulk` | Body: `{"ids": [1, 2], "action": "delete" \| "favorite" \| "unfavorite"}` |
| POST | `/api/portfolios/dedupe` | Remove records that share a GitHub profile, LinkedIn profile or email; the best record of each group is kept |
| POST | `/api/portfolios/{id}/rescrape` | Queue a fresh scrape of one site |

Query parameters for `GET /api/portfolios`:

| Parameter | Meaning |
|---|---|
| `page`, `page_size` | Pagination (page size up to 200) |
| `sort`, `order` | `match_score`, `full_name`, `professional_title`, `country`, `location`, `years_experience`, `scraped_at`, `portfolio_url`, `website_status`, `business_email`, `business_phone`; `asc` or `desc` |
| `q` | Text search over name, title, URL, location, country, email, skills, experience |
| `location` | Text matched against the stated location or country (city, state, region) |
| `countries`, `roles`, `skills` | Repeatable. Countries and roles match any; every listed skill must be present. `countries=Unknown` matches records without a country |
| `min_score`, `max_score` | Score range |
| `validity` | `valid` (default), `rejected` or `all` |
| `favorite`, `has_email`, `has_phone`, `has_github`, `has_linkedin`, `has_resume` | Booleans |
| `website_status` | `active` or `unavailable` |
| `job_id` | Only records from one job |

## Import

| Method | Path | Description |
|---|---|---|
| POST | `/api/import/parse` | `multipart/form-data` with any number of `files` (CSV, XLSX, TXT, JSON, PDF, DOCX; 20 MB each) and an optional `text` field. Returns the URLs found, one entry per website, labelled `new`, `existing` or `excluded`. Nothing is queued |
| POST | `/api/import/start` | Body: `{"urls": ["https://..."], "name": "...", "rescrape_existing": false}`. Creates and starts an import job |

## Export

`POST /api/export` returns a file download.

```json
{
  "format": "xlsx",
  "scope": "filtered",
  "ids": [],
  "filters": {"validity": "valid", "countries": ["Canada"], "min_score": 70},
  "sort": "match_score",
  "order": "desc"
}
```

- `format`: `xlsx`, `csv`, `json` or `txt`
- `scope`: `all` (every valid portfolio), `filtered` (uses `filters`, same fields as the list endpoint) or `selected` (uses `ids`)
- The Excel workbook has a `Portfolios` sheet and a `Failed` sheet listing websites that could not be scraped.
- The response header `X-Export-Count` holds the number of exported records.
