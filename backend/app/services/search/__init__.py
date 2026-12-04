"""Configurable search providers. Register new providers in PROVIDERS."""
from app.services.search.base import SearchError, SearchProvider, SearchResult
from app.services.search.brave import BraveSearchProvider
from app.services.search.github import GitHubSearchProvider
from app.services.search.serper import SerperSearchProvider

PROVIDERS: dict[str, type[SearchProvider]] = {
    BraveSearchProvider.name: BraveSearchProvider,
    SerperSearchProvider.name: SerperSearchProvider,
    GitHubSearchProvider.name: GitHubSearchProvider,
}


def create_provider(name: str, api_key: str, **kwargs) -> SearchProvider:
    try:
        provider_cls = PROVIDERS[name]
    except KeyError:
        raise SearchError(f"Unknown search provider '{name}'.", fatal=True) from None
    return provider_cls(api_key, **kwargs)


__all__ = ["PROVIDERS", "SearchError", "SearchProvider", "SearchResult", "create_provider"]
