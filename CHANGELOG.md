# Changelog

## 2027-01-01 — Live Synced Lyrics & Track Info (`/songinfo`)

Added real-time LRC synced lyrics in the Now Playing embed (and web viewer) plus a detailed Track Info embed with a "Play Similar" button.

### Changes Made
- **Auto-Switch Lavalink Nodes (`bot/client.py`, `bot/cogs/events.py`, `bot/cogs/music.py`)**
  - Updated `Orion.ensure_lavalink_connected()` to rotate through configured `LAVALINK_NODE_1..N` nodes with an 8s timeout per node, automatically switching to the next healthy node if one fails.
  - Added `on_wavelink_node_disconnected` listener in `bot/cogs/events.py` to trigger automatic failover when an active node drops, and pre-checked `ensure_lavalink_connected()` in `/play`.
- **Clear Queue (`bot/cogs/music.py`, `bot/ui/controls.py`)**
  - Added `/clear` slash command and a `🧹 Clear Queue` button (`QueueView`) on `/queue` and the Now Playing `📜 Queue` button, backed by `clear_player_queue(...)` to clear both the in-memory and SQLite queues.
- **Live Synced Lyrics (`engine/lyrics.py`, `bot/ui/embeds.py`, `bot/ui/controls.py`, `bot/cogs/events.py`, `web/server.py`)**
  - Added `parse_lrc(...)`, `get_synced_line_window(...)`, and `fetch_synced_lyrics(...)` using LRCLIB's `syncedLyrics` field.
  - Added `LiveLyricsToggleView` (`🎙️ Live Sync: ON/OFF`) on the `📝 Lyrics` response; live synced lyrics are **enabled by default** on every track so the Now Playing embed automatically refreshes every 3 seconds showing the previous, current (`▶`), and next lyric lines.
  - Exposed the current synced lyric line (`current.lyric`) in `WebViewer` (`/` and `/api/status`).
- **Track Info & Album Details (`bot/ui/embeds.py`, `bot/ui/controls.py`, `bot/cogs/music.py`)**
  - Added `build_song_info_embed(...)`, `SongInfoView` (with `📻 Play Similar`), the `ℹ️ Info` button (`info_btn`) on `MusicControls`, and the `/songinfo` slash command.

### Verification
- Compiled modified modules with `py_compile` (`engine/lyrics.py`, `bot/ui/embeds.py`, `bot/ui/controls.py`, `bot/cogs/events.py`, `bot/cogs/music.py`, `web/server.py`, exit code `0`).
- Verified LRC parsing, live lyric windowing, `build_song_info_embed`, `LiveLyricsToggleView`, and `SongInfoView` (`LYRICS & SONGINFO CHECKS PASSED`).

---

## 2027-01-01 — Voice Channel Status, Dynamic Presence & Web Viewer

Added automatic voice channel status / bot presence updates and a lightweight `aiohttp` live Now Playing & Queue web dashboard.

### Changes Made
- **Sleep Timer UI Embed (`bot/ui/embeds.py`, `bot/ui/controls.py`, `bot/cogs/music.py`, `bot/cogs/events.py`)**
  - Added `⏲️ Timer` / `⏲️ Timer On` button (`timer_btn`) to `MusicControls` opening an interactive `build_timer_embed(...)` + `TimerView` (`15m`, `30m`, `45m`, `60m`, `⏹ Cancel`).
  - Added live `⏲️ Sleep Timer: Ends <t:...:R>` status line to the Now Playing embed and synced `/timer set|status|cancel` with `start_sleep_timer(...)` and `refresh_now_playing_message(...)`.
- **Voice Channel Status & Dynamic Presence (`bot/ui/controls.py`, `bot/cogs/events.py`, `bot/cogs/music.py`)**
  - Added `set_playing_status(...)` and `clear_playing_status(...)` to update the voice channel status (`🎵 <title> — <author>`) and Discord bot `Listening` presence when a track starts, and clear them when playback ends or the bot disconnects.
- **Lightweight Web Now-Playing / Queue Viewer (`web/server.py`, `web/__init__.py`, `bot/client.py`, `shared/config.py`)**
  - Added `WebViewer` (`aiohttp.web`) serving a live dark-mode dashboard at `/` and JSON state at `/api/status` (showing active players, artwork, live progress bar, loop/AI/24-7/filter badges, and upcoming queue).
  - Configurable via `WEB_ENABLED` (default `true`), `WEB_HOST` (default `0.0.0.0`), and `WEB_PORT` (default `SERVER_PORT` or `8080`), with clean startup/shutdown in `Orion.setup_hook` and `Orion.close`.

### Verification
- Compiled modified modules with `py_compile` (`shared/config.py`, `web/__init__.py`, `web/server.py`, `bot/client.py`, `bot/ui/controls.py`, `bot/cogs/music.py`, `bot/cogs/events.py`, exit code `0`).
- Verified `set_playing_status`, `clear_playing_status`, `GET /`, and `GET /api/status` (`STATUS & WEBVIEWER CHECKS PASSED`).

---

## 2027-01-01 — Audio Filters (`/filter`), Auto-Leave & `/247` Mode

Added real-time Lavalink audio filter presets, automatic disconnect when a voice channel is empty, and a persistent `/247` mode toggle.

### Changes Made
- **Real-Time Audio Filters (`bot/cogs/music.py`, `bot/ui/controls.py`, `bot/ui/embeds.py`, `bot/cogs/events.py`)**
  - Added `/filter <preset>` and an interactive `🎛️ Audio Filter` dropdown (`filter_select`) directly in the Now Playing embed (`MusicControls`) with `Off (Reset)`, `Bass Boost`, `Treble Boost`, `Pop`, `Rock`, `Classical`, `Lo-Fi`, `Slowed`, `Nightcore`, `Vaporwave`, `8D`, and `Karaoke` presets applied via `apply_filter_preset(...)` (`wavelink.Filters`).
  - Displayed the active filter in the Now Playing embed description and synced the dropdown selection across track transitions.
  - Applied filters with default `seek=False` in `player.set_filters(filters)` to prevent audio stutter/repetition when switching presets.
- **Persistent `/247` Mode (`db/schema.sql`, `shared/models.py`, `db/queue_repo.py`, `bot/cogs/music.py`)**
  - Added `stay_247` column to `guild_state` (with automatic `ALTER TABLE` migration in `QueueRepository.init()`), `GuildState.stay_247`, and `QueueRepository.set_stay_247(...)`.
  - Added `/247` slash command to toggle staying in voice even when empty or idle.
- **Auto-Leave When Alone (`bot/cogs/events.py`, `bot/ui/controls.py`)**
  - Added `on_voice_state_update` listener and `_alone_disconnect_worker` with a 2-minute grace timer when no non-bot listeners remain in the voice channel (skipped when `24/7` mode is enabled, and cancelled if someone rejoins).
  - Added `cancel_alone_timer(player)` in `bot/ui/controls.py` and wired it into `/disconnect` and `MusicControls.stop_btn`.

### Verification
- Compiled modified modules with `py_compile` (`shared/models.py`, `db/queue_repo.py`, `bot/ui/controls.py`, `bot/ui/embeds.py`, `bot/cogs/music.py`, `bot/cogs/events.py`, exit code `0`).
- Verified `guild_state.stay_247` migration/persistence and `_alone_disconnect_worker` behavior (`FILTERS & 24/7 CHECKS PASSED`), and verified all 12 filter presets (`ALL 12 FILTER PRESETS PASSED`).

---

## 2027-01-01 — Sleep Timer (`/timer`)

Added a playback sleep timer so users can automatically stop playback and disconnect the bot after a set duration.

### Changes Made
- **Sleep Timer Command Group (`bot/cogs/music.py`)**
  - Added `/timer set <minutes>` (`1–1440` minutes) to schedule an automatic disconnect with a live Discord relative countdown (`<t:...:R>`). Setting a new timer replaces any existing one.
  - Added `/timer status` to display the remaining time (`Xh Ym Zs`) on the active timer.
  - Added `/timer cancel` to cancel an active sleep timer.
  - Added `_sleep_timer_worker(...)` to cancel background tasks, delete the Now Playing message, clear the guild queue in SQLite, disconnect from voice, and notify the channel when the timer expires.
- **Timer Cleanup on Disconnect (`bot/ui/controls.py`, `bot/cogs/music.py`)**
  - Added `cancel_sleep_timer(player)` helper in `bot/ui/controls.py` and wired it into both `/disconnect` and `MusicControls.stop_btn` (`⏹ Disconnect`) so manual disconnects cleanly cancel any active timer.

### Verification
- Compiled modified modules with `py_compile` on `bot/ui/controls.py` and `bot/cogs/music.py` (exit code `0`).
- Verified `_sleep_timer_worker` expiration cleanup and `cancel_sleep_timer` behavior with mocked async tests (`TIMER CHECKS PASSED`).

---

## 2026-12-31 — Logging, Weekly DB Cleanup, Startup Script & Queue Shuffle

Added operational improvements and queue shuffle support.

### Changes Made
- **Clean Console Logging (`shared/config.py`, `db/analytics.py`)**
  - Added `_OrionFormatter` with compact `HH:MM:SS` timestamps, padded level badges, aligned logger names, and automatic ANSI colors when running in an interactive TTY (plain text when redirected or `NO_COLOR` is set).
  - Set `discord`, `discord.http`, `discord.gateway`, and `wavelink` loggers to `WARNING` by default (configurable via `LOG_LEVEL`).
  - Routed `log_song` and `log_event` through `log.info(...)` instead of raw `print(...)`.
- **Weekly SQLite Cleanup (`db/cleanup.py`)**
  - Added standalone CLI script (`python -m db.cleanup`) to prune `queue_items` and `play_history` older than 7 days (`--days`) and idle default `guild_state` rows older than 30 days (`--guild-days`).
  - Runs `PRAGMA wal_checkpoint(TRUNCATE)` and `VACUUM` when rows are deleted, with `--dry-run`, `--db`, and `--no-vacuum` options.
- **Container Startup Script (`start.sh`)**
  - Added `start.sh` with `set -e`, `venv` setup/activation, `requirements.txt` installation, startup `python -m db.cleanup`, and `exec python bot.py` for clean signal handling.
- **Queue Shuffle (`db/queue_repo.py`, `bot/ui/controls.py`, `bot/cogs/music.py`)**
  - Added `QueueRepository.replace_queue(...)` to atomically sync shuffled queue order to SQLite.
  - Added `shuffle_player_queue(...)` helper, the `🔀 Shuffle` button (`shuffle_btn`) in `MusicControls`, and the `/shuffle` slash command.

---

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
