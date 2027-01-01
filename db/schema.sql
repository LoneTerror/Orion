-- Language-agnostic SQLite schema for Orion (WAL mode recommended for concurrent engine access)

CREATE TABLE IF NOT EXISTS guild_state (
    guild_id    INTEGER PRIMARY KEY,
    loop_mode   TEXT NOT NULL DEFAULT 'OFF', -- OFF | SONG | QUEUE
    ai_mode     INTEGER NOT NULL DEFAULT 0,  -- 0 | 1
    stay_247    INTEGER NOT NULL DEFAULT 0,  -- 0 | 1
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS queue_items (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id          INTEGER NOT NULL,
    position          INTEGER NOT NULL,
    title             TEXT NOT NULL,
    author            TEXT NOT NULL DEFAULT 'Unknown',
    uri               TEXT NOT NULL,
    length_ms         INTEGER NOT NULL DEFAULT 0,
    artwork           TEXT,
    source            TEXT NOT NULL DEFAULT 'youtube',
    stream_url        TEXT,
    requester_name    TEXT NOT NULL DEFAULT 'Unknown',
    requester_id      INTEGER NOT NULL DEFAULT 0,
    requester_mention TEXT NOT NULL DEFAULT 'Unknown',
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_queue_guild_pos ON queue_items (guild_id, position);

CREATE TABLE IF NOT EXISTS play_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    title      TEXT NOT NULL,
    played_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_history_guild_id ON play_history (guild_id, id DESC);
