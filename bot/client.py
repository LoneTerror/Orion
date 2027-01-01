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

    async def ensure_lavalink_connected(self) -> bool:
        """Ensure at least one Lavalink node in wavelink.Pool is CONNECTED."""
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

            for node in list(wavelink.Pool.nodes.values()):
                try:
                    await node.close()
                except Exception:
                    pass

            try:
                await wavelink.Pool.connect(client=self, nodes=build_lavalink_nodes())
            except Exception as e:
                log.error(f"Lavalink reconnect error: {e}")
                return False

            return any(
                node.status is wavelink.NodeStatus.CONNECTED
                for node in wavelink.Pool.nodes.values()
            )

    async def setup_hook(self) -> None:
        await self.repo.init()
        log.info(f"Queue DB initialized at {self.repo.db_path}")

        nodes = build_lavalink_nodes()
        log.info(f"Connecting to {len(nodes)} Lavalink node(s)…")

        try:
            await wavelink.Pool.connect(client=self, nodes=nodes)
        except Exception as e:
            log.error(f"Lavalink connect error: {e}")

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
