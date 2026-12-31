import argparse
import sqlite3
from pathlib import Path

from shared.config import DB_PATH, log


def cleanup_database(
    db_path: str = DB_PATH,
    retention_days: int = 7,
    guild_retention_days: int = 30,
    dry_run: bool = False,
    vacuum: bool = True,
) -> dict[str, int]:
    """Remove stale rows older than the retention window and compact the SQLite WAL/DB."""
    path = Path(db_path)
    if not path.exists():
        log.warning(f"[DB Cleanup] Database not found at {path} — skipping.")
        return {"queue_items": 0, "play_history": 0, "guild_state": 0}

    if retention_days < 1 or guild_retention_days < 1:
        raise ValueError("Retention days must be >= 1.")

    queue_cutoff = f"-{retention_days} days"
    guild_cutoff = f"-{guild_retention_days} days"

    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA busy_timeout=5000;")

        if dry_run:
            q_count = conn.execute(
                "SELECT COUNT(*) FROM queue_items WHERE created_at < datetime('now', ?)",
                (queue_cutoff,),
            ).fetchone()[0]
            h_count = conn.execute(
                "SELECT COUNT(*) FROM play_history WHERE played_at < datetime('now', ?)",
                (queue_cutoff,),
            ).fetchone()[0]
            g_count = conn.execute(
                """
                SELECT COUNT(*) FROM guild_state
                WHERE updated_at < datetime('now', ?)
                  AND loop_mode = 'OFF' AND ai_mode = 0
                """,
                (guild_cutoff,),
            ).fetchone()[0]
            log.info(
                f"[DB Cleanup] Dry run ({path}): would delete "
                f"queue_items={q_count}, play_history={h_count}, guild_state={g_count}"
            )
            return {"queue_items": q_count, "play_history": h_count, "guild_state": g_count}

        with conn:
            q_cur = conn.execute(
                "DELETE FROM queue_items WHERE created_at < datetime('now', ?)",
                (queue_cutoff,),
            )
            h_cur = conn.execute(
                "DELETE FROM play_history WHERE played_at < datetime('now', ?)",
                (queue_cutoff,),
            )
            g_cur = conn.execute(
                """
                DELETE FROM guild_state
                WHERE updated_at < datetime('now', ?)
                  AND loop_mode = 'OFF' AND ai_mode = 0
                """,
                (guild_cutoff,),
            )

        deleted = {
            "queue_items": q_cur.rowcount,
            "play_history": h_cur.rowcount,
            "guild_state": g_cur.rowcount,
        }

        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        if vacuum and sum(deleted.values()) > 0:
            conn.execute("VACUUM;")

        log.info(
            f"[DB Cleanup] Completed ({path}): deleted "
            f"queue_items={deleted['queue_items']}, "
            f"play_history={deleted['play_history']}, "
            f"guild_state={deleted['guild_state']}"
        )
        return deleted
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Weekly SQLite cleanup for Orion.")
    parser.add_argument("--db", default=DB_PATH, help=f"Path to SQLite DB (default: {DB_PATH})")
    parser.add_argument(
        "--days", type=int, default=7, help="Delete queue/history older than N days (default: 7)"
    )
    parser.add_argument(
        "--guild-days",
        type=int,
        default=30,
        help="Delete idle default guild_state rows older than N days (default: 30)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview counts without deleting")
    parser.add_argument("--no-vacuum", action="store_true", help="Skip VACUUM after cleanup")
    args = parser.parse_args()

    cleanup_database(
        db_path=args.db,
        retention_days=args.days,
        guild_retention_days=args.guild_days,
        dry_run=args.dry_run,
        vacuum=not args.no_vacuum,
    )


if __name__ == "__main__":
    main()
