import asyncio
import time
import discord
import wavelink
from discord import app_commands
from discord.ext import commands

from bot.ui.controls import (
    MusicControls,
    cancel_alone_timer,
    cancel_sleep_timer,
    shuffle_player_queue,
    skip_feedback_label,
)
from bot.ui.embeds import build_queue_embed, now_playing_embed
from engine.ai_radio import resolve_playable


class Music(commands.Cog):
    """Slash commands for music playback, queue management, and bot utility."""

    loop_group = app_commands.Group(name="loop", description="Manage loop settings")
    timer_group = app_commands.Group(name="timer", description="Manage playback sleep timer")

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ── Loop command group ────────────────────────────────────────────────────
    @loop_group.command(name="set", description="Enable looping for song or queue")
    @app_commands.describe(target="What to loop", state="Enable or disable")
    @app_commands.choices(
        target=[
            app_commands.Choice(name="Current Song", value="song"),
            app_commands.Choice(name="Entire Queue", value="queue"),
        ],
        state=[
            app_commands.Choice(name="On", value="on"),
            app_commands.Choice(name="Off", value="off"),
        ],
    )
    async def loop_set(
        self,
        interaction: discord.Interaction,
        target: app_commands.Choice[str],
        state: app_commands.Choice[str],
    ):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)

        if state.value == "off":
            if getattr(vc, "loop_mode", "OFF") == "OFF":
                return await interaction.response.send_message(
                    "⚠️ Loop already disabled.", ephemeral=True
                )
            vc.loop_mode = "OFF"
            await self.bot.repo.set_loop_mode(interaction.guild.id, "OFF")
            return await interaction.response.send_message("➡️ Looping **disabled**.")

        target_mode = "SONG" if target.value == "song" else "QUEUE"
        if getattr(vc, "loop_mode", "OFF") == target_mode:
            return await interaction.response.send_message(
                f"⚠️ {target_mode} loop already active!", ephemeral=True
            )
        vc.loop_mode = target_mode
        await self.bot.repo.set_loop_mode(interaction.guild.id, target_mode)
        icon = "🔂" if target_mode == "SONG" else "🔁"
        await interaction.response.send_message(
            f"{icon} Looping **{target_mode.capitalize()}** enabled."
        )

    @loop_group.command(name="off", description="Disable all looping")
    async def loop_off(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        if getattr(vc, "loop_mode", "OFF") == "OFF":
            return await interaction.response.send_message(
                "⚠️ Loop already disabled.", ephemeral=True
            )
        vc.loop_mode = "OFF"
        await self.bot.repo.set_loop_mode(interaction.guild.id, "OFF")
        await interaction.response.send_message("➡️ Looping **disabled**.")

    @loop_group.command(name="status", description="Check current loop mode")
    async def loop_status(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        mode = getattr(vc, "loop_mode", "OFF")
        labels = {
            "OFF": "➡️ Loop **disabled**",
            "SONG": "🔂 Looping **current song**",
            "QUEUE": "🔁 Looping **entire queue**",
        }
        await interaction.response.send_message(
            labels.get(mode, "➡️ Loop **disabled**"), ephemeral=True
        )

    # ── Sleep timer command group ─────────────────────────────────────────────
    async def _sleep_timer_worker(
        self,
        vc: wavelink.Player,
        delay_seconds: int,
        channel: discord.abc.Messageable | None,
    ) -> None:
        try:
            await asyncio.sleep(delay_seconds)
            vc._sleep_timer_task = None
            vc._sleep_timer_ends_at = None
            if not vc.connected:
                return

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
            await vc.disconnect()

            target = channel or getattr(vc, "home", None)
            if target:
                try:
                    await target.send("⏲️ Sleep timer ended — disconnected from voice.")
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass

    @timer_group.command(name="set", description="Stop playback and disconnect after N minutes")
    @app_commands.describe(minutes="Duration in minutes (1–1440)")
    async def timer_set(
        self,
        interaction: discord.Interaction,
        minutes: app_commands.Range[int, 1, 1440],
    ):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)

        cancel_sleep_timer(vc)
        delay_seconds = minutes * 60
        vc._sleep_timer_ends_at = time.monotonic() + delay_seconds
        vc._sleep_timer_task = asyncio.create_task(
            self._sleep_timer_worker(vc, delay_seconds, interaction.channel)
        )
        ends_unix = int(time.time()) + delay_seconds
        unit = "minute" if minutes == 1 else "minutes"
        await interaction.response.send_message(
            f"⏲️ Sleep timer set for **{minutes} {unit}** (ends <t:{ends_unix}:R>)."
        )

    @timer_group.command(name="status", description="Check remaining time on the sleep timer")
    async def timer_status(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)

        task = getattr(vc, "_sleep_timer_task", None)
        ends_at = getattr(vc, "_sleep_timer_ends_at", None)
        if not task or task.done() or ends_at is None:
            return await interaction.response.send_message(
                "⏲️ No sleep timer is currently active.", ephemeral=True
            )

        remaining = max(0, int(ends_at - time.monotonic()))
        mins, secs = divmod(remaining, 60)
        hours, mins = divmod(mins, 60)
        parts = []
        if hours:
            parts.append(f"{hours}h")
        if mins or hours:
            parts.append(f"{mins}m")
        parts.append(f"{secs}s")
        await interaction.response.send_message(
            f"⏲️ Sleep timer active — **{' '.join(parts)}** remaining.", ephemeral=True
        )

    @timer_group.command(name="cancel", description="Cancel the active sleep timer")
    async def timer_cancel(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        if not cancel_sleep_timer(vc):
            return await interaction.response.send_message(
                "⚠️ No sleep timer is currently active.", ephemeral=True
            )
        await interaction.response.send_message("⏹️ Sleep timer **cancelled**.")

    # ── Playback & queue commands ─────────────────────────────────────────────
    @app_commands.command(name="play", description="Play a song or playlist.")
    @app_commands.describe(search_term="Song name, YouTube URL, or Spotify link")
    async def play(self, interaction: discord.Interaction, search_term: str):
        try:
            await interaction.response.defer()
        except discord.errors.NotFound:
            return

        if not interaction.user.voice:
            return await interaction.followup.send(
                "❌ You must be in a voice channel!", ephemeral=True
            )

        vc: wavelink.Player = interaction.guild.voice_client
        if not vc:
            connect_coro = interaction.user.voice.channel.connect(cls=wavelink.Player)
            search_coro = self.bot.engine.search(search_term)
            vc_res, response = await asyncio.gather(
                connect_coro, search_coro, return_exceptions=True
            )
            if isinstance(vc_res, Exception):
                return await interaction.followup.send(f"❌ Failed to connect: {vc_res}")
            vc = vc_res
            if isinstance(response, Exception):
                return await interaction.followup.send(
                    f"❌ Search failed for `{search_term}`: {response}", ephemeral=True
                )
        else:
            if vc.channel.id != interaction.user.voice.channel.id:
                await asyncio.gather(
                    vc.move_to(interaction.user.voice.channel),
                    interaction.followup.send(
                        f"🚚 Moved to **{interaction.user.voice.channel.name}**!", ephemeral=True
                    ),
                )
            response = await self.bot.engine.search(search_term)

        vc.home = interaction.channel
        if not hasattr(vc, "loop_mode") or not hasattr(vc, "ai_mode") or not hasattr(vc, "stay_247"):
            state = await self.bot.repo.get_guild_state(interaction.guild.id)
            if not hasattr(vc, "loop_mode"):
                vc.loop_mode = state.loop_mode
            if not hasattr(vc, "ai_mode"):
                vc.ai_mode = state.ai_mode
            if not hasattr(vc, "stay_247"):
                vc.stay_247 = state.stay_247
        if not hasattr(vc, "history_buffer"):
            vc.history_buffer = await self.bot.repo.get_history(interaction.guild.id, limit=25)

        if not response.tracks:
            return await interaction.followup.send(
                f"❌ Nothing found for `{search_term}`.", ephemeral=True
            )

        for t in response.tracks:
            t.requester_name = interaction.user.name
            t.requester_id = interaction.user.id
            t.requester_mention = interaction.user.mention

        if response.is_playlist:
            playables = [
                p
                for p in await asyncio.gather(
                    *(resolve_playable(dto, self.bot.engine) for dto in response.tracks)
                )
                if p is not None
            ]
            if not playables:
                return await interaction.followup.send(
                    f"❌ Could not load tracks from `{search_term}`.", ephemeral=True
                )
            if not vc.playing and vc.queue.is_empty:
                await vc.play(playables[0])
                for p in playables[1:]:
                    await vc.queue.put_wait(p)
                if response.tracks[1:]:
                    self.bot.loop.create_task(
                        self.bot.repo.enqueue(interaction.guild.id, response.tracks[1:])
                    )
            else:
                for p in playables:
                    await vc.queue.put_wait(p)
                self.bot.loop.create_task(
                    self.bot.repo.enqueue(interaction.guild.id, response.tracks)
                )
            await interaction.followup.send(
                f"✅ Added playlist **{response.playlist_name}** ({len(playables)} songs)."
            )
        else:
            dto = response.tracks[0]
            playable = await resolve_playable(dto, self.bot.engine)
            if not playable:
                return await interaction.followup.send(
                    f"❌ Could not resolve playable stream for `{search_term}`.", ephemeral=True
                )
            if not vc.playing and vc.queue.is_empty:
                await vc.play(playable)
                await interaction.followup.send(f"▶️ Playing **{playable.title}**.")
            else:
                await vc.queue.put_wait(playable)
                self.bot.loop.create_task(self.bot.repo.enqueue(interaction.guild.id, [dto]))
                await interaction.followup.send(f"✅ Added **{playable.title}** to the queue.")

    @app_commands.command(name="nowplaying", description="Shows the currently playing song.")
    async def nowplaying(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc or not vc.current:
            return await interaction.response.send_message("Nothing is playing.", ephemeral=True)

        view = MusicControls(vc, repo=self.bot.repo)
        await interaction.response.send_message(
            embed=now_playing_embed(vc.current, vc.position), view=view
        )
        msg = await interaction.original_response()
        last = getattr(vc, "last_msg", None)
        if last:
            try:
                await last.delete()
            except Exception:
                pass
        vc.last_msg = msg
        vc.home = interaction.channel

    @app_commands.command(name="skip", description="Skips the current song.")
    async def skip(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc or not vc.playing:
            return await interaction.response.send_message("Nothing to skip.", ephemeral=True)

        vc.skipping = True
        loop_mode = getattr(vc, "loop_mode", "OFF")
        ai_mode = getattr(vc, "ai_mode", False)

        if vc.queue.is_empty and loop_mode == "OFF" and not ai_mode:
            await vc.skip(force=True)
            return await interaction.response.send_message("Queue finished.", ephemeral=True)

        await vc.skip(force=True)
        await interaction.response.send_message(
            skip_feedback_label(loop_mode, ai_mode), ephemeral=True
        )

    @app_commands.command(name="queue", description="Shows the current queue.")
    async def queue(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        await interaction.response.send_message(embed=build_queue_embed(vc))

    @app_commands.command(name="shuffle", description="Shuffles the current queue.")
    async def shuffle(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        if len(vc.queue) < 2:
            return await interaction.response.send_message(
                "⚠️ Need at least 2 songs in the queue to shuffle.", ephemeral=True
            )
        await interaction.response.defer()
        count = await shuffle_player_queue(vc, repo=self.bot.repo, guild_id=interaction.guild.id)
        await interaction.followup.send(f"🔀 Shuffled **{count}** songs in the queue.")

    @app_commands.command(name="remove", description="Removes a song from the queue by position.")
    @app_commands.describe(index="Position in queue (see /queue)")
    async def remove(self, interaction: discord.Interaction, index: int):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        if vc.queue.is_empty:
            return await interaction.response.send_message("Queue is empty.", ephemeral=True)
        if index < 1 or index > len(vc.queue):
            return await interaction.response.send_message(
                f"❌ Index must be 1–{len(vc.queue)}.", ephemeral=True
            )
        removed = vc.queue[index - 1]
        del vc.queue[index - 1]
        await self.bot.repo.remove_at(interaction.guild.id, index - 1)
        await interaction.response.send_message(f"🗑️ Removed **{removed.title}**.")

    @app_commands.command(name="disconnect", description="Disconnects the bot from voice.")
    async def disconnect(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        last = getattr(vc, "last_msg", None)
        if last:
            try:
                await last.delete()
            except Exception:
                pass
        cancel_sleep_timer(vc)
        cancel_alone_timer(vc)
        await self.bot.repo.clear_queue(interaction.guild.id)
        await vc.disconnect()
        await interaction.response.send_message("Disconnected.")

    @app_commands.command(name="filter", description="Apply a real-time audio filter preset.")
    @app_commands.describe(preset="Audio filter preset to apply")
    @app_commands.choices(
        preset=[
            app_commands.Choice(name="Off (Reset)", value="off"),
            app_commands.Choice(name="Bass Boost", value="bassboost"),
            app_commands.Choice(name="Nightcore", value="nightcore"),
            app_commands.Choice(name="Vaporwave", value="vaporwave"),
            app_commands.Choice(name="8D", value="8d"),
            app_commands.Choice(name="Karaoke", value="karaoke"),
        ]
    )
    async def audio_filter(
        self,
        interaction: discord.Interaction,
        preset: app_commands.Choice[str],
    ):
        vc = interaction.guild.voice_client
        if not vc or not vc.playing:
            return await interaction.response.send_message(
                "Nothing is playing right now.", ephemeral=True
            )

        await interaction.response.defer()
        filters = wavelink.Filters()
        if preset.value == "bassboost":
            filters.equalizer.set(
                bands=[
                    {"band": 0, "gain": 0.2},
                    {"band": 1, "gain": 0.15},
                    {"band": 2, "gain": 0.1},
                    {"band": 3, "gain": 0.05},
                ]
            )
        elif preset.value == "nightcore":
            filters.timescale.set(speed=1.25, pitch=1.25, rate=1.0)
        elif preset.value == "vaporwave":
            filters.timescale.set(speed=0.85, pitch=0.85, rate=1.0)
        elif preset.value == "8d":
            filters.rotation.set(rotation_hz=0.2)
        elif preset.value == "karaoke":
            filters.karaoke.set(level=1.0, mono_level=1.0, filter_band=220.0, filter_width=100.0)

        await vc.set_filters(filters, seek=True)
        vc.active_filter = preset.value
        if preset.value == "off":
            await interaction.followup.send("🎛️ Audio filter **reset**.")
        else:
            await interaction.followup.send(f"🎛️ Audio filter set to **{preset.name}**.")

    @app_commands.command(
        name="247",
        description="Toggle 24/7 mode (stay in voice channel even when empty or idle).",
    )
    async def stay_247(self, interaction: discord.Interaction):
        state = await self.bot.repo.get_guild_state(interaction.guild.id)
        vc = interaction.guild.voice_client
        current = getattr(vc, "stay_247", state.stay_247) if vc else state.stay_247
        enabled = not current

        await self.bot.repo.set_stay_247(interaction.guild.id, enabled)
        if vc:
            vc.stay_247 = enabled
            if enabled:
                cancel_alone_timer(vc)

        if enabled:
            await interaction.response.send_message(
                "♾️ **24/7 Mode enabled** — I'll stay in voice even when everyone leaves."
            )
        else:
            await interaction.response.send_message(
                "👋 **24/7 Mode disabled** — I'll leave after 2 minutes if the channel is empty."
            )

    @app_commands.command(name="ping", description="Shows bot latency.")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            f"🏓 Pong! `{round(self.bot.latency * 1000)} ms`"
        )
