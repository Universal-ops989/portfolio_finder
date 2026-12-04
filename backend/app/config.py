"""Environment-driven application configuration.

Runtime-tunable options (API keys, concurrency, scoring thresholds) live in the
database and are managed through the Settings API; this module only holds what
must be known before the database is reachable.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BASE_DIR.parent / ".env", BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = ""
    # Used to derive the key that encrypts stored API credentials. When empty a
    # random key is generated once and kept in data/secret.key.
    secret_key: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Optional credential fallbacks; values saved through the Settings API win.
    brave_api_key: str = ""
    serper_api_key: str = ""
    github_api_key: str = ""  # optional token; GitHub search works without one
    anthropic_api_key: str = ""

    # Identifies the crawler to site owners and is matched against robots.txt.
    user_agent: str = "PortfolioFinderBot/1.0 (+https://github.com/Universal-ops989/portfolio_finder)"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(DATA_DIR / 'portfolio_finder.db').as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_config() -> AppConfig:
    return AppConfig()
