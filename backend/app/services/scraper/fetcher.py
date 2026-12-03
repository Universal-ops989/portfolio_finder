"""Polite asynchronous HTTP fetching.

Honours robots.txt, rate-limits per host, retries transient failures and
reports access restrictions (logins, CAPTCHAs, bot challenges) instead of
trying to get around them.
"""
import asyncio
import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.config import get_config
from app.services.url_utils import is_public_host

MAX_BODY_BYTES = 3_000_000
MAX_REDIRECTS = 5
MAX_CRAWL_DELAY = 20.0
_RETRY_STATUSES = {408, 425, 429, 500, 502, 503, 504}
_RESTRICTED_STATUSES = {401, 402, 403, 407, 451}
_CHALLENGE_MARKERS = re.compile(
    r"(cf-challenge|cf_chl_|challenge-platform|just a moment\.\.\.|attention required! \| cloudflare|"
    r"verify (that )?you are (a )?human|are you a robot|unusual traffic|px-captcha|hcaptcha\.com/1/api|"
    r"enable javascript and cookies to continue|ddos protection by)",
    re.I,
)


@dataclass
class FetchResult:
    url: str  # final URL after redirects
    status: int | None = None
    html: str | None = None
    error: str | None = None
    # True when the site told us not to (robots.txt) or requires something we will not bypass.
    restricted: bool = False

    @property
    def ok(self) -> bool:
        return self.html is not None and self.error is None


class Fetcher:
    def __init__(
        self,
        *,
        timeout: float = 15.0,
        retry_limit: int = 2,
        request_delay: float = 1.0,
        max_concurrency: int = 5,
        user_agent: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        verify_dns: bool = True,
    ):
        self.user_agent = user_agent or get_config().user_agent
        self.retry_limit = retry_limit
        self.request_delay = request_delay
        self._verify_dns = verify_dns and transport is None
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            transport=transport,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                "Accept-Language": "en;q=0.9,*;q=0.5",
            },
        )
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._host_last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}
        self._dns_ok: dict[str, bool] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    # -- safety -------------------------------------------------------------

    async def _host_is_public(self, host: str) -> bool:
        if not is_public_host(host):
            return False
        if not self._verify_dns:
            return True
        if host not in self._dns_ok:
            try:
                infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
                self._dns_ok[host] = bool(infos) and all(
                    ipaddress.ip_address(info[4][0]).is_global for info in infos
                )
            except OSError as exc:
                raise httpx.ConnectError(f"Could not resolve {host}") from exc
            except ValueError:
                self._dns_ok[host] = False
        return self._dns_ok[host]

    # -- robots.txt ---------------------------------------------------------

    async def _robots_for(self, origin: str) -> RobotFileParser | None:
        """Parsed robots.txt for an origin; None means no restrictions apply."""
        lock = self._robots_locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin in self._robots:
                return self._robots[origin]
            parser: RobotFileParser | None = None
            try:
                response = await self._send(f"{origin}/robots.txt", respect_delay=False)
                if response.status_code >= 500:
                    # RFC 9309: an unreachable robots.txt means "assume disallowed".
                    parser = RobotFileParser()
                    parser.parse(["User-agent: *", "Disallow: /"])
                elif response.status_code == 200 and "html" not in response.headers.get("content-type", ""):
                    parser = RobotFileParser()
                    parser.parse(response.text[:500_000].splitlines())
            except httpx.HTTPError:
                parser = None  # the page fetch itself will report the site as unavailable
            self._robots[origin] = parser
            return parser

    async def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        parser = await self._robots_for(f"{parts.scheme}://{parts.netloc}")
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    async def _delay_for(self, origin: str) -> float:
        parser = self._robots.get(origin)
        crawl_delay = None
        if parser is not None:
            try:
                crawl_delay = parser.crawl_delay(self.user_agent)
            except Exception:
                crawl_delay = None
        return min(max(self.request_delay, float(crawl_delay or 0)), MAX_CRAWL_DELAY)

    # -- requests -----------------------------------------------------------

    async def _send(self, url: str, *, respect_delay: bool = True) -> httpx.Response:
        """One GET with per-host pacing and manual, validated redirects."""
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not await self._host_is_public(parts.hostname or ""):
                raise httpx.UnsupportedProtocol(f"Refusing to fetch non-public address: {url}")
            origin = f"{parts.scheme}://{parts.netloc}"
            lock = self._host_locks.setdefault(parts.netloc, asyncio.Lock())
            async with lock:
                if respect_delay:
                    wait = await self._delay_for(origin) - (time.monotonic() - self._host_last.get(parts.netloc, 0.0))
                    if wait > 0:
                        await asyncio.sleep(wait)
                try:
                    async with self._semaphore:
                        async with self._client.stream("GET", url) as response:
                            body = bytearray()
                            async for chunk in response.aiter_bytes():
                                body.extend(chunk)
                                if len(body) > MAX_BODY_BYTES:
                                    break
                            response._content = bytes(body[:MAX_BODY_BYTES])
                finally:
                    self._host_last[parts.netloc] = time.monotonic()
            if response.is_redirect and response.headers.get("location"):
                url = str(response.url.join(response.headers["location"]))
                continue
            return response
        raise httpx.TooManyRedirects("Too many redirects", request=None)  # type: ignore[arg-type]

    async def fetch(self, url: str) -> FetchResult:
        """Fetch an HTML page. Never raises; failures are described in the result."""
        try:
            if not await self.allowed(url):
                return FetchResult(url=url, error="Disallowed by robots.txt", restricted=True)
        except httpx.HTTPError as exc:
            return FetchResult(url=url, error=_describe(exc))

        last_error = "Request failed"
        status: int | None = None
        for attempt in range(self.retry_limit + 1):
            if attempt:
                await asyncio.sleep(min(2 ** (attempt - 1), 8))
            try:
                response = await self._send(url)
            except httpx.UnsupportedProtocol as exc:
                return FetchResult(url=url, error=str(exc), restricted=True)
            except httpx.HTTPError as exc:
                last_error = _describe(exc)
                continue
            status = response.status_code
            final_url = str(response.url)
            if status in _RESTRICTED_STATUSES:
                reason = "anti-bot challenge" if _is_challenge(response) else "access restricted"
                return FetchResult(final_url, status, error=f"{reason.capitalize()} (HTTP {status})", restricted=True)
            if status in _RETRY_STATUSES:
                if _is_challenge(response):
                    return FetchResult(final_url, status, error=f"Anti-bot challenge (HTTP {status})", restricted=True)
                last_error = f"HTTP {status}"
                retry_after = response.headers.get("retry-after", "")
                if retry_after.isdigit():
                    await asyncio.sleep(min(int(retry_after), 20))
                continue
            if status >= 400:
                return FetchResult(final_url, status, error=f"HTTP {status}")
            content_type = response.headers.get("content-type", "").lower()
            if content_type and "html" not in content_type and "text/plain" not in content_type:
                return FetchResult(final_url, status, error=f"Not an HTML page ({content_type.split(';')[0]})")
            html = response.text
            if _is_challenge(response):
                return FetchResult(final_url, status, error="Anti-bot challenge page", restricted=True)
            return FetchResult(final_url, status, html=html)
        return FetchResult(url=url, status=status, error=last_error)


def _is_challenge(response: httpx.Response) -> bool:
    if response.headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    try:
        head = response.text[:20_000]
    except Exception:
        return False
    return bool(_CHALLENGE_MARKERS.search(head)) and len(re.sub(r"<[^>]+>", " ", head).split()) < 400


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "Request timed out"
    if isinstance(exc, httpx.ConnectError):
        return "Could not connect to the site"
    if isinstance(exc, httpx.TooManyRedirects):
        return "Too many redirects"
    return f"{exc.__class__.__name__}: {exc}"[:200]
