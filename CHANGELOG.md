# Changelog

## 2026-12-31 — Playback & Request Latency Optimizations

Reduced lag when processing `/play` requests and transitioning between tracks.

### Root Causes Identified
- **Per-query SQLite connections:** `QueueRepository` opened a new `sqlite3` connection and re-applied `PRAGMA journal_mode=WAL` / `PRAGMA synchronous=NORMAL` on every database call.
- **Sequential `/play` pipeline:** Voice channel connection, track search, guild state lookup, SQLite `enqueue`/`pop_next`, and `interaction.followup.send` all ran sequentially before `vc.play(...)`.
- **Blocking track lifecycle hooks:** `on_wavelink_track_end` waited for SQLite `pop_next` before starting the next track; `on_wavelink_track_start` awaited old message deletion, history persistence, and synchronous file logging before sending the Now Playing embed; AI Radio searched for the next track only after the current track ended.

### Changes Made
- **`db/queue_repo.py`**
  - Replaced per-call `_connect()` with a persistent SQLite connection (`_get_conn()`) initialized once with `WAL` mode and `synchronous=NORMAL`.
  - Added `close()` for clean connection teardown.
- **`bot/cogs/music.py`**
  - Run `voice_channel.connect(...)` and `engine.search(...)` concurrently via `asyncio.gather` when joining a voice channel.
  - Run `vc.move_to(...)` and the move notification concurrently when switching channels.
  - Skip redundant `get_guild_state` queries when `vc` already holds `loop_mode` and `ai_mode`.
  - Start playback (`vc.play(...)`) immediately when idle instead of waiting for `enqueue` → `followup.send` → `pop_next`.
  - Resolve playlist tracks concurrently and persist queued tracks to SQLite in the background.
- **`engine/ai_radio.py`**
  - Extracted `ai_radio_pick(...)` from `ai_radio_next(...)` so the next AI Radio track can be prefetched before the current track finishes.
  - Prefer in-memory `player.history_buffer` before querying SQLite.
- **`bot/cogs/events.py`**
  - In `on_wavelink_track_end`, start `player.play(next_track)` before popping from SQLite in the background, and consume the prefetched AI Radio track (`_ai_prefetch_task`) if available.
  - In `on_wavelink_track_start`, offload old Now Playing message deletion, `push_history`, and `log_song` to background tasks, and prefetch the next AI Radio track when `ai_mode` is enabled and the queue is empty.

### Verification
- Compiled modified modules with `.\.venv\Scripts\python.exe -m py_compile db/queue_repo.py engine/ai_radio.py bot/cogs/events.py bot/cogs/music.py` (exit code `0`).
- Restarted the bot (`.\.venv\Scripts\python.exe bot.py`); verified login as `Orion#7307`, Lavalink connection (`lavalinkv4.serenetia.com`), and global sync of 8 slash commands.
