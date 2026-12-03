"""Brave Search API (https://api.search.brave.com)."""
import httpx

from app.services.search.base import SearchProvider, SearchResult

# Country codes accepted by Brave's `country` parameter.
_SUPPORTED_COUNTRIES = {
    "AR", "AU", "AT", "BE", "BR", "CA", "CL", "DK", "FI", "FR", "DE", "HK", "IN", "ID", "IT", "JP",
    "KR", "MY", "MX", "NL", "NZ", "NO", "CN", "PL", "PT", "PH", "RU", "SA", "ZA", "ES", "SE", "CH",
    "TW", "TR", "GB", "US",
}


class BraveSearchProvider(SearchProvider):
    name = "brave"
    label = "Brave Search"
    endpoint = "https://api.search.brave.com/res/v1/web/search"
    page_size = 20
    max_pages = 10  # Brave allows offset 0-9
    min_interval = 1.1  # free plan: one request per second

    async def _request(self, query: str, page: int, country_code: str | None) -> httpx.Response:
        params: dict[str, str | int] = {
            "q": query,
            "count": self.page_size,
            "offset": page,
            "result_filter": "web",
            "text_decorations": "false",
        }
        if country_code and country_code.upper() in _SUPPORTED_COUNTRIES:
            params["country"] = country_code.upper()
        return await self._client.get(
            self.endpoint,
            params=params,
            headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"},
        )

    def _parse(self, payload: dict) -> list[SearchResult]:
        results = (payload.get("web") or {}).get("results") or []
        return [
            SearchResult(url=r["url"], title=r.get("title") or "", snippet=r.get("description") or "")
            for r in results
            if r.get("url")
        ]
