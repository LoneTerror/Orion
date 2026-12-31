import wavelink

from engine.base import MusicEngine
from shared.config import PREFERRED_AUDIO_ENGINE, log
from shared.models import SearchResponse, TrackDTO

VALID_PREFIXES = ("http", "ytsearch:", "ytmsearch:", "scsearch:", "spsearch:", "jssearch:")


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


class WavelinkEngine(MusicEngine):
    """Default Python engine backed by Wavelink/Lavalink."""

    async def search(self, query: str) -> SearchResponse:
        try:
            # Cross-platform link translation
            if query.startswith("http"):
                if PREFERRED_AUDIO_ENGINE == "soundcloud" and (
                    "youtube.com" in query or "youtu.be" in query
                ):
                    yt_tracks = await wavelink.Playable.search(query)
                    if not yt_tracks:
                        return SearchResponse(tracks=[])
                    query = f"{yt_tracks[0].title} {yt_tracks[0].author}"
                elif PREFERRED_AUDIO_ENGINE == "youtube" and "soundcloud.com" in query:
                    sc_tracks = await wavelink.Playable.search(query)
                    if not sc_tracks:
                        return SearchResponse(tracks=[])
                    query = f"{sc_tracks[0].title} {sc_tracks[0].author}"

            if query.startswith(VALID_PREFIXES):
                results = await wavelink.Playable.search(query)
            else:
                source = (
                    wavelink.TrackSource.SoundCloud
                    if PREFERRED_AUDIO_ENGINE == "soundcloud"
                    else wavelink.TrackSource.YouTube
                )
                results = await wavelink.Playable.search(query, source=source)

            if not results:
                return SearchResponse(tracks=[])

            if isinstance(results, wavelink.Playlist):
                return SearchResponse(
                    tracks=[_to_dto(t) for t in results.tracks],
                    is_playlist=True,
                    playlist_name=results.name,
                )

            return SearchResponse(tracks=[_to_dto(t) for t in results])

        except wavelink.LavalinkLoadException as e:
            log.warning(f"[Search] Load exception for {query!r}: {e}")
        except Exception as e:
            log.error(f"[Search] Failed for {query!r}: {e}")

        return SearchResponse(tracks=[])

    async def resolve_stream(self, uri: str) -> str | None:
        return uri

    async def health(self) -> dict:
        return {"ok": True, "engine": "wavelink", "nodes": len(wavelink.Pool.nodes)}
