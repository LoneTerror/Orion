import json
from datetime import datetime
from pathlib import Path

from shared.config import log


def _append_jsonl(file: str, entry: dict) -> None:
    """Append a single JSON record as a line in a JSONL file."""
    path = Path(file)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def log_song(data: dict) -> None:
    """Log a played song event to stdout and song_log.jsonl."""
    entry = {
        "timestamp": datetime.now().isoformat(),
        "guild_name": data.get("guild_name"),
        "guild_id": data.get("guild_id"),
        "title": data.get("title"),
        "url": data.get("url"),
        "requester_name": data.get("requester_name"),
        "requester_id": data.get("requester_id"),
    }
    log.info(f"♪ Song: '{entry['title']}' (by {entry['requester_name']})")
    _append_jsonl("song_log.jsonl", entry)


def log_event(data: dict) -> None:
    """Log a user interaction event to stdout and event_log.jsonl."""
    entry = {
        "timestamp": datetime.now().isoformat(),
        "guild_name": data.get("guild_name"),
        "guild_id": data.get("guild_id"),
        "event_type": data.get("event"),
        "user_name": data.get("user_name"),
        "user_id": data.get("user_id"),
    }
    log.info(f"• Event: {entry['user_name']} → {entry['event_type']}")
    _append_jsonl("event_log.jsonl", entry)
