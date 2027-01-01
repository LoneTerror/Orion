import asyncio
import sqlite3
from pathlib import Path

from shared.models import GuildState, TrackDTO

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class QueueRepository:
    """Async-safe SQLite repository for real-time queue, guild state, and play history."""

    def __init__(self, db_path: str = "orion_queue.db"):
        self.db_path = db_path
        self._lock = asyncio.Lock()
        self._conn: sqlite3.Connection | None = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn = conn
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            async with self._lock:
                if self._conn is not None:
                    await asyncio.to_thread(self._conn.close)
                    self._conn = None

    async def init(self) -> None:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")

        def _init() -> None:
            conn = self._get_conn()
            with conn:
                conn.executescript(schema)
                try:
                    conn.execute(
                        "ALTER TABLE guild_state ADD COLUMN stay_247 INTEGER NOT NULL DEFAULT 0"
                    )
                except sqlite3.OperationalError:
                    pass

        async with self._lock:
            await asyncio.to_thread(_init)

    async def get_guild_state(self, guild_id: int) -> GuildState:
        def _get() -> GuildState:
            row = self._get_conn().execute(
                "SELECT guild_id, loop_mode, ai_mode, stay_247 FROM guild_state WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
            if not row:
                return GuildState(guild_id=guild_id)
            return GuildState(
                guild_id=row["guild_id"],
                loop_mode=row["loop_mode"],
                ai_mode=bool(row["ai_mode"]),
                stay_247=bool(row["stay_247"]),
            )

        async with self._lock:
            return await asyncio.to_thread(_get)

    async def set_loop_mode(self, guild_id: int, loop_mode: str) -> None:
        def _set() -> None:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO guild_state (guild_id, loop_mode, updated_at)
                    VALUES (?, ?, datetime('now'))
                    ON CONFLICT(guild_id) DO UPDATE SET
                        loop_mode = excluded.loop_mode,
                        updated_at = excluded.updated_at
                    """,
                    (guild_id, loop_mode),
                )

        async with self._lock:
            await asyncio.to_thread(_set)

    async def set_ai_mode(self, guild_id: int, ai_mode: bool) -> None:
        def _set() -> None:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO guild_state (guild_id, ai_mode, updated_at)
                    VALUES (?, ?, datetime('now'))
                    ON CONFLICT(guild_id) DO UPDATE SET
                        ai_mode = excluded.ai_mode,
                        updated_at = excluded.updated_at
                    """,
                    (guild_id, int(ai_mode)),
                )

        async with self._lock:
            await asyncio.to_thread(_set)

    async def set_stay_247(self, guild_id: int, stay_247: bool) -> None:
        def _set() -> None:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO guild_state (guild_id, stay_247, updated_at)
                    VALUES (?, ?, datetime('now'))
                    ON CONFLICT(guild_id) DO UPDATE SET
                        stay_247 = excluded.stay_247,
                        updated_at = excluded.updated_at
                    """,
                    (guild_id, int(stay_247)),
                )

        async with self._lock:
            await asyncio.to_thread(_set)

    async def enqueue(self, guild_id: int, tracks: list[TrackDTO]) -> int:
        if not tracks:
            return 0

        def _enqueue() -> int:
            with self._get_conn() as conn:
                row = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) AS max_pos FROM queue_items WHERE guild_id = ?",
                    (guild_id,),
                ).fetchone()
                next_pos = int(row["max_pos"]) + 1
                rows = [
                    (
                        guild_id,
                        next_pos + idx,
                        t.title,
                        t.author,
                        t.uri,
                        t.length_ms,
                        t.artwork,
                        t.source,
                        t.stream_url,
                        t.requester_name,
                        t.requester_id,
                        t.requester_mention,
                    )
                    for idx, t in enumerate(tracks)
                ]
                conn.executemany(
                    """
                    INSERT INTO queue_items (
                        guild_id, position, title, author, uri, length_ms, artwork,
                        source, stream_url, requester_name, requester_id, requester_mention
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                return len(rows)

        async with self._lock:
            return await asyncio.to_thread(_enqueue)

    async def pop_next(self, guild_id: int) -> TrackDTO | None:
        def _pop() -> TrackDTO | None:
            with self._get_conn() as conn:
                row = conn.execute(
                    "SELECT * FROM queue_items WHERE guild_id = ? ORDER BY position ASC, id ASC LIMIT 1",
                    (guild_id,),
                ).fetchone()
                if not row:
                    return None
                conn.execute("DELETE FROM queue_items WHERE id = ?", (row["id"],))
                return TrackDTO.from_dict(dict(row))

        async with self._lock:
            return await asyncio.to_thread(_pop)

    async def remove_at(self, guild_id: int, index: int) -> TrackDTO | None:
        """Remove a queued item by 0-based index."""
        def _remove() -> TrackDTO | None:
            with self._get_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM queue_items WHERE guild_id = ? ORDER BY position ASC, id ASC",
                    (guild_id,),
                ).fetchall()
                if index < 0 or index >= len(rows):
                    return None
                target = rows[index]
                conn.execute("DELETE FROM queue_items WHERE id = ?", (target["id"],))
                return TrackDTO.from_dict(dict(target))

        async with self._lock:
            return await asyncio.to_thread(_remove)

    async def clear_queue(self, guild_id: int) -> None:
        def _clear() -> None:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM queue_items WHERE guild_id = ?", (guild_id,))

        async with self._lock:
            await asyncio.to_thread(_clear)

    async def replace_queue(self, guild_id: int, tracks: list[TrackDTO]) -> None:
        """Replace all queued items for a guild (e.g. after shuffling)."""
        def _replace() -> None:
            with self._get_conn() as conn:
                conn.execute("DELETE FROM queue_items WHERE guild_id = ?", (guild_id,))
                if not tracks:
                    return
                rows = [
                    (
                        guild_id,
                        idx,
                        t.title,
                        t.author,
                        t.uri,
                        t.length_ms,
                        t.artwork,
                        t.source,
                        t.stream_url,
                        t.requester_name,
                        t.requester_id,
                        t.requester_mention,
                    )
                    for idx, t in enumerate(tracks)
                ]
                conn.executemany(
                    """
                    INSERT INTO queue_items (
                        guild_id, position, title, author, uri, length_ms, artwork,
                        source, stream_url, requester_name, requester_id, requester_mention
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )

        async with self._lock:
            await asyncio.to_thread(_replace)

    async def push_history(self, guild_id: int, title: str, max_len: int = 25) -> None:
        def _push() -> None:
            with self._get_conn() as conn:
                conn.execute(
                    "INSERT INTO play_history (guild_id, title) VALUES (?, ?)",
                    (guild_id, title),
                )
                conn.execute(
                    """
                    DELETE FROM play_history
                    WHERE guild_id = ? AND id NOT IN (
                        SELECT id FROM play_history
                        WHERE guild_id = ?
                        ORDER BY id DESC
                        LIMIT ?
                    )
                    """,
                    (guild_id, guild_id, max_len),
                )

        async with self._lock:
            await asyncio.to_thread(_push)

    async def get_history(self, guild_id: int, limit: int = 25) -> list[str]:
        def _get() -> list[str]:
            rows = self._get_conn().execute(
                "SELECT title FROM play_history WHERE guild_id = ? ORDER BY id DESC LIMIT ?",
                (guild_id, limit),
            ).fetchall()
            return [r["title"] for r in reversed(rows)]

        async with self._lock:
            return await asyncio.to_thread(_get)
