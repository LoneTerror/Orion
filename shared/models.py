from dataclasses import dataclass, field
from typing import Any


@dataclass
class TrackDTO:
    """Language-agnostic track representation shared between bot, engine, and DB."""

    title: str
    author: str
    uri: str
    length_ms: int = 0
    artwork: str | None = None
    source: str = "youtube"
    stream_url: str | None = None
    requester_name: str = "Unknown"
    requester_id: int = 0
    requester_mention: str = "Unknown"
    raw: Any = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "author": self.author,
            "uri": self.uri,
            "length_ms": self.length_ms,
            "artwork": self.artwork,
            "source": self.source,
            "stream_url": self.stream_url,
            "requester_name": self.requester_name,
            "requester_id": self.requester_id,
            "requester_mention": self.requester_mention,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TrackDTO":
        return cls(
            title=data["title"],
            author=data.get("author", "Unknown"),
            uri=data["uri"],
            length_ms=int(data.get("length_ms", 0)),
            artwork=data.get("artwork"),
            source=data.get("source", "youtube"),
            stream_url=data.get("stream_url"),
            requester_name=data.get("requester_name", "Unknown"),
            requester_id=int(data.get("requester_id", 0)),
            requester_mention=data.get("requester_mention", "Unknown"),
        )


@dataclass
class SearchResponse:
    """Result returned by any pluggable music engine."""

    tracks: list[TrackDTO]
    is_playlist: bool = False
    playlist_name: str | None = None


@dataclass
class GuildState:
    """Persistent per-guild playback state."""

    guild_id: int
    loop_mode: str = "OFF"  # OFF | SONG | QUEUE
    ai_mode: bool = False
    stay_247: bool = False
