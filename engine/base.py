from abc import ABC, abstractmethod

from shared.models import SearchResponse


class MusicEngine(ABC):
    """Abstract interface for pluggable music fetch/resolve engines (Python or external)."""

    @abstractmethod
    async def search(self, query: str) -> SearchResponse:
        """Fetch matching track(s) or playlist for a search query or URL."""

    @abstractmethod
    async def resolve_stream(self, uri: str) -> str | None:
        """Resolve a real-time playable stream URL for the given track URI."""

    @abstractmethod
    async def health(self) -> dict:
        """Return engine health and capability metadata."""
