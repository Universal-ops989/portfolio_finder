"""Search provider interface."""
import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str = ""
    snippet: str = ""


class SearchError(Exception):
    """A provider call failed. `fatal` means retrying other queries is pointless (bad key, quota)."""

    def __init__(self, message: str, *, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


# Words in a provider's error message that mean the account, not the query, is the problem.
_ACCOUNT_PROBLEMS = ("credit", "quota", "limit exceeded", "billing", "subscription", "payment", "plan")


def _error_message(response: httpx.Response) -> str:
    """The provider's own explanation of an error response ("Not enough credits"), if any."""
    try:
        payload = response.json()
    except ValueError:
        return " ".join(response.text.split())[:200]
    if isinstance(payload, dict):
        for key in ("message", "error", "detail"):
            value = payload.get(key)
            if isinstance(value, dict):
                value = value.get("message") or value.get("detail")
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())[:200]
    return ""


class SearchProvider(ABC):
    name: str = ""
    label: str = ""
    page_size: int = 10
    max_pages: int = 10  # provider pagination limit per query
    min_interval: float = 0.0  # seconds between calls, to stay inside the provider's rate limit
    max_attempts: int = 3
    requires_key: bool = True
    # Set by providers that know whether a query has more pages; None = infer from the result count.
    exhausted: bool | None = None

    def __init__(self, api_key: str, *, timeout: float = 20.0, transport: httpx.AsyncBaseTransport | None = None):
        if not api_key and self.requires_key:
            raise SearchError(f"No API key configured for {self.label or self.name}.", fatal=True)
        self.api_key = api_key
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def search(self, query: str, page: int = 0, country_code: str | None = None) -> list[SearchResult]:
        """Return one page of results (`page` is zero-based)."""
        if page >= self.max_pages:
            return []
        last_error: SearchError | None = None
        for attempt in range(self.max_attempts):
            async with self._lock:
                wait = self.min_interval - (time.monotonic() - self._last_call)
                if wait > 0:
                    await asyncio.sleep(wait)
                try:
                    response = await self._request(query, page, country_code)
                except httpx.HTTPError as exc:
                    last_error = SearchError(f"{self.label} request failed: {exc.__class__.__name__}")
                    response = None
                finally:
                    self._last_call = time.monotonic()
            if response is None:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            if response.status_code in (401, 403):
                raise SearchError(f"{self.label} rejected the API key (HTTP {response.status_code}).", fatal=True)
            if response.status_code == 402:
                raise SearchError(f"{self.label} quota or credits exhausted (HTTP 402).", fatal=True)
            if response.status_code == 429 or response.status_code >= 500:
                last_error = SearchError(f"{self.label} returned HTTP {response.status_code}.")
                retry_after = response.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.isdigit() else 2.0 * (attempt + 1)
                await asyncio.sleep(min(delay, 30.0))
                continue
            if response.status_code >= 400:
                reason = _error_message(response)
                if any(word in reason.lower() for word in _ACCOUNT_PROBLEMS):
                    # e.g. Serper answers HTTP 400 "Not enough credits": every other query would fail too.
                    raise SearchError(
                        f"{self.label}: {reason} (HTTP {response.status_code}). Top up the {self.label} account, "
                        "or switch to another provider in Settings (GitHub is free).",
                        fatal=True,
                    )
                detail = f": {reason}" if reason else ""
                raise SearchError(f"{self.label} returned HTTP {response.status_code} for this query{detail}.")
            try:
                return self._parse(response.json())
            except ValueError as exc:
                raise SearchError(f"{self.label} returned an unreadable response.") from exc
        if last_error and "429" in str(last_error):
            raise SearchError(f"{self.label} rate limit or quota reached.", fatal=True)
        raise last_error or SearchError(f"{self.label} request failed.")

    @abstractmethod
    async def _request(self, query: str, page: int, country_code: str | None) -> httpx.Response: ...

    @abstractmethod
    def _parse(self, payload: dict) -> list[SearchResult]: ...
