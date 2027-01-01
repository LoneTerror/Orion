import asyncio
import time
import discord
import wavelink

from bot.ui.embeds import (
    build_queue_embed,
    build_song_info_embed,
    build_timer_embed,
    format_now_playing_description,
)
from db.analytics import log_event
from db.queue_repo import QueueRepository
from engine.ai_radio import ai_radio_pick
from engine.lyrics import fetch_lyrics, fetch_synced_lyrics
from shared.config import log
from shared.models import TrackDTO


def _playable_to_dto(track: wavelink.Playable) -> TrackDTO:
    return TrackDTO(
        title=track.title,
        author=track.author,
        uri=track.uri or "",
        length_ms=int(track.length or 0),
        artwork=track.artwork,
        source=str(getattr(track, "source", "youtube")),
        requester_name=getattr(track.extras, "requester_name", "Unknown"),
        requester_id=getattr(track.extras, "requester_id", 0),
        requester_mention=getattr(track.extras, "requester_mention", "Unknown"),
    )


async def shuffle_player_queue(
    player: wavelink.Player,
    repo: QueueRepository | None = None,
    guild_id: int | None = None,
) -> int:
    """Shuffle the player's in-memory queue and sync the new order to SQLite."""
    count = len(player.queue)
    if count < 2:
        return count
    player.queue.shuffle()
    if repo and guild_id is not None:
        dtos = [_playable_to_dto(t) for t in player.queue]
        await repo.replace_queue(guild_id, dtos)
    return count


async def clear_player_queue(
    player: wavelink.Player,
    repo: QueueRepository | None = None,
    guild_id: int | None = None,
) -> int:
    """Clear the player's in-memory queue and SQLite queue, returning cleared count."""
    count = len(player.queue)
    if count == 0:
        return 0
    player.queue.clear()
    if repo and guild_id is not None:
        await repo.clear_queue(guild_id)
    return count


FILTER_PRESETS: dict[str, str] = {
    "off": "Off (Reset)",
    "bassboost": "Bass Boost",
    "trebleboost": "Treble Boost",
    "pop": "Pop",
    "rock": "Rock",
    "classical": "Classical",
    "lofi": "Lo-Fi",
    "slowed": "Slowed",
    "nightcore": "Nightcore",
    "vaporwave": "Vaporwave",
    "8d": "8D",
    "karaoke": "Karaoke",
}


async def apply_filter_preset(player: wavelink.Player, preset_value: str) -> str:
    """Apply a named audio filter preset to the player and return its display label."""
    filters = wavelink.Filters()
    if preset_value == "bassboost":
        filters.equalizer.set(
            bands=[
                {"band": 0, "gain": 0.2},
                {"band": 1, "gain": 0.15},
                {"band": 2, "gain": 0.1},
                {"band": 3, "gain": 0.05},
            ]
        )
    elif preset_value == "trebleboost":
        filters.equalizer.set(
            bands=[
                {"band": 10, "gain": 0.1},
                {"band": 11, "gain": 0.15},
                {"band": 12, "gain": 0.2},
                {"band": 13, "gain": 0.2},
                {"band": 14, "gain": 0.2},
            ]
        )
    elif preset_value == "pop":
        filters.equalizer.set(
            bands=[
                {"band": 0, "gain": -0.05},
                {"band": 3, "gain": 0.08},
                {"band": 4, "gain": 0.12},
                {"band": 5, "gain": 0.10},
                {"band": 9, "gain": -0.05},
                {"band": 11, "gain": 0.08},
            ]
        )
    elif preset_value == "rock":
        filters.equalizer.set(
            bands=[
                {"band": 0, "gain": 0.15},
                {"band": 1, "gain": 0.10},
                {"band": 4, "gain": -0.05},
                {"band": 5, "gain": -0.05},
                {"band": 10, "gain": 0.10},
                {"band": 11, "gain": 0.15},
                {"band": 12, "gain": 0.15},
            ]
        )
    elif preset_value == "classical":
        filters.equalizer.set(
            bands=[
                {"band": 0, "gain": 0.08},
                {"band": 6, "gain": 0.05},
                {"band": 7, "gain": 0.08},
                {"band": 10, "gain": 0.10},
                {"band": 12, "gain": 0.12},
            ]
        )
    elif preset_value == "lofi":
        filters.low_pass.set(smoothing=20.0)
        filters.vibrato.set(frequency=2.0, depth=0.15)
        filters.equalizer.set(
            bands=[
                {"band": 0, "gain": 0.12},
                {"band": 1, "gain": 0.08},
            ]
        )
    elif preset_value == "slowed":
        filters.timescale.set(speed=0.82, pitch=0.92, rate=1.0)
    elif preset_value == "nightcore":
        filters.timescale.set(speed=1.25, pitch=1.25, rate=1.0)
    elif preset_value == "vaporwave":
        filters.timescale.set(speed=0.85, pitch=0.85, rate=1.0)
    elif preset_value == "8d":
        filters.rotation.set(rotation_hz=0.2)
    elif preset_value == "karaoke":
        filters.karaoke.set(level=1.0, mono_level=1.0, filter_band=220.0, filter_width=100.0)

    await player.set_filters(filters)
    player.active_filter = preset_value
    return FILTER_PRESETS.get(preset_value, preset_value)


def cancel_sleep_timer(player: wavelink.Player) -> bool:
    """Cancel an active sleep timer on the player, returning True if one was active."""
    task = getattr(player, "_sleep_timer_task", None)
    player._sleep_timer_task = None
    player._sleep_timer_ends_at = None
    player._sleep_timer_ends_unix = None
    if task and not task.done():
        task.cancel()
        return True
    return False


async def _sleep_timer_worker(
    bot: discord.Client,
    vc: wavelink.Player,
    delay_seconds: int,
    channel: discord.abc.Messageable | None,
    repo: QueueRepository | None = None,
) -> None:
    try:
        await asyncio.sleep(delay_seconds)
        vc._sleep_timer_task = None
        vc._sleep_timer_ends_at = None
        vc._sleep_timer_ends_unix = None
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

        if repo and vc.guild:
            await repo.clear_queue(vc.guild.id)
        await clear_playing_status(bot, vc)
        await vc.disconnect()

        target = channel or getattr(vc, "home", None)
        if target:
            try:
                await target.send("⏲️ Sleep timer ended — disconnected from voice.")
            except Exception:
                pass
    except asyncio.CancelledError:
        pass


def start_sleep_timer(
    bot: discord.Client,
    player: wavelink.Player,
    minutes: int,
    channel: discord.abc.Messageable | None,
    repo: QueueRepository | None = None,
) -> int:
    """Start (or replace) a sleep timer on the player and return the Unix end timestamp."""
    cancel_sleep_timer(player)
    delay_seconds = minutes * 60
    ends_unix = int(time.time()) + delay_seconds
    player._sleep_timer_ends_at = time.monotonic() + delay_seconds
    player._sleep_timer_ends_unix = ends_unix
    player._sleep_timer_task = asyncio.create_task(
        _sleep_timer_worker(bot, player, delay_seconds, channel, repo=repo)
    )
    return ends_unix


async def refresh_now_playing_message(
    player: wavelink.Player,
    repo: QueueRepository | None = None,
) -> None:
    """Refresh the Now Playing embed and timer button state if a message is attached."""
    msg = getattr(player, "last_msg", None)
    track = getattr(player, "current", None)
    if not msg or not track or not getattr(msg, "embeds", None):
        return
    try:
        embed = msg.embeds[0]
        embed.description = format_now_playing_description(
            track,
            player.position,
            paused=player.paused,
            active_filter=getattr(player, "active_filter", "off"),
            sleep_timer_unix=getattr(player, "_sleep_timer_ends_unix", None),
            synced_lyrics=getattr(player, "_synced_lyrics", None),
            live_lyrics=getattr(player, "live_lyrics", False),
        )
        view = MusicControls(player, repo=repo)
        if getattr(player, "loop_mode", "OFF") == "SONG":
            for child in view.children:
                if getattr(child, "custom_id", None) == "loop":
                    child.label, child.style = "🔂 Song On", discord.ButtonStyle.success
        if getattr(player, "ai_mode", False):
            for child in view.children:
                if getattr(child, "custom_id", None) == "ai_mode":
                    child.label, child.style = "🤖 AI On", discord.ButtonStyle.success
        await msg.edit(embed=embed, view=view)
    except Exception:
        pass


def cancel_alone_timer(player: wavelink.Player) -> bool:
    """Cancel an active auto-leave-when-alone timer on the player."""
    task = getattr(player, "_alone_timer_task", None)
    player._alone_timer_task = None
    if task and not task.done():
        task.cancel()
        return True
    return False


async def set_playing_status(
    bot: discord.Client,
    player: wavelink.Player,
    track: wavelink.Playable,
) -> None:
    """Update bot presence and voice channel status for the currently playing track."""
    text = f"🎵 {track.title} — {track.author}"
    try:
        await bot.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.listening,
                name=f"{track.title} — {track.author}"[:128],
            )
        )
    except Exception:
        pass
    channel = getattr(player, "channel", None)
    if isinstance(channel, discord.VoiceChannel):
        try:
            await channel.edit(status=text[:500])
        except Exception:
            pass


async def clear_playing_status(
    bot: discord.Client,
    player: wavelink.Player | None = None,
) -> None:
    """Clear voice channel status and reset bot presence if nothing else is playing."""
    channel = getattr(player, "channel", None) if player else None
    if isinstance(channel, discord.VoiceChannel):
        try:
            await channel.edit(status=None)
        except Exception:
            pass
    try:
        still_playing = any(
            getattr(vc, "playing", False) and vc is not player
            for vc in getattr(bot, "voice_clients", [])
        )
        if not still_playing:
            await bot.change_presence(activity=None)
    except Exception:
        pass


def skip_feedback_label(loop_mode: str, ai_mode: bool) -> str:
    """Return the ephemeral feedback message for a skip action."""
    if loop_mode == "SONG":
        return "⏭ Skipped! (🔂 Looping Song)"
    if loop_mode == "QUEUE":
        return "⏭ Skipped! (🔁 Looping Queue)"
    if ai_mode:
        return "⏭ Skipped! (✨ AI fetching…)"
    return "⏭ Skipped!"


class MusicControls(discord.ui.View):
    """Interactive playback control buttons attached to the Now Playing message."""

    def __init__(self, player: wavelink.Player, repo: QueueRepository | None = None):
        super().__init__(timeout=None)
        self.player = player
        self.repo = repo
        active = getattr(player, "active_filter", "off")
        timer_task = getattr(player, "_sleep_timer_task", None)
        timer_active = bool(timer_task and not timer_task.done())
        for child in self.children:
            if isinstance(child, discord.ui.Select) and child.custom_id == "filter_select":
                for opt in child.options:
                    opt.default = opt.value == active
            elif isinstance(child, discord.ui.Button) and child.custom_id == "timer_btn":
                if timer_active:
                    child.label, child.style = "⏲️ Timer On", discord.ButtonStyle.success
                else:
                    child.label, child.style = "⏲️ Timer", discord.ButtonStyle.secondary

    def _ev(self, interaction: discord.Interaction, event: str) -> None:
        log_event(
            {
                "guild_name": interaction.guild.name,
                "guild_id": interaction.guild.id,
                "event": event,
                "user_name": interaction.user.name,
                "user_id": interaction.user.id,
            }
        )

    @discord.ui.button(label="⏸ Pause", style=discord.ButtonStyle.primary, custom_id="pause")
    async def pause_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            is_now_paused = not self.player.paused
            await self.player.pause(is_now_paused)

            button.label, button.style = (
                ("▶ Resume", discord.ButtonStyle.success)
                if is_now_paused
                else ("⏸ Pause", discord.ButtonStyle.primary)
            )

            track = self.player.current
            if track:
                embed = interaction.message.embeds[0]
                embed.description = format_now_playing_description(
                    track,
                    self.player.position,
                    paused=is_now_paused,
                    active_filter=getattr(self.player, "active_filter", "off"),
                    sleep_timer_unix=getattr(self.player, "_sleep_timer_ends_unix", None),
                    synced_lyrics=getattr(self.player, "_synced_lyrics", None),
                    live_lyrics=getattr(self.player, "live_lyrics", False),
                )
                await interaction.response.edit_message(embed=embed, view=self)
            else:
                await interaction.response.edit_message(view=self)

            self._ev(interaction, "pause_toggle")
        except Exception as e:
            log.error(f"[pause_btn] {e}")

    @discord.ui.button(label="⏭ Skip", style=discord.ButtonStyle.secondary, custom_id="skip")
    async def skip_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.response.defer()
            self.player.skipping = True
            loop_mode = getattr(self.player, "loop_mode", "OFF")
            ai_mode = getattr(self.player, "ai_mode", False)

            if self.player.queue.is_empty and loop_mode == "OFF" and not ai_mode:
                await self.player.skip(force=True)
                await interaction.followup.send("Queue is empty. Stopping…", ephemeral=True)
            else:
                await self.player.skip(force=True)
                await interaction.followup.send(
                    skip_feedback_label(loop_mode, ai_mode), ephemeral=True
                )
            self._ev(interaction, "skip")
        except Exception as e:
            log.error(f"[skip_btn] {e}")

    @discord.ui.button(label="🔁 Loop", style=discord.ButtonStyle.secondary, custom_id="loop")
    async def loop_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            mode = getattr(self.player, "loop_mode", "OFF")
            if mode in ("OFF", "QUEUE"):
                self.player.loop_mode = "SONG"
                button.label, button.style = "🔂 Song On", discord.ButtonStyle.success
                self._ev(interaction, "loop_song_on")
            else:
                self.player.loop_mode = "OFF"
                button.label, button.style = "🔁 Loop", discord.ButtonStyle.secondary
                self._ev(interaction, "loop_off")

            if self.repo and interaction.guild:
                await self.repo.set_loop_mode(interaction.guild.id, self.player.loop_mode)
            await interaction.response.edit_message(view=self)
        except Exception as e:
            log.error(f"[loop_btn] {e}")

    @discord.ui.button(label="🤖 AI Mode", style=discord.ButtonStyle.secondary, custom_id="ai_mode")
    async def ai_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            enabled = not getattr(self.player, "ai_mode", False)
            self.player.ai_mode = enabled
            if enabled:
                button.label, button.style = "🤖 AI On", discord.ButtonStyle.success
                msg = (
                    "📻 **AI Radio Enabled!** Play a song to kickstart."
                    if self.player.queue.is_empty and not self.player.playing
                    else "📻 **AI Radio Enabled!** I'll keep the music going endlessly."
                )
                self._ev(interaction, "ai_mode_on")
            else:
                button.label, button.style = "🤖 AI Mode", discord.ButtonStyle.secondary
                msg = "🛑 **AI Radio Disabled.** Playback stops after queue ends."
                self._ev(interaction, "ai_mode_off")

            if self.repo and interaction.guild:
                await self.repo.set_ai_mode(interaction.guild.id, enabled)
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            log.error(f"[ai_btn] {e}")

    @discord.ui.button(label="📝 Lyrics", style=discord.ButtonStyle.secondary, custom_id="lyrics")
    async def lyrics_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.player.current:
            return await interaction.response.send_message("❌ Nothing is playing.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        track = self.player.current
        lyrics, synced = await asyncio.gather(
            fetch_lyrics(track.title, track.author),
            fetch_synced_lyrics(track.title, track.author),
        )
        lyrics_text, source = lyrics
        if synced:
            self.player._synced_lyrics = synced
        if lyrics_text:
            chunks = [lyrics_text[i : i + 4000] for i in range(0, len(lyrics_text), 4000)]
            for i, chunk in enumerate(chunks):
                embed = discord.Embed(
                    title=f"📝 {track.title}", description=chunk, color=discord.Color.yellow()
                )
                if i == 0:
                    embed.set_footer(text=f"Source: {source} • {interaction.user.name}")
                    view = (
                        LiveLyricsToggleView(self.player, repo=self.repo)
                        if synced
                        else discord.utils.MISSING
                    )
                    await interaction.followup.send(embed=embed, view=view, ephemeral=True)
                else:
                    await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                f"❌ No lyrics found for **{track.title}**.", ephemeral=True
            )

    @discord.ui.button(label="ℹ️ Info", style=discord.ButtonStyle.secondary, custom_id="info_btn")
    async def info_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.player.current:
            return await interaction.response.send_message("❌ Nothing is playing.", ephemeral=True)
        track = self.player.current
        embed = build_song_info_embed(track, self.player.position)
        view = SongInfoView(self.player, track, repo=self.repo)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(label="📜 Queue", style=discord.ButtonStyle.secondary, custom_id="queue_btn")
    async def queue_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        view = QueueView(self.player, repo=self.repo)
        await interaction.response.send_message(
            embed=build_queue_embed(self.player), view=view, ephemeral=True
        )

    @discord.ui.button(label="🔀 Shuffle", style=discord.ButtonStyle.secondary, custom_id="shuffle_btn")
    async def shuffle_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            if len(self.player.queue) < 2:
                return await interaction.response.send_message(
                    "⚠️ Need at least 2 songs in the queue to shuffle.", ephemeral=True
                )
            await interaction.response.defer(ephemeral=True)
            count = await shuffle_player_queue(
                self.player,
                repo=self.repo,
                guild_id=interaction.guild.id if interaction.guild else None,
            )
            await interaction.followup.send(
                f"🔀 Shuffled **{count}** songs in the queue.", ephemeral=True
            )
            self._ev(interaction, "shuffle")
        except Exception as e:
            log.error(f"[shuffle_btn] {e}")

    @discord.ui.button(label="⏲️ Timer", style=discord.ButtonStyle.secondary, custom_id="timer_btn")
    async def timer_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        view = TimerView(self.player, repo=self.repo)
        await interaction.response.send_message(
            embed=build_timer_embed(self.player), view=view, ephemeral=True
        )

    @discord.ui.button(label="⏹ Disconnect", style=discord.ButtonStyle.danger, custom_id="disconnect")
    async def stop_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.response.defer()
            try:
                await interaction.message.delete()
            except Exception:
                pass
            cancel_sleep_timer(self.player)
            cancel_alone_timer(self.player)
            await clear_playing_status(interaction.client, self.player)
            if self.repo and interaction.guild:
                await self.repo.clear_queue(interaction.guild.id)
            await self.player.disconnect()
            await interaction.channel.send("Disconnected.")
            self._ev(interaction, "disconnect")
        except Exception as e:
            log.error(f"[stop_btn] {e}")

    @discord.ui.select(
        placeholder="🎛️ Audio Filter",
        custom_id="filter_select",
        options=[
            discord.SelectOption(label="Off (Reset)", value="off", emoji="🔇"),
            discord.SelectOption(label="Bass Boost", value="bassboost", emoji="🔊"),
            discord.SelectOption(label="Treble Boost", value="trebleboost", emoji="✨"),
            discord.SelectOption(label="Pop", value="pop", emoji="🎵"),
            discord.SelectOption(label="Rock", value="rock", emoji="🎸"),
            discord.SelectOption(label="Classical", value="classical", emoji="🎻"),
            discord.SelectOption(label="Lo-Fi", value="lofi", emoji="☕"),
            discord.SelectOption(label="Slowed", value="slowed", emoji="🐢"),
            discord.SelectOption(label="Nightcore", value="nightcore", emoji="⚡"),
            discord.SelectOption(label="Vaporwave", value="vaporwave", emoji="🌊"),
            discord.SelectOption(label="8D", value="8d", emoji="🎧"),
            discord.SelectOption(label="Karaoke", value="karaoke", emoji="🎤"),
        ],
    )
    async def filter_select(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ):
        try:
            if not self.player.playing:
                return await interaction.response.send_message(
                    "Nothing is playing right now.", ephemeral=True
                )

            await interaction.response.defer()
            chosen = select.values[0]
            await apply_filter_preset(self.player, chosen)
            for opt in select.options:
                opt.default = opt.value == chosen

            track = self.player.current
            if track and interaction.message and interaction.message.embeds:
                embed = interaction.message.embeds[0]
                embed.description = format_now_playing_description(
                    track,
                    self.player.position,
                    paused=self.player.paused,
                    active_filter=chosen,
                    sleep_timer_unix=getattr(self.player, "_sleep_timer_ends_unix", None),
                    synced_lyrics=getattr(self.player, "_synced_lyrics", None),
                    live_lyrics=getattr(self.player, "live_lyrics", False),
                )
                await interaction.message.edit(embed=embed, view=self)
            elif interaction.message:
                await interaction.message.edit(view=self)

            self._ev(interaction, f"filter_{chosen}")
        except Exception as e:
            log.error(f"[filter_select] {e}")


class TimerView(discord.ui.View):
    """Interactive quick-set sleep timer controls."""

    def __init__(self, player: wavelink.Player, repo: QueueRepository | None = None):
        super().__init__(timeout=120)
        self.player = player
        self.repo = repo

    async def _set_minutes(self, interaction: discord.Interaction, minutes: int) -> None:
        if not self.player.connected:
            return await interaction.response.send_message("Not connected.", ephemeral=True)
        start_sleep_timer(
            interaction.client,
            self.player,
            minutes,
            interaction.channel,
            repo=self.repo,
        )
        await interaction.response.edit_message(
            embed=build_timer_embed(self.player), view=self
        )
        await refresh_now_playing_message(self.player, repo=self.repo)

    @discord.ui.button(label="15m", style=discord.ButtonStyle.secondary)
    async def timer_15(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_minutes(interaction, 15)

    @discord.ui.button(label="30m", style=discord.ButtonStyle.secondary)
    async def timer_30(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_minutes(interaction, 30)

    @discord.ui.button(label="45m", style=discord.ButtonStyle.secondary)
    async def timer_45(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_minutes(interaction, 45)

    @discord.ui.button(label="60m", style=discord.ButtonStyle.secondary)
    async def timer_60(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_minutes(interaction, 60)

    @discord.ui.button(label="⏹ Cancel", style=discord.ButtonStyle.danger)
    async def timer_cancel_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        cancel_sleep_timer(self.player)
        await interaction.response.edit_message(
            embed=build_timer_embed(self.player), view=self
        )
        await refresh_now_playing_message(self.player, repo=self.repo)


class LiveLyricsToggleView(discord.ui.View):
    """Toggle button to enable/disable live synced lyrics in the Now Playing embed."""

    def __init__(self, player: wavelink.Player, repo: QueueRepository | None = None):
        super().__init__(timeout=120)
        self.player = player
        self.repo = repo
        self._sync_button()

    def _sync_button(self) -> None:
        enabled = getattr(self.player, "live_lyrics", False)
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                if enabled:
                    child.label = "🎙️ Live Sync: ON"
                    child.style = discord.ButtonStyle.success
                else:
                    child.label = "🎙️ Live Sync: OFF"
                    child.style = discord.ButtonStyle.secondary

    @discord.ui.button(label="🎙️ Live Sync: OFF", style=discord.ButtonStyle.secondary)
    async def toggle_live(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.player.live_lyrics = not getattr(self.player, "live_lyrics", False)
        self._sync_button()
        await interaction.response.edit_message(view=self)
        await refresh_now_playing_message(self.player, repo=self.repo)


class SongInfoView(discord.ui.View):
    """Track Info view with a quick 'Play Similar' button."""

    def __init__(
        self,
        player: wavelink.Player,
        track: wavelink.Playable,
        repo: QueueRepository | None = None,
    ):
        super().__init__(timeout=120)
        self.player = player
        self.track = track
        self.repo = repo

    @discord.ui.button(label="📻 Play Similar", style=discord.ButtonStyle.primary)
    async def play_similar_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        engine = getattr(interaction.client, "engine", None)
        bot_user = getattr(interaction.client, "user", None)
        if not engine or not bot_user or not self.player.connected:
            return await interaction.response.send_message(
                "❌ Cannot queue similar track right now.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True)
        playable = await ai_radio_pick(
            self.player, self.track, bot_user.id, engine, self.repo
        )
        if not playable:
            return await interaction.followup.send(
                "❌ Couldn't find a similar track.", ephemeral=True
            )
        await self.player.queue.put_wait(playable)
        if self.repo and interaction.guild:
            await self.repo.enqueue(interaction.guild.id, [_playable_to_dto(playable)])
        await interaction.followup.send(
            f"📻 Queued similar track: **{playable.title}**", ephemeral=True
        )


class QueueView(discord.ui.View):
    """Queue embed view with a Clear Queue button."""

    def __init__(self, player: wavelink.Player, repo: QueueRepository | None = None):
        super().__init__(timeout=120)
        self.player = player
        self.repo = repo
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = player.queue.is_empty

    @discord.ui.button(label="🧹 Clear Queue", style=discord.ButtonStyle.danger)
    async def clear_queue_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        count = await clear_player_queue(
            self.player,
            repo=self.repo,
            guild_id=interaction.guild.id if interaction.guild else None,
        )
        button.disabled = True
        await interaction.response.edit_message(
            embed=build_queue_embed(self.player), view=self
        )
        if count:
            unit = "song" if count == 1 else "songs"
            await interaction.followup.send(
                f"🧹 Cleared **{count}** {unit} from the queue.", ephemeral=True
            )
