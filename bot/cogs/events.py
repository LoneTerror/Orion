import asyncio
import discord
import wavelink
from discord.ext import commands

from bot.ui.controls import MusicControls
from bot.ui.embeds import now_playing_embed, update_progress_task
from db.analytics import log_song
from engine.ai_radio import ai_radio_next, ai_radio_pick
from shared.config import SKIP_SFX_URL, log


async def _safe_delete(msg: discord.Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


class WavelinkEvents(commands.Cog):
    """Handles Wavelink node and track lifecycle events."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._skip_sfx_track: wavelink.Playable | None = None

    async def _get_skip_sfx_track(self) -> wavelink.Playable | None:
        """Resolve and cache the skip sound effect track."""
        if not SKIP_SFX_URL:
            return None
        if self._skip_sfx_track is not None:
            return self._skip_sfx_track
        try:
            results = await wavelink.Playable.search(SKIP_SFX_URL)
            if not results:
                return None
            track = results.tracks[0] if isinstance(results, wavelink.Playlist) else results[0]
            track.extras.is_skip_sfx = True
            self._skip_sfx_track = track
            return track
        except Exception as e:
            log.warning(f"[SkipSFX] Failed to load {SKIP_SFX_URL}: {e}")
            return None

    @commands.Cog.listener()
    async def on_wavelink_node_ready(self, payload: wavelink.NodeReadyEventPayload) -> None:
        log.info(f"[Lavalink] Connected → {payload.node.identifier}")
        self.bot.loop.create_task(self._get_skip_sfx_track())

    @commands.Cog.listener()
    async def on_wavelink_track_start(self, payload: wavelink.TrackStartEventPayload) -> None:
        player = payload.player
        if not player:
            return
        if getattr(payload.track.extras, "is_skip_sfx", False):
            return

        if not hasattr(player, "loop_mode"):
            player.loop_mode = "OFF"
        if not hasattr(player, "ai_mode"):
            player.ai_mode = False
        if not hasattr(player, "history_buffer"):
            player.history_buffer = []
        player.skipping = False

        last_msg = getattr(player, "last_msg", None)
        if last_msg:
            self.bot.loop.create_task(_safe_delete(last_msg))

        task = getattr(player, "progress_task", None)
        if task:
            task.cancel()

        prefetch_task = getattr(player, "_ai_prefetch_task", None)
        if prefetch_task and not prefetch_task.done():
            prefetch_task.cancel()
        player._ai_prefetch_task = None

        track = payload.track
        player.history_buffer.append(track.title)
        if len(player.history_buffer) > 25:
            player.history_buffer.pop(0)

        if player.guild:
            self.bot.loop.create_task(
                self.bot.repo.push_history(player.guild.id, track.title, max_len=25)
            )

        self.bot.loop.create_task(
            asyncio.to_thread(
                log_song,
                {
                    "guild_name": player.guild.name,
                    "guild_id": player.guild.id,
                    "title": track.title,
                    "url": track.uri,
                    "requester_name": getattr(track.extras, "requester_name", "Unknown"),
                    "requester_id": getattr(track.extras, "requester_id", 0),
                },
            )
        )

        embed = now_playing_embed(track)
        view = MusicControls(player, repo=self.bot.repo)
        if player.loop_mode == "SONG":
            for child in view.children:
                if child.custom_id == "loop":
                    child.label, child.style = "🔂 Song On", discord.ButtonStyle.success
        if player.ai_mode:
            for child in view.children:
                if child.custom_id == "ai_mode":
                    child.label, child.style = "🤖 AI On", discord.ButtonStyle.success

        home = getattr(player, "home", None)
        if home:
            msg = await home.send(embed=embed, view=view)
            player.last_msg = msg
            player.progress_task = self.bot.loop.create_task(update_progress_task(player))

        if player.ai_mode and player.queue.is_empty and self.bot.user:
            player._ai_prefetch_task = self.bot.loop.create_task(
                ai_radio_pick(
                    player,
                    track,
                    self.bot.user.id,
                    self.bot.engine,
                    self.bot.repo,
                )
            )

    @commands.Cog.listener()
    async def on_wavelink_track_end(self, payload: wavelink.TrackEndEventPayload) -> None:
        player = payload.player
        if not player:
            return

        task = getattr(player, "progress_task", None)
        if task:
            task.cancel()

        loop_mode = getattr(player, "loop_mode", "OFF")
        ai_mode = getattr(player, "ai_mode", False)
        was_skipped = getattr(player, "skipping", False)

        is_sfx = bool(getattr(payload.track.extras, "is_skip_sfx", False))
        if not is_sfx:
            if loop_mode == "SONG" and not was_skipped:
                await player.play(payload.track)
                return
            if loop_mode == "QUEUE":
                await player.queue.put_wait(payload.track)

            if was_skipped:
                player.skipping = False
                player._last_real_track = payload.track
                if (
                    ai_mode
                    and player.queue.is_empty
                    and self.bot.user
                    and (
                        getattr(player, "_ai_prefetch_task", None) is None
                        or player._ai_prefetch_task.done()
                    )
                ):
                    player._ai_prefetch_task = self.bot.loop.create_task(
                        ai_radio_pick(
                            player,
                            payload.track,
                            self.bot.user.id,
                            self.bot.engine,
                            self.bot.repo,
                        )
                    )
                sfx = await self._get_skip_sfx_track()
                if sfx is not None:
                    try:
                        await player.play(sfx)
                        return
                    except Exception as e:
                        log.warning(f"[SkipSFX] Failed to play skip SFX: {e}")
                        self._skip_sfx_track = None

        if not player.queue.is_empty:
            next_track = player.queue.get()
            await player.play(next_track)
            if player.guild:
                self.bot.loop.create_task(self.bot.repo.pop_next(player.guild.id))
            return

        if ai_mode:
            prefetch_task = getattr(player, "_ai_prefetch_task", None)
            player._ai_prefetch_task = None
            if prefetch_task is not None:
                try:
                    playable = await prefetch_task
                    if playable:
                        await player.play(playable)
                        return
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass

            seed_track = getattr(player, "_last_real_track", None) or payload.track
            player._last_real_track = None
            await ai_radio_next(
                player,
                seed_track,
                self.bot.user.id,
                self.bot.engine,
                self.bot.repo,
            )
