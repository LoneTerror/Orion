from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import aiohttp
import wavelink
import yt_dlp

from engine.base import MusicEngine
from shared.config import PREFERRED_AUDIO_ENGINE, log
from shared.models import SearchResponse, TrackDTO

VALID_PREFIXES = ("http", "ytsearch:", "ytmsearch:", "scsearch:", "spsearch:", "jssearch:")
_YOUTUBE_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


def _normalize_query(query: str) -> str:
    """Trim whitespace, strip Discord angle-bracket wrappers, and ensure scheme on YouTube URLs."""
    q = query.strip()
    if q.startswith("<") and q.endswith(">"):
        q = q[1:-1].strip()
    lower = q.lower()
    if lower.startswith(("youtube.com/", "www.youtube.com/", "m.youtube.com/", "music.youtube.com/", "youtu.be/")):
        q = f"https://{q}"
    return q


def _is_youtube_url(query: str) -> bool:
    """Return True if query is an HTTP(S) URL pointing to YouTube."""
    parsed = urlparse(query)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    host = parsed.netloc.lower().split(":")[0]
    for prefix in ("www.", "m.", "music."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return host in _YOUTUBE_HOSTS


def _to_dto(track: wavelink.Playable) -> TrackDTO:
    return TrackDTO(
        title=track.title,
        author=track.author,
        uri=track.uri or "",
        length_ms=int(track.length or 0),
        artwork=track.artwork,
        source=str(getattr(track, "source", PREFERRED_AUDIO_ENGINE)),
        raw=track,
    )


def _to_response(results: wavelink.Search) -> SearchResponse:
    if isinstance(results, wavelink.Playlist):
        return SearchResponse(
            tracks=[_to_dto(t) for t in results.tracks],
            is_playlist=True,
            playlist_name=results.name,
        )
    return SearchResponse(tracks=[_to_dto(t) for t in results])


async def _fetch_youtube_oembed(url: str) -> tuple[str, str] | None:
    """Fetch (title, author) for a single YouTube video via YouTube's public oEmbed endpoint."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://www.youtube.com/oembed",
                params={"url": url, "format": "json"},
                timeout=aiohttp.ClientTimeout(total=6),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
                title = (data.get("title") or "").strip()
                author = (data.get("author_name") or "").strip()
                if title:
                    return title, author
    except Exception as e:
        log.debug(f"[Search] YouTube oEmbed failed for {url!r}: {e}")
    return None


def _extract_ytdlp_sync(url: str) -> dict | None:
    """Extract YouTube video or flat playlist metadata synchronously via yt-dlp."""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


async def _extract_youtube_ytdlp(url: str) -> dict | None:
    try:
        return await asyncio.to_thread(_extract_ytdlp_sync, url)
    except Exception as e:
        log.warning(f"[Search] yt-dlp metadata extraction failed for {url!r}: {e}")
        return None


class WavelinkEngine(MusicEngine):
    """Default Python engine backed by Wavelink/Lavalink."""

    async def _safe_wavelink_search(
        self, query: str, *, source: wavelink.TrackSource | str | None = None
    ) -> wavelink.Search | list:
        try:
            if source is None:
                return await wavelink.Playable.search(query)
            return await wavelink.Playable.search(query, source=source)
        except wavelink.LavalinkLoadException as e:
            log.warning(f"[Search] Load exception for {query!r}: {e}")
        except Exception as e:
            log.error(f"[Search] Failed for {query!r}: {e}")
        return []

    async def _search_by_text(self, text: str) -> wavelink.Search | list:
        """Search Lavalink by text across preferred and fallback audio sources."""
        sources = (
            [wavelink.TrackSource.SoundCloud, wavelink.TrackSource.YouTubeMusic, wavelink.TrackSource.YouTube]
            if PREFERRED_AUDIO_ENGINE == "soundcloud"
            else [wavelink.TrackSource.YouTube, wavelink.TrackSource.YouTubeMusic, wavelink.TrackSource.SoundCloud]
        )
        for src in sources:
            results = await self._safe_wavelink_search(text, source=src)
            if results:
                return results
        return []

    async def _youtube_url_fallback(self, url: str) -> SearchResponse:
        """Resolve a YouTube URL via oEmbed or yt-dlp when Lavalink fails to load it directly."""
        parsed = urlparse(url)
        is_playlist_url = parsed.path.rstrip("/").endswith("/playlist")

        if not is_playlist_url:
            oembed = await _fetch_youtube_oembed(url)
            if oembed:
                title, author = oembed
                matched = await self._search_by_text(f"{title} {author}".strip())
                if matched:
                    return _to_response(matched)

        info = await _extract_youtube_ytdlp(url)
        if not info:
            return SearchResponse(tracks=[])

        entries = info.get("entries")
        if entries:
            tracks: list[TrackDTO] = []
            for entry in entries:
                if not entry:
                    continue
                entry_title = entry.get("title") or "Unknown"
                entry_author = entry.get("uploader") or entry.get("channel") or "Unknown"
                entry_url = entry.get("webpage_url") or entry.get("url") or ""
                if entry_url and not entry_url.startswith("http"):
                    entry_url = f"https://www.youtube.com/watch?v={entry_url}"
                tracks.append(
                    TrackDTO(
                        title=entry_title,
                        author=entry_author,
                        uri=entry_url,
                        length_ms=int((entry.get("duration") or 0) * 1000),
                        artwork=entry.get("thumbnail"),
                        source="youtube",
                        raw=None,
                    )
                )
            return SearchResponse(
                tracks=tracks,
                is_playlist=True,
                playlist_name=info.get("title") or "YouTube Playlist",
            )

        title = (info.get("title") or "").strip()
        author = (info.get("uploader") or info.get("channel") or "").strip()
        if title:
            matched = await self._search_by_text(f"{title} {author}".strip())
            if matched:
                return _to_response(matched)

        return SearchResponse(tracks=[])

    async def search(self, query: str) -> SearchResponse:
        query = _normalize_query(query)
        if not query:
            return SearchResponse(tracks=[])

        if _is_youtube_url(query):
            results = await self._safe_wavelink_search(query)
            if results:
                if PREFERRED_AUDIO_ENGINE == "soundcloud":
                    first = results.tracks[0] if isinstance(results, wavelink.Playlist) else results[0]
                    translated = await self._search_by_text(f"{first.title} {first.author}".strip())
                    return _to_response(translated) if translated else SearchResponse(tracks=[])
                return _to_response(results)

            log.info(f"[Search] Direct YouTube URL failed on Lavalink, using metadata fallback for {query!r}")
            return await self._youtube_url_fallback(query)

        # Cross-platform SoundCloud -> YouTube translation
        if query.startswith("http") and PREFERRED_AUDIO_ENGINE == "youtube" and "soundcloud.com" in query:
            sc_tracks = await self._safe_wavelink_search(query)
            if not sc_tracks:
                return SearchResponse(tracks=[])
            first = sc_tracks.tracks[0] if isinstance(sc_tracks, wavelink.Playlist) else sc_tracks[0]
            query = f"{first.title} {first.author}".strip()

        if query.startswith(VALID_PREFIXES):
            results = await self._safe_wavelink_search(query)
        else:
            source = (
                wavelink.TrackSource.SoundCloud
                if PREFERRED_AUDIO_ENGINE == "soundcloud"
                else wavelink.TrackSource.YouTube
            )
            results = await self._safe_wavelink_search(query, source=source)

        if not results:
            return SearchResponse(tracks=[])

        return _to_response(results)

    async def resolve_stream(self, uri: str) -> str | None:
        return uri

    async def health(self) -> dict:
        return {"ok": True, "engine": "wavelink", "nodes": len(wavelink.Pool.nodes)}
