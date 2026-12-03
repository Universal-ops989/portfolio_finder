"""Optional Playwright rendering for JavaScript-only sites.

Playwright's sync API runs on one dedicated worker thread, which keeps it
independent of the server's event-loop implementation (important on Windows).
The application works without Playwright; rendering is simply skipped.
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

_BLOCKED_RESOURCES = {"image", "media", "font"}


class BrowserRenderer:
    def __init__(self, *, user_agent: str, timeout: float = 20.0):
        self.user_agent = user_agent
        self.timeout_ms = int(timeout * 1000)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright")
        self._playwright = None
        self._browser = None
        self.unavailable_reason: str | None = None

    # Everything below the public methods runs on the worker thread.

    def _ensure_browser(self) -> bool:
        if self._browser is not None:
            return True
        if self.unavailable_reason:
            return False
        try:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=True)
            return True
        except Exception as exc:  # missing package or browser binaries
            self.unavailable_reason = (
                "Playwright browser is not available "
                f"({exc.__class__.__name__}). Run `playwright install chromium` to enable JavaScript rendering."
            )
            logger.warning(self.unavailable_reason)
            return False

    def _render(self, url: str) -> str | None:
        if not self._ensure_browser():
            return None
        context = self._browser.new_context(user_agent=self.user_agent, java_script_enabled=True)
        try:
            page = context.new_page()
            page.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in _BLOCKED_RESOURCES
                else route.continue_(),
            )
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=min(self.timeout_ms, 8000))
            except Exception:
                pass  # long-polling sites never go idle; use what has rendered
            return page.content()
        except Exception as exc:
            logger.info("Browser rendering failed for %s: %s", url, exc.__class__.__name__)
            return None
        finally:
            context.close()

    def _close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
            if self._playwright is not None:
                self._playwright.stop()
        except Exception:
            pass
        self._browser = None
        self._playwright = None

    async def render(self, url: str) -> str | None:
        """Rendered HTML, or None when rendering is unavailable or failed."""
        return await asyncio.get_running_loop().run_in_executor(self._executor, self._render, url)

    async def aclose(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self._executor, self._close)
        self._executor.shutdown(wait=False)
