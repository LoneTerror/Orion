import aiohttp

from engine.base import MusicEngine
from shared.config import PREFERRED_AUDIO_ENGINE, log
from shared.models import SearchResponse, TrackDTO


class HttpEngine(MusicEngine):
    """Pluggable HTTP/JSON adapter for external music engines (Node.js/Deno yt-dlp, Go, Rust)."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    async def search(self, query: str) -> SearchResponse:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/search",
                    json={"query": query, "preferred_source": PREFERRED_AUDIO_ENGINE},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    if resp.status != 200:
                        log.warning(f"[HttpEngine] /search returned {resp.status}")
                        return SearchResponse(tracks=[])
                    data = await resp.json()
                    tracks = [TrackDTO.from_dict(t) for t in data.get("tracks", [])]
                    return SearchResponse(
                        tracks=tracks,
                        is_playlist=bool(data.get("is_playlist", False)),
                        playlist_name=data.get("playlist_name"),
                    )
        except Exception as e:
            log.error(f"[HttpEngine] /search failed: {e}")
            return SearchResponse(tracks=[])

    async def resolve_stream(self, uri: str) -> str | None:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.base_url}/resolve",
                    json={"uri": uri},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.json()
                    return data.get("stream_url")
        except Exception as e:
            log.error(f"[HttpEngine] /resolve failed: {e}")
            return None

    async def health(self) -> dict:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.base_url}/health",
                    timeout=aiohttp.ClientTimeout(total=5),
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
        except Exception as e:
            log.warning(f"[HttpEngine] /health failed: {e}")
        return {"ok": False, "engine": "http"}
