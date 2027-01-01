import asyncio
import discord
import wavelink
from discord.ext import commands

from bot.ui.controls import (
    MusicControls,
    cancel_alone_timer,
    cancel_sleep_timer,
    clear_playing_status,
    refresh_now_playing_message,
    set_playing_status,
)
from bot.ui.embeds import now_playing_embed, update_progress_task
from db.analytics import log_song
from engine.ai_radio import ai_radio_next, ai_radio_pick
from engine.lyrics import fetch_synced_lyrics
from shared.config import log


async def _safe_delete(msg: discord.Message) -> None:
    try:
        await msg.delete()
    except Exception:
        pass


class WavelinkEvents(commands.Cog):
    """Handles Wavelink node and track lifecycle events."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_wavelink_node_ready(self, payload: wavelink.NodeReadyEventPayload) -> None:
        log.info(f"[Lavalink] Connected → {payload.node.identifier}")

    @commands.Cog.listener()
    async def on_wavelink_node_disconnected(
        self, payload: wavelink.NodeDisconnectedEventPayload
    ) -> None:
        log.warning(f"[Lavalink] Node disconnected → {payload.node.identifier}")
        ensure = getattr(self.bot, "ensure_lavalink_connected", None)
        if ensure:
            self.bot.loop.create_task(ensure())

    @commands.Cog.listener()
    async def on_wavelink_track_start(self, payload: wavelink.TrackStartEventPayload) -> None:
        player = payload.player
        if not player:
            return

        if not hasattr(player, "loop_mode"):
            player.loop_mode = "OFF"
        if not hasattr(player, "ai_mode"):
            player.ai_mode = False
        if not hasattr(player, "live_lyrics"):
            player.live_lyrics = True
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
        player._synced_lyrics = None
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

        embed = now_playing_embed(
            track,
            active_filter=getattr(player, "active_filter", "off"),
            sleep_timer_unix=getattr(player, "_sleep_timer_ends_unix", None),
            live_lyrics=player.live_lyrics,
        )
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

        self.bot.loop.create_task(set_playing_status(self.bot, player, track))
        if player.live_lyrics:
            async def _load_synced_for_track() -> None:
                synced = await fetch_synced_lyrics(track.title, track.author)
                if synced and player.current is track:
                    player._synced_lyrics = synced
                    await refresh_now_playing_message(player, repo=self.bot.repo)

            self.bot.loop.create_task(_load_synced_for_track())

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

        if loop_mode == "SONG" and not was_skipped:
            await player.play(payload.track)
            return
        if loop_mode == "QUEUE":
            await player.queue.put_wait(payload.track)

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

            await ai_radio_next(
                player,
                payload.track,
                self.bot.user.id,
                self.bot.engine,
                self.bot.repo,
            )
            return

        self.bot.loop.create_task(clear_playing_status(self.bot, player))

    async def _alone_disconnect_worker(self, vc: wavelink.Player, delay_seconds: int = 120) -> None:
        try:
            await asyncio.sleep(delay_seconds)
            vc._alone_timer_task = None
            if not vc.connected or not vc.channel:
                return

            if any(not m.bot for m in vc.channel.members):
                return

            if getattr(vc, "stay_247", False):
                return

            cancel_sleep_timer(vc)
            for attr in ("progress_task", "_ai_prefetch_task"):
                task = getattr(vc, attr, None)
                if task and not task.done():
                    task.cancel()

            last = getattr(vc, "last_msg", None)
            if last:
                try:
                    await last.delete()
                except Exception:
                    pass

            if vc.guild:
                await self.bot.repo.clear_queue(vc.guild.id)
            await clear_playing_status(self.bot, vc)
            await vc.disconnect()

            home = getattr(vc, "home", None)
            if home:
                try:
                    await home.send("👋 Left voice channel after 2 minutes with no listeners.")
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        vc = member.guild.voice_client
        if not vc:
            return

        if self.bot.user and member.id == self.bot.user.id and after.channel is None:
            cancel_alone_timer(vc)
            cancel_sleep_timer(vc)
            self.bot.loop.create_task(clear_playing_status(self.bot, vc))
            return

        if not vc.connected or not vc.channel:
            return

        has_listeners = any(not m.bot for m in vc.channel.members)
        if has_listeners:
            cancel_alone_timer(vc)
            return

        if getattr(vc, "stay_247", None) is None:
            state = await self.bot.repo.get_guild_state(member.guild.id)
            vc.stay_247 = state.stay_247

        if vc.stay_247:
            return

        existing = getattr(vc, "_alone_timer_task", None)
        if existing is None or existing.done():
            vc._alone_timer_task = self.bot.loop.create_task(
                self._alone_disconnect_worker(vc, delay_seconds=120)
            )
