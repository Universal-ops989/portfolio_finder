"""Runtime settings stored in the database.

Plain values are stored as JSON. Secrets are encrypted at rest and are only
ever returned to callers inside the backend; the API exposes a masked hint.
"""
import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import get_config
from app.models import Setting
from app.security import decrypt, encrypt, mask

DEFAULTS: dict[str, Any] = {
    "search_provider": "brave",
    "max_results": 100,
    "max_concurrency": 5,
    "request_delay": 1.0,  # seconds between requests to the same host
    "request_timeout": 15.0,
    "retry_limit": 2,
    "min_score": 50,
    "excluded_domains": [],
    "max_pages_per_site": 6,
    "use_browser": True,  # Playwright fallback for JavaScript-rendered sites
    "collect_phone": True,  # store a phone number the site owner published for contact
    "ai_enabled": False,
    "ai_model": "claude-opus-5-5",
}

SECRET_KEYS = ("brave_api_key", "serper_api_key", "github_api_key", "anthropic_api_key")


@dataclass
class RuntimeSettings:
    """Typed snapshot handed to services. Contains decrypted secrets; never serialize."""

    search_provider: str = "brave"
    max_results: int = 100
    max_concurrency: int = 5
    request_delay: float = 1.0
    request_timeout: float = 15.0
    retry_limit: int = 2
    min_score: int = 50
    excluded_domains: list[str] = field(default_factory=list)
    max_pages_per_site: int = 6
    use_browser: bool = True
    collect_phone: bool = True
    ai_enabled: bool = False
    ai_model: str = "claude-opus-5-5"
    brave_api_key: str = ""
    serper_api_key: str = ""
    github_api_key: str = ""
    anthropic_api_key: str = ""

    def provider_key(self, provider: str | None = None) -> str:
        return getattr(self, f"{provider or self.search_provider}_api_key", "")


def _env_secret(key: str) -> str:
    return getattr(get_config(), key, "") or ""


def _stored_secret(db: Session, key: str) -> str:
    row = db.get(Setting, key)
    if row is None or not row.value:
        return ""
    return decrypt(row.value) or ""


def load(db: Session) -> RuntimeSettings:
    values = dict(DEFAULTS)
    for row in db.query(Setting).filter(Setting.is_secret.is_(False)):
        if row.key in DEFAULTS:
            try:
                values[row.key] = json.loads(row.value)
            except json.JSONDecodeError:
                continue
    for key in SECRET_KEYS:
        values[key] = _stored_secret(db, key) or _env_secret(key)
    return RuntimeSettings(**values)


def public_view(db: Session) -> dict[str, Any]:
    """Settings as shown to the frontend: secrets are reduced to a masked hint."""
    current = load(db)
    out: dict[str, Any] = {key: getattr(current, key) for key in DEFAULTS}
    secrets = {}
    for key in SECRET_KEYS:
        stored = _stored_secret(db, key)
        env = _env_secret(key)
        value = stored or env
        secrets[key] = {
            "configured": bool(value),
            "hint": mask(value) if value else None,
            "source": "database" if stored else ("environment" if env else None),
        }
    out["secrets"] = secrets
    url = make_url(get_config().resolved_database_url)
    out["database"] = {
        "dialect": url.get_backend_name(),
        "url": url.render_as_string(hide_password=True),
    }
    return out


def update(db: Session, changes: dict[str, Any]) -> None:
    """Apply a partial update. For secrets, an empty string clears the stored value."""
    for key, value in changes.items():
        if value is None:
            continue
        if key in SECRET_KEYS:
            row = db.get(Setting, key)
            if value == "":
                if row is not None:
                    db.delete(row)
                continue
            token = encrypt(value.strip())
            if row is None:
                db.add(Setting(key=key, value=token, is_secret=True))
            else:
                row.value = token
        elif key in DEFAULTS:
            row = db.get(Setting, key)
            payload = json.dumps(value)
            if row is None:
                db.add(Setting(key=key, value=payload, is_secret=False))
            else:
                row.value = payload
    db.commit()
