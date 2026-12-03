"""Serper Google Search API (https://serper.dev)."""
import httpx

from app.services.search.base import SearchProvider, SearchResult


class SerperSearchProvider(SearchProvider):
    name = "serper"
    label = "Serper"
    endpoint = "https://google.serper.dev/search"
    page_size = 10
    max_pages = 10
    min_interval = 0.25

    async def _request(self, query: str, page: int, country_code: str | None) -> httpx.Response:
        body: dict[str, str | int] = {"q": query, "num": self.page_size, "page": page + 1}
        if country_code:
            body["gl"] = country_code.lower()
        return await self._client.post(
            self.endpoint,
            json=body,
            headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
        )

    def _parse(self, payload: dict) -> list[SearchResult]:
        return [
            SearchResult(url=r["link"], title=r.get("title") or "", snippet=r.get("snippet") or "")
            for r in payload.get("organic") or []
            if r.get("link")
        ]
