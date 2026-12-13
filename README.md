# Portfolio Finder

Portfolio Finder discovers personal portfolio websites through search APIs, scrapes their public pages, extracts structured professional information, scores each site against your search, and exports the results.

- **Search**: describe who you are looking for (titles, stack, country, state, city, hosting type). Queries are generated and run automatically through GitHub's public API (free, no key), the Brave Search API or Serper.
- **Scrape**: each discovered site is visited politely (robots.txt, rate limits, retries). JavaScript-only sites are rendered with Playwright.
- **Extract**: name, title, location, skills, experience, education, projects, GitHub, LinkedIn, contact page, business email, business phone and resume link, each with the page it came from.
- **Classify**: a 0–100 relevance score with a visible breakdown separates real portfolios from agencies, templates, tutorials and job listings.
- **Review and export**: a dashboard with live progress, a filterable results table, and export to Excel, CSV, JSON or text.

## Contents

- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Running with Docker](#running-with-docker)
- [Configuration](#configuration)
- [Using the application](#using-the-application)
- [How it works](#how-it-works)
- [Responsible scraping](#responsible-scraping)
- [Command line](#command-line)
- [Tests](#tests)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)

## Requirements

| Tool | Version |
|---|---|
| Python | 3.11 or newer |
| Node.js | 20 or newer |
| A search API key (optional) | Not needed with the GitHub provider. [Serper](https://serper.dev) and the [Brave Search API](https://api-dashboard.search.brave.com) need a key |

Works on Windows, macOS and Linux. SQLite is used by default, so no database server is needed for local use.

## Quick start

**Windows, one click:** double-click `start.bat` in the project folder. It sets everything up on the first run (Python environment, packages, Chromium, frontend packages), starts the backend and the dashboard in two windows and opens <http://localhost:3001>. The backend runs on port 8001; both ports can be changed at the top of the file. Close the two windows to stop the app.

Or start each part by hand:

### 1. Backend

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium        # optional: enables JavaScript-rendered sites
uvicorn app.main:app --port 8000
```

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium        # optional: enables JavaScript-rendered sites
uvicorn app.main:app --port 8000
```

The database is created and migrated on first start. API documentation is at <http://localhost:8000/docs>.

### 2. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3001>.

If the backend runs somewhere other than `http://localhost:8000`, create `frontend/.env.local` with `NEXT_PUBLIC_API_URL=http://your-host:port` and add the frontend's address to `CORS_ORIGINS` on the backend.

### 3. Choose a search provider

Open **Settings** and pick a provider, or choose one per search on the **New Search** page.

| Provider | Cost | Finds |
|---|---|---|
| GitHub | Free, no key | Developers who have a personal site on GitHub Pages or linked from a repository |
| Serper | Key required; new accounts include free searches | Any portfolio that Google has indexed |
| Brave Search API | Key and payment card required | Any portfolio that Brave has indexed |

For Serper or Brave, paste the key on the Settings page, save, and press **Test**.

#### Searching with GitHub

- **With a location** (city, state or country): finds developers whose GitHub profile location matches and who use the selected stack, then scrapes each one's `<username>.github.io` site. The most specific place is used: city, then state or province, then countries.
- **Without a location**: finds repositories described as portfolios in the selected languages and scrapes the websites they link to.
- Skills are translated to GitHub languages where possible (React to JavaScript, Django to Python, and so on).
- GitHub allows 10 anonymous searches a minute, so a page of 50 developers takes about 45 seconds. A free personal access token with no scopes (entered on the Settings page) triples that and also picks up the website listed on each profile.

## Running with Docker

```bash
cp .env.example .env        # optional: set SECRET_KEY and API keys
docker compose up --build
```

This starts PostgreSQL, the backend on port 8000 and the dashboard on port 3001. Set `INSTALL_BROWSER=false` in `.env` to skip Chromium and build a much smaller backend image (static HTML only).

## Configuration

Environment variables (see [.env.example](.env.example)). The backend reads `.env` from the repository root or from `backend/`.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite file in `backend/data/` | For PostgreSQL: `postgresql+psycopg://user:password@host:5432/dbname` |
| `SECRET_KEY` | generated into `backend/data/secret.key` | Derives the key that encrypts stored API keys. Set it explicitly in production and keep it stable |
| `CORS_ORIGINS` | `http://localhost:3001,http://127.0.0.1:3001` | Origins allowed to call the API |
| `BRAVE_API_KEY`, `SERPER_API_KEY`, `GITHUB_API_KEY`, `ANTHROPIC_API_KEY` | empty | Optional fallbacks. Keys saved on the Settings page take precedence |
| `USER_AGENT` | `PortfolioFinderBot/1.0 (+repository URL)` | Sent with every request and matched against robots.txt |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend URL used by the browser (frontend, build time) |

Everything else is changed at runtime on the **Settings** page and stored in the database:

| Setting | Default | Notes |
|---|---|---|
| Search provider | Brave | GitHub (no key), Serper or Brave Search API |
| Maximum results | 100 | Default for new searches (1–5,000) |
| Maximum concurrent requests | 5 | Sites scraped in parallel |
| Request delay | 1 s | Between requests to the same site. A longer `Crawl-delay` in robots.txt is honoured, up to 20 s |
| Request timeout | 15 s | |
| Retry limit | 2 | For timeouts, connection errors and 5xx / 429 responses |
| Pages per website | 6 | Home plus about, projects, experience, resume, skills, contact |
| Minimum relevance score | 50 | Sites below it are stored but not counted as valid portfolios |
| Excluded domains | none | Never scraped |
| Render JavaScript websites | on | Uses Playwright when a site returns an empty shell |
| Collect published phone numbers | on | Stores a number only when the owner published it for contact |
| AI-assisted extraction | off | Optional; needs an Anthropic API key |

API keys are encrypted at rest and never returned to the browser; the UI shows only whether a key is configured and its last four characters.

## Using the application

| Page | Purpose |
|---|---|
| Overview | Totals, results by country and role, score distribution, recent jobs |
| New Search | Search criteria, preview of the generated queries, start |
| Live Scraping | Real-time progress, activity log, pause / resume / stop / retry failed |
| Portfolio Database | Sort, search, filter (country, city / state, role, stack, score), select, favourite, de-duplicate, export; click a row for details, or the pencil to fill in or correct a record by hand |
| Saved Portfolios | Starred portfolios |
| Search History | Past searches and imports; resume or re-run them |
| Import Files | Upload CSV, Excel, TXT, JSON, PDF or DOCX files, or paste URLs |
| Export Data | Download Excel, CSV, JSON or text |
| Settings | Provider, API keys, scraping limits, AI option |

Jobs survive restarts: if the backend stops while a job is running, the job is marked *paused* at startup and continues from its checkpoint when you press **Resume**.

A search stops when it reaches its maximum number of websites or when every result page of its queries has been read. **Continue search** (on the Live Scraping page and in Search History) then starts a new job with the same conditions:

- If result pages are still unread, it starts from where the previous job stopped, without re-reading earlier pages.
- If every page has been read, it runs the next 50 variations of the same conditions that no earlier query covered: the cities of the requested state ("Brooklyn, NY") or the states of the requested country, more phrasings, and more hosting sites when *Other hosts* is selected. With the GitHub provider, the location search is split by language and by city.

Websites already found by earlier jobs are skipped, so you can press **Continue search** again on each new job until it reports that every variation has been run. A state search such as *New York* has well over a thousand variations.

To skip the pressing, switch on **Auto-continue until the maximum** on the New Search page. When the search has read every query before reaching its maximum, it adds the next variations to the same job by itself and keeps going. It stops at the maximum, when no variation is left, or when two batches of variations in a row found no new website (to avoid spending API requests for nothing; **Continue search** still picks up from there). The query preview shows how many variations may run and the resulting maximum number of API requests.

Websites already in the database, and websites an earlier job could not reach or was not allowed to read, are counted as duplicates and are not queued again by later searches. Use **Retry failed** on the original job to try unreachable sites again. To refresh one, open it and press **Re-scrape**, or import its URL with *Re-scrape websites already in the database* ticked.

## How it works

```
frontend (Next.js)  ── REST + Server-Sent Events ──>  backend (FastAPI)
                                                        │
        ┌───────────────────────────────────────────────┼─────────────────────────────┐
        │                                               │                             │
  search providers                              job manager (asyncio)           import / export
  Brave, Serper                                 checkpoints, pause/resume       pandas, openpyxl
        │                                               │
  query builder ─> discovery filter ─> queue ─> fetcher ─> crawler ─> extractor ─> classifier ─> database
                   (job boards, templates,      robots.txt  key pages  BeautifulSoup  0–100 score  SQLite /
                    duplicates removed)         rate limit  Playwright  optional AI                PostgreSQL
```

| Module | Location |
|---|---|
| Frontend dashboard | `frontend/src` |
| REST API | `backend/app/api` |
| Search provider service | `backend/app/services/search` |
| URL discovery | `backend/app/services/query_builder.py`, `discovery.py`, `url_utils.py` |
| Scraping engine | `backend/app/services/scraper` (asyncio + HTTPX, Playwright), `backend/app/scrapy_crawler.py` (Scrapy, CLI) |
| Data extraction | `backend/app/services/extractor.py`, `lexicon.py`, `geo.py`, `llm.py` |
| Portfolio classification | `backend/app/services/classifier.py` |
| Background job queue | `backend/app/services/jobs.py` |
| Database layer | `backend/app/models.py`, `database.py`, `backend/migrations` |
| Import and export | `backend/app/services/importer.py`, `exporter.py` |

### Relevance score

The score is the sum of eight components, minus penalties:

| Component | Points | Evidence |
|---|---|---|
| Introduction | 12 | A person's name and a first-person introduction |
| Professional title | 12 | A stated role |
| Skills | 12 | Technologies named on the site |
| Projects | 14 | A project section and the number of projects |
| About | 10 | An about section or page |
| Experience | 10 | Work history, resume link, stated years or education |
| Profile links | 10 | GitHub, LinkedIn, contact details |
| Relevance | 20 | Match with the searched titles, skills, location and keywords |

Penalties apply for template or placeholder content, company voice ("we", "our team"), commercial or job-listing content, excluded keywords, very thin content, and pages not written in the first person.

90–100 is an excellent match, 70–89 strong, 50–69 moderate, below 50 low relevance. The full breakdown is shown on each portfolio's **Match score** tab.

### Data that is collected

Only information published on the site itself: name, title, location, skills, experience, education, projects, GitHub and LinkedIn links, contact page, an email address and a phone number the owner published for contact, and a resume link. Fields that are not found stay empty; nothing is inferred. Street addresses and credentials are never collected.

A phone number is stored only when the site presents it as a way to get in touch: a call link (`tel:`) or a number labelled phone, tel, mobile, call or WhatsApp on the home, about or contact page. Other digit sequences are ignored. Turn **Collect published phone numbers** off on the Settings page to skip phone numbers entirely.

The optional AI step can fill gaps, but a value is accepted only if it appears verbatim in the scraped text.

## Responsible scraping

- robots.txt is fetched for every site and obeyed, including `Crawl-delay`. There is no setting to turn this off.
- Requests identify themselves with a descriptive `User-Agent`.
- Pages behind logins, CAPTCHAs or bot-protection challenges are recorded as *skipped* and never retried or bypassed.
- Only a handful of pages per site are requested, one at a time, with a delay between them.
- Requests to private, loopback and link-local addresses are refused, including after redirects.

You are responsible for using the collected data in line with the law that applies to you (for example GDPR or CCPA), with each website's terms, and with your search API provider's terms. Phone numbers and email addresses are personal data; calling or messaging people who did not ask for it is restricted in many countries.

## Command line

Run from `backend/` with the virtual environment active.

```bash
# Scrape sites with the built-in engine and print the extracted records
python -m app.cli scrape https://example.dev https://another.dev

# Bulk-crawl a file of URLs with Scrapy and store the results in the database
python -m app.cli crawl urls.txt --save

# Database migrations (applied automatically at startup)
alembic upgrade head
alembic revision --autogenerate -m "describe the change"
```

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

The suite runs without network access: search providers and websites are simulated. It covers URL handling, query generation, result filtering, fetching rules (robots.txt, retries, challenges, redirects), extraction, classification, the job lifecycle (pause, resume, stop, retry, restart recovery), every import and export format, and the REST API.

```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

## Project structure

```
backend/
  app/
    api/            REST endpoints (jobs, portfolios, stats, import, export, settings)
    services/       search, discovery, scraping, extraction, classification, jobs, import, export
    cli.py          command-line entry point
    scrapy_crawler.py
    config.py  database.py  models.py  security.py  main.py
  migrations/       Alembic revisions
  tests/
  requirements.txt  requirements-dev.txt  Dockerfile
frontend/
  src/app/          one folder per page
  src/components/   shell, table, detail panel, charts, shared UI
  src/lib/          API client, formatting, live-events hook
  package.json  Dockerfile
docs/API.md         endpoint reference
docker-compose.yml  .env.example
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Cannot reach the backend" in the dashboard | Start the backend, or set `NEXT_PUBLIC_API_URL` to its address and restart `npm run dev` |
| Requests blocked by CORS | Add the dashboard's origin to `CORS_ORIGINS` and restart the backend |
| Port 8000 or 3001 is already in use | `uvicorn app.main:app --port 8010` and `NEXT_PUBLIC_API_URL=http://localhost:8010`; `npm run dev -- -p 3010` and add `http://localhost:3010` to `CORS_ORIGINS` |
| "No API key is configured" | Switch the provider to GitHub, or add a Serper or Brave key on the Settings page |
| "rate limit or quota reached" | The search plan's quota is used up; wait or upgrade, then resume the job |
| "Playwright browser is not available" in the log | Run `playwright install chromium` in the backend environment, or switch the setting off |
| Stored API keys stopped working | `SECRET_KEY` (or `backend/data/secret.key`) changed. Enter the keys again |
| Site preview stays blank | The site forbids being embedded. Use **Visit site** |

## Known limitations

- The job queue runs inside the backend process, so the backend must run as a single worker.
- Extraction is rule-based and tuned for English-language sites; unusual layouts can leave fields empty. The optional AI step improves coverage.
- Search APIs limit how deep each query can be paged (about 200 results per query on Brave, 100 on Serper). Large targets are reached by running many generated queries, not by paging one query deeply.
- `npm run dev` and `npm run build` use webpack. The Turbopack build crashed on the Windows machine this was developed on.
- The Docker setup and PostgreSQL have not been exercised in this repository's automated tests, which run on SQLite.
