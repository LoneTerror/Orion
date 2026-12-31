from engine.base import MusicEngine
from engine.http_provider import HttpEngine
from engine.wavelink_provider import WavelinkEngine
from shared.config import ENGINE_HTTP_URL, ENGINE_PROVIDER


def create_engine() -> MusicEngine:
    """Instantiate the configured pluggable music engine provider."""
    if ENGINE_PROVIDER.lower() == "http":
        return HttpEngine(base_url=ENGINE_HTTP_URL)
    return WavelinkEngine()
