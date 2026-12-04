"""GitHub public API as a free discovery source (https://docs.github.com/en/rest/search).

No API key is required. Two kinds of query are understood:

    users: type:user location:"Lisbon" language:"Python"
        Finds developers by location and language, then looks up each one's
        personal site: their `<login>.github.io` repository and, when a token
        is configured, the website on their profile.

    repos: portfolio in:name,description,topics language:"TypeScript"
        Finds portfolio repositories and returns the website each one links to.

Unauthenticated use is limited by GitHub to 10 searches per minute. A free
personal access token (no scopes needed) raises that to 30 per minute and
also enables profile-website lookups.
"""
import asyncio
import time

import httpx

from app.config import get_config
from app.services.search.base import SearchError, SearchProvider, SearchResult

_MAX_QUERY_CHARS = 240
_SHORT_WAIT_SECONDS = 75


class GitHubSearchProvider(SearchProvider):
    name = "github"
    label = "GitHub"
    requires_key = False
    api = "https://api.github.com"
    page_size = 50
    max_pages = 10

    def __init__(self, api_key: str = "", **kwargs):
        super().__init__(api_key, **kwargs)
        self.min_interval = 2.1 if api_key else 6.2
        self.exhausted: bool | None = None

    # The generic request/parse hooks are not used; `search` is implemented directly.
    async def _request(self, query, page, country_code):  # pragma: no cover
        raise NotImplementedError

    def _parse(self, payload):  # pragma: no cover
        raise NotImplementedError

    async def _get(self, path: str, params: dict | None = None, *, paced: bool = True) -> dict:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": get_config().user_agent,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        last = "GitHub request failed."
        for attempt in range(self.max_attempts):
            async with self._lock:
                if paced:
                    wait = self.min_interval - (time.monotonic() - self._last_call)
                    if wait > 0:
                        await asyncio.sleep(wait)
                try:
                    response = await self._client.get(f"{self.api}{path}", params=params, headers=headers)
                except httpx.HTTPError as exc:
                    last = f"GitHub request failed: {exc.__class__.__name__}"
                    response = None
                finally:
                    if paced:
                        self._last_call = time.monotonic()
            if response is None:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            status = response.status_code
            if status == 401:
                raise SearchError("GitHub rejected the token (HTTP 401).", fatal=True)
            if status in (403, 429):
                retry_after = response.headers.get("retry-after", "")
                reset = response.headers.get("x-ratelimit-reset", "")
                if retry_after.isdigit():
                    wait = float(retry_after)
                elif response.headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
                    wait = max(0.0, int(reset) - time.time())
                else:
                    wait = 30.0
                if wait <= _SHORT_WAIT_SECONDS:
                    await asyncio.sleep(wait + 1)
                    last = "GitHub rate limit reached."
                    continue
                hint = "" if self.api_key else " Adding a free GitHub token in Settings raises the limits."
                raise SearchError(
                    f"GitHub rate limit reached; it resets in about {int(wait // 60) + 1} minutes. "
                    f"Resume the job then.{hint}",
                    fatal=True,
                )
            if status == 422:
                raise SearchError("GitHub could not run this query (HTTP 422).")
            if status == 404:
                return {}
            if status >= 500:
                last = f"GitHub returned HTTP {status}."
                await asyncio.sleep(2.0 * (attempt + 1))
                continue
            if status >= 400:
                raise SearchError(f"GitHub returned HTTP {status}.")
            try:
                return response.json()
            except ValueError as exc:
                raise SearchError("GitHub returned an unreadable response.") from exc
        raise SearchError(last, fatal="rate limit" in last)

    async def search(self, query: str, page: int = 0, country_code: str | None = None) -> list[SearchResult]:
        self.exhausted = None
        if page >= self.max_pages:
            self.exhausted = True
            return []
        mode, separator, rest = query.partition(":")
        if separator and mode.strip().lower() == "users":
            return await self._search_users(rest.strip(), page)
        return await self._search_repos(rest.strip() if separator and mode.strip().lower() == "repos" else query, page)

    # -- repositories ----------------------------------------------------------

    @staticmethod
    def _site_of(repo: dict) -> str | None:
        """Public website a repository points at, if any."""
        owner = (repo.get("owner") or {}).get("login") or ""
        name = repo.get("name") or ""
        homepage = (repo.get("homepage") or "").strip()
        if homepage:
            return homepage
        if owner and name.lower() == f"{owner.lower()}.github.io":
            return f"https://{owner.lower()}.github.io"
        if owner and repo.get("has_pages"):
            return f"https://{owner.lower()}.github.io/{name}"
        return None

    async def _search_repos(self, q: str, page: int) -> list[SearchResult]:
        payload = await self._get(
            "/search/repositories",
            {"q": q, "per_page": self.page_size, "page": page + 1, "sort": "updated", "order": "desc"},
        )
        items = payload.get("items") or []
        self.exhausted = len(items) < self.page_size
        results = []
        for repo in items:
            owner = repo.get("owner") or {}
            if repo.get("fork") or repo.get("archived") or owner.get("type") != "User":
                continue
            site = self._site_of(repo)
            if site:
                title = repo.get("description") or f"{owner.get('login')}/{repo.get('name')}"
                results.append(SearchResult(url=site, title=title[:300], snippet=repo.get("html_url") or ""))
        return results

    # -- users -----------------------------------------------------------------

    async def _search_users(self, q: str, page: int) -> list[SearchResult]:
        payload = await self._get(
            "/search/users",
            {"q": q, "per_page": self.page_size, "page": page + 1, "sort": "followers", "order": "desc"},
        )
        items = payload.get("items") or []
        self.exhausted = len(items) < self.page_size
        logins = [u["login"] for u in items if u.get("login") and u.get("type", "User") == "User"]
        results: list[SearchResult] = []

        # 1. Personal GitHub Pages sites, several users per request.
        batch: list[str] = []
        batches: list[list[str]] = []
        suffix = " github.io in:name"
        for login in logins:
            candidate = " ".join(f"user:{name}" for name in [*batch, login]) + suffix
            if batch and len(candidate) > _MAX_QUERY_CHARS:
                batches.append(batch)
                batch = [login]
            else:
                batch.append(login)
        if batch:
            batches.append(batch)
        for group in batches:
            found = await self._get(
                "/search/repositories",
                {"q": " ".join(f"user:{name}" for name in group) + suffix, "per_page": 100},
            )
            for repo in found.get("items") or []:
                owner = ((repo.get("owner") or {}).get("login") or "").lower()
                if owner and (repo.get("name") or "").lower() == f"{owner}.github.io" and not repo.get("fork"):
                    # A <login>.github.io repository without Pages enabled and without a homepage has no live site.
                    site = self._site_of(repo) if repo.get("has_pages") or repo.get("homepage") else None
                    if site:
                        results.append(
                            SearchResult(url=site, title=(repo.get("description") or owner)[:300], snippet=repo.get("html_url") or "")
                        )

        # 2. The website on each profile. Needs a token: anonymous clients get 60 profile reads an hour.
        if self.api_key:
            for login in logins:
                profile = await self._get(f"/users/{login}", paced=False)
                blog = (profile.get("blog") or "").strip()
                if blog:
                    title = " - ".join(p for p in (profile.get("name"), profile.get("bio")) if p) or login
                    results.append(SearchResult(url=blog, title=title[:300], snippet=profile.get("location") or ""))
        return results
