"""URL normalization, de-duplication keys and URL extraction from free text."""
import ipaddress
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Hosts where every subdomain (and sometimes the first path segment) is a different owner.
HOSTING_SUFFIXES = (
    "github.io",
    "gitlab.io",
    "vercel.app",
    "netlify.app",
    "pages.dev",
    "web.app",
    "firebaseapp.com",
    "onrender.com",
    "herokuapp.com",
    "surge.sh",
    "glitch.me",
    "replit.app",
    "framer.website",
    "webflow.io",
    "wixsite.com",
    "carrd.co",
    "notion.site",
    "super.site",
    "netlify.com",
)
# On these hosts a project site lives under /<repo>/, so the first path segment matters.
_PATH_SCOPED_SUFFIXES = ("github.io", "gitlab.io", "wixsite.com")

_TRACKING_PARAMS = re.compile(r"^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|ref$|ref_src$|source$)", re.I)
_URL_IN_TEXT = re.compile(
    r"""(?:https?://|www\.)[^\s<>"'`\]\[)(}{|\\^]+""",
    re.I,
)
_BARE_DOMAIN = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?:/[^\s]*)?$",
    re.I,
)
_FILE_EXTENSIONS = {
    "pdf", "doc", "docx", "xls", "xlsx", "csv", "txt", "json", "png", "jpg", "jpeg", "gif", "svg",
    "zip", "md", "js", "ts", "py", "css", "html", "htm", "xml", "yml", "yaml",
}


def is_public_host(host: str) -> bool:
    """Reject localhost, private networks and other non-public targets."""
    host = host.strip("[]").lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." in host
    return ip.is_global


def normalize_url(raw: str) -> str | None:
    """Return a canonical http(s) URL, or None when `raw` is not a usable public URL."""
    if not raw:
        return None
    raw = raw.strip().strip(".,;:!?\"'<>()[]{}")
    if not raw:
        return None
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        if raw.lower().startswith(("mailto:", "tel:", "javascript:", "data:")):
            return None
        raw = "https://" + raw.lstrip("/")
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower().rstrip(".")
    if not is_public_host(host):
        return None
    scheme = parts.scheme.lower()
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING_PARAMS.match(k)]
    )
    return urlunsplit((scheme, netloc, path or "/", query, ""))


def hosting_platform(host: str) -> str | None:
    host = host.lower()
    for suffix in HOSTING_SUFFIXES:
        if host.endswith("." + suffix):
            return suffix
    return None


def site_key(url: str) -> str | None:
    """Stable identity of a website, used for duplicate detection.

    `https://www.jane.dev/about` and `http://jane.dev` share the key `jane.dev`;
    `user.github.io/portfolio` is kept apart from `user.github.io/blog`.
    """
    normalized = normalize_url(url)
    if not normalized:
        return None
    parts = urlsplit(normalized)
    host = parts.netloc.removeprefix("www.")
    platform = hosting_platform(host)
    if platform in _PATH_SCOPED_SUFFIXES:
        segment = parts.path.strip("/").split("/")[0]
        if segment and "." not in segment:
            return f"{host}/{segment.lower()}"
    return host


def site_root(url: str) -> str | None:
    """Entry page to start crawling a site from."""
    normalized = normalize_url(url)
    key = site_key(url)
    if not normalized or not key:
        return None
    parts = urlsplit(normalized)
    path = "/"
    if "/" in key:
        path = "/" + parts.path.strip("/").split("/")[0] + "/"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def same_site(url: str, root: str) -> bool:
    a, b = urlsplit(url), urlsplit(root)
    if a.netloc.removeprefix("www.") != b.netloc.removeprefix("www."):
        return False
    return a.path.startswith(b.path) if b.path not in ("", "/") else True


def extract_urls(text: str, *, allow_bare_domains: bool = False) -> list[str]:
    """Find URLs in arbitrary text, normalized and de-duplicated in order of appearance.

    With `allow_bare_domains`, whitespace/comma separated tokens such as
    `janedoe.dev` are accepted too (useful for URL lists and spreadsheet cells).
    """
    found: list[str] = []
    seen: set[str] = set()

    def add(candidate: str) -> None:
        normalized = normalize_url(candidate)
        if normalized and normalized not in seen:
            seen.add(normalized)
            found.append(normalized)

    for match in _URL_IN_TEXT.finditer(text or ""):
        add(match.group(0))
    if allow_bare_domains:
        for token in re.split(r"[\s,;|]+", text or ""):
            token = token.strip("\"'<>()[]")
            if not token or "@" in token or token.lower().startswith(("http://", "https://", "www.")):
                continue
            if _BARE_DOMAIN.match(token):
                tld = token.split("/")[0].rsplit(".", 1)[-1].lower()
                if tld not in _FILE_EXTENSIONS:
                    add(token)
    return found
