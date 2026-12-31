# Orion Music Bot

A modular Discord music bot built with `discord.py` and `wavelink`, structured into segregated layers with a **SQLite (WAL) queue/state store** and a **language-agnostic pluggable music engine** (defaulting to Wavelink/Lavalink, with an HTTP+JSON adapter for external engines such as a Node.js `yt-dlp` service with JS runtime challenge solving).

---

## Features

- **Slash Commands & Interactive Controls**
  - `/play <query|url>` — Play songs or playlists (YouTube, SoundCloud, Spotify, or direct search prefixes).
  - `/nowplaying` — Live-updating Now Playing embed (1s micro-tick, 5s Discord edit) with interactive buttons (`Pause/Resume`, `Skip`, `Loop`, `AI Mode`, `Lyrics`, `Queue`, `Disconnect`).
  - `/skip`, `/queue`, `/remove <index>`, `/disconnect`, `/ping`
  - `/loop set <song|queue> <on|off>`, `/loop off`, `/loop status`
- **AI Radio Mode**
  - Genre-aware recommendations (`soundtrack`, `bollywood`, `lofi`, `electronic`, `acoustic`, `pop`) with a 25-track play history buffer to prevent duplicates and remixes.
- **Lyrics Lookup**
  - Fetches plain lyrics from **LRCLIB** first, with a **SongLyrics.com** HTML scraper fallback (chunked cleanly for Discord embeds).
- **Persistent Queue & Guild State**
  - SQLite in **WAL mode** (`db/schema.sql`) persists queued tracks, `loop_mode`, `ai_mode`, and `play_history` in real time, allowing external engine processes in any language to inspect or update state concurrently.
- **Pluggable Music Engine**
  - Swap between the built-in Python `WavelinkEngine` and any external HTTP/JSON engine (`HttpEngine`) without changing Discord bot code.
  - Includes a Node.js `yt-dlp` adapter (`engine/external_js_ytdlp/server.mjs`) that passes `--js-runtimes` to bypass YouTube JS bot-detection challenges.
- **Analytics Logging**
  - Appends playback and interaction events to `song_log.jsonl` and `event_log.jsonl`.

---

## Project Structure

```text
.
├── bot.py                          # Entrypoint (IPv4 socket patch, Windows loop policy, starts Orion)
├── contracts/                      # Language-agnostic engine & DB contracts
│   ├── engine_protocol.md          # HTTP+JSON & WAL SQLite protocol specification
│   └── engine_api.schema.json      # JSON Schema for engine search responses
├── shared/                         # Shared configuration, DTOs, and formatting helpers
│   ├── config.py                   # Env loading, logging, MUSIC_CATEGORIES, Lavalink node builder
│   ├── models.py                   # TrackDTO, SearchResponse, GuildState
│   └── utils.py                    # format_time, create_progress_bar, clean_title
├── db/                             # Real-time database persistence (SQLite WAL)
│   ├── schema.sql                  # guild_state, queue_items, play_history tables
│   ├── queue_repo.py               # Async QueueRepository (asyncio.to_thread + sqlite3)
│   └── analytics.py                # song_log.jsonl & event_log.jsonl writers
├── engine/                         # Pluggable music engine providers & intelligence
│   ├── base.py                     # Abstract MusicEngine interface
│   ├── __init__.py                 # create_engine() factory (wavelink | http)
│   ├── wavelink_provider.py        # Default Wavelink/Lavalink engine
│   ├── http_provider.py            # Remote HTTP/JSON engine adapter
│   ├── ai_radio.py                 # AI Radio track selector & playable resolver
│   ├── lyrics.py                   # LRCLIB + SongLyrics.com + lyrics.ovh
│   └── external_js_ytdlp/          # Example Node.js yt-dlp engine with JS runtime support
│       ├── package.json
│       └── server.mjs
└── bot/                            # Discord frontend (client, cogs, UI)
    ├── client.py                   # Orion(commands.Bot) wiring Engine + QueueRepository + Cogs
    ├── cogs/
    │   ├── events.py               # Wavelink lifecycle listeners synced with DB
    │   └── music.py                # Slash commands & /loop group
    └── ui/
        ├── embeds.py               # Now Playing & Queue embeds + progress updater
        └── controls.py             # MusicControls Discord UI View
```

---

## Configuration (`.env`)

Create a `.env` file in the project root with the required variables:

```env
# Required
DISCORD_BOT_TOKEN=your_discord_bot_token

# Optional Spotify credentials
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=

# Optional Lavalink nodes (falls back to default public node if omitted)
LAVALINK_NODE_1_URI=https://your-lavalink-host:443
LAVALINK_NODE_1_IDENTIFIER=node_1
LAVALINK_NODE_1_PASSWORD=your_password

# Optional Engine & DB overrides
PREFERRED_AUDIO_ENGINE=youtube        # youtube | soundcloud
ENGINE_PROVIDER=wavelink              # wavelink | http
ENGINE_HTTP_URL=http://127.0.0.1:8787
ORION_DB_PATH=orion_queue.db
```

---

## Running

### 1. Default Mode (Python Wavelink Engine)

```bash
python bot.py
```

### 2. Pluggable External Engine Mode (Example: Node.js `yt-dlp` + JS Runtime)

1. Start the external engine (requires `node` and `yt-dlp` in `PATH`):
   ```bash
   node engine/external_js_ytdlp/server.mjs
   ```
   Optional env vars for the JS engine: `ENGINE_PORT=8787`, `YTDLP_JS_RUNTIME=node` (or `deno`, `bun`).

2. Set in `.env`:
   ```env
   ENGINE_PROVIDER=http
   ENGINE_HTTP_URL=http://127.0.0.1:8787
   ```

3. Start the Discord bot:
   ```bash
   python bot.py
   ```

---

## Implementing a Custom Engine in Another Language

Any service (Go, Rust, TypeScript, Python) can act as Orion's music engine by implementing the three HTTP endpoints defined in `contracts/engine_protocol.md`:

- `GET /health` — Engine readiness & capabilities
- `POST /search` — Returns `SearchResponse` matching `contracts/engine_api.schema.json`
- `POST /resolve` — Resolves a real-time playable `stream_url` for a track URI

The SQLite database (`orion_queue.db`) runs in `WAL` mode so external engines can also read/write `queue_items`, `guild_state`, and `play_history` directly.
