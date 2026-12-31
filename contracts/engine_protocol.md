# Orion Pluggable Music Engine Protocol

Any external service (Node.js/Deno `yt-dlp` + JS runtime, Go, Rust, Python) can act as Orion's music engine by implementing this HTTP+JSON contract and optionally reading/writing the shared SQLite database (`db/schema.sql`, WAL mode).

## Endpoints

### `GET /health`
Returns engine readiness and capabilities (e.g., whether JS challenge solving is active for `yt-dlp`).
```json
{
  "ok": true,
  "engine": "js-ytdlp",
  "js_runtime": "node",
  "version": "1.0.0"
}
```

### `POST /search`
Fetch track(s) or playlist metadata for a search query or URL.

Request:
```json
{
  "query": "ytsearch:lofi beats",
  "preferred_source": "youtube"
}
```

Response (`200 OK`):
```json
{
  "is_playlist": false,
  "playlist_name": null,
  "tracks": [
    {
      "title": "Track Title",
      "author": "Artist Name",
      "uri": "https://www.youtube.com/watch?v=...",
      "length_ms": 215000,
      "artwork": "https://...",
      "source": "youtube",
      "stream_url": null
    }
  ]
}
```

### `POST /resolve`
Resolve a direct playable audio stream URL in real time (useful when `yt-dlp` needs a fresh signed URL or JS bot-detection bypass right before playback).

Request:
```json
{
  "uri": "https://www.youtube.com/watch?v=..."
}
```

Response (`200 OK`):
```json
{
  "stream_url": "https://rr3---sn-...googlevideo.com/videoplayback?...",
  "headers": {},
  "expires_in_sec": 21600
}
```

## Shared Queue Database (`db/schema.sql`)
- SQLite runs with `PRAGMA journal_mode=WAL;` so external engines in other languages can concurrently inspect or update `queue_items`, `guild_state`, and `play_history` in real time.
