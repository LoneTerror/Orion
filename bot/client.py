import asyncio
import discord
import wavelink
from discord.ext import commands

from bot.cogs.events import WavelinkEvents
from bot.cogs.music import Music
from db.queue_repo import QueueRepository
from engine import create_engine
from engine.base import MusicEngine
from shared.config import DB_PATH, WEB_ENABLED, build_lavalink_nodes, log
from web.server import WebViewer


class Orion(commands.Bot):
    """Main Discord bot client wiring the pluggable MusicEngine, QueueRepository, and Cogs."""

    def __init__(self, engine: MusicEngine | None = None, repo: QueueRepository | None = None):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.voice_states = True  # Explicitly required for Voice functionality
        super().__init__(command_prefix=" ", intents=intents)
        self.engine: MusicEngine = engine or create_engine()
        self.repo: QueueRepository = repo or QueueRepository(DB_PATH)
        self.web_viewer: WebViewer | None = WebViewer(self) if WEB_ENABLED else None
        self._lavalink_lock = asyncio.Lock()
        self._lavalink_node_index = 0

    async def ensure_lavalink_connected(self) -> bool:
        """Ensure a Lavalink node is CONNECTED, auto-switching across configured nodes."""
        if any(
            node.status is wavelink.NodeStatus.CONNECTED
            for node in wavelink.Pool.nodes.values()
        ):
            return True

        async with self._lavalink_lock:
            if any(
                node.status is wavelink.NodeStatus.CONNECTED
                for node in wavelink.Pool.nodes.values()
            ):
                return True

            candidates = build_lavalink_nodes()
            if not candidates:
                return False

            total = len(candidates)
            start_idx = self._lavalink_node_index % total
            ordered = candidates[start_idx:] + candidates[:start_idx]

            for offset, candidate in enumerate(ordered):
                for node in list(wavelink.Pool.nodes.values()):
                    try:
                        await node.close()
                    except Exception:
                        pass

                try:
                    log.info(
                        f"[Lavalink] Trying node {candidate.identifier} ({candidate.uri})…"
                    )
                    await asyncio.wait_for(
                        wavelink.Pool.connect(client=self, nodes=[candidate]),
                        timeout=8.0,
                    )
                except Exception as e:
                    log.warning(
                        f"[Lavalink] Node {candidate.identifier} failed: {e}"
                    )
                    try:
                        await candidate.close()
                    except Exception:
                        pass
                    continue

                if any(
                    node.status is wavelink.NodeStatus.CONNECTED
                    for node in wavelink.Pool.nodes.values()
                ):
                    self._lavalink_node_index = (start_idx + offset + 1) % total
                    log.info(f"[Lavalink] Active node → {candidate.identifier}")
                    return True

            self._lavalink_node_index = (start_idx + 1) % total
            return False

    async def setup_hook(self) -> None:
        await self.repo.init()
        log.info(f"Queue DB initialized at {self.repo.db_path}")

        nodes = build_lavalink_nodes()
        log.info(f"Connecting to {len(nodes)} configured Lavalink node(s)…")
        await self.ensure_lavalink_connected()

        await self.add_cog(WavelinkEvents(self))
        await self.add_cog(Music(self))

        if self.web_viewer is not None:
            try:
                await self.web_viewer.start()
            except Exception as e:
                log.warning(f"[WebViewer] Failed to start: {e}")

    async def close(self) -> None:
        log.info("Initiating graceful shutdown...")

        if self.web_viewer is not None:
            try:
                await self.web_viewer.stop()
            except Exception as e:
                log.warning(f"Error stopping WebViewer: {e}")

        for node in wavelink.Pool.nodes.values():
            try:
                log.info(f"Closing Lavalink node: {node.identifier}")
                await node.close()
            except Exception as e:
                log.warning(f"Error closing node {node.identifier}: {e}")

        log.info("Closing Discord connection...")
        await super().close()

        # Flush TCP buffer so Wavelink and Discord sessions close cleanly
        await asyncio.sleep(0.25)

    async def on_ready(self) -> None:
        log.info(f"Logged in as {self.user} (ID: {self.user.id})")
        try:
            synced = await self.tree.sync()
            log.info(f"Slash commands synced globally: {len(synced)} commands.")
        except Exception as e:
            log.error(f"Failed to sync commands: {e}")
