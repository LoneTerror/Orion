import asyncio
import time
import discord
import wavelink

from engine.lyrics import get_synced_line_window
from shared.utils import create_progress_bar, format_time


FILTER_LABELS: dict[str, str] = {
    "off": "Off",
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


def format_now_playing_description(
    track: wavelink.Playable,
    current_ms: int | float = 0,
    paused: bool = False,
    active_filter: str = "off",
    sleep_timer_unix: int | None = None,
    synced_lyrics: list[tuple[int, str]] | None = None,
    live_lyrics: bool = False,
) -> str:
    """Build the description text for the Now Playing embed."""
    requester = getattr(track.extras, "requester_mention", "Unknown")
    total_ms = track.length
    status_text = " **(PAUSED)**" if paused else ""
    filter_line = (
        f"🎛️ **Filter:** {FILTER_LABELS.get(active_filter, active_filter.title())}\n"
        if active_filter and active_filter != "off"
        else ""
    )
    timer_line = (
        f"⏲️ **Sleep Timer:** Ends <t:{sleep_timer_unix}:R>\n"
        if sleep_timer_unix
        else ""
    )
    lyrics_block = ""
    if live_lyrics and synced_lyrics:
        prev_l, curr_l, next_l = get_synced_line_window(synced_lyrics, int(current_ms))
        parts = []
        if prev_l:
            parts.append(f"*{prev_l}*")
        if curr_l:
            parts.append(f"**▶ {curr_l}**")
        if next_l:
            parts.append(f"*{next_l}*")
        if parts:
            lyrics_block = "\n\n🎤 " + "\n".join(parts)

    return (
        f"**{track.title}**\n\n"
        f"<:Orion_User:1389189744625188884> **Requested by:** {requester}\n"
        f"<:Orion_Timer:1386211890774151219> **Music Duration:** {format_time(total_ms)}\n"
        f"<:Orion_Partner:1386212658453151815> **Music Author:** {track.author}\n"
        f"{filter_line}"
        f"{timer_line}\n"
        f"`{format_time(current_ms)} / {format_time(total_ms)}`{status_text}\n"
        f"{create_progress_bar(current_ms, total_ms)}"
        f"{lyrics_block}"
    )


def now_playing_embed(
    track: wavelink.Playable,
    current_ms: int | float = 0,
    active_filter: str = "off",
    sleep_timer_unix: int | None = None,
    synced_lyrics: list[tuple[int, str]] | None = None,
    live_lyrics: bool = False,
) -> discord.Embed:
    """Create the Now Playing embed for a track."""
    embed = discord.Embed(
        title="<a:Orion_VinylRecord:1386211619410804756>    Now Playing",
        description=format_now_playing_description(
            track,
            current_ms,
            active_filter=active_filter,
            sleep_timer_unix=sleep_timer_unix,
            synced_lyrics=synced_lyrics,
            live_lyrics=live_lyrics,
        ),
        color=discord.Color.green(),
    )
    if track.artwork:
        embed.set_thumbnail(url=track.artwork)
    return embed


def build_queue_embed(player: wavelink.Player) -> discord.Embed:
    """Create the Music Queue embed showing loop/AI status and upcoming tracks."""
    embed = discord.Embed(title="🎶 Music Queue", color=discord.Color.blue())
    loop_mode = getattr(player, "loop_mode", "OFF")
    ai_mode = getattr(player, "ai_mode", False)

    parts = []
    if loop_mode == "SONG":
        parts.append("**🔂 Looping Song**")
    if loop_mode == "QUEUE":
        parts.append("**🔁 Looping Queue**")
    if ai_mode:
        parts.append("**📻 AI Radio Active**")

    status = (" | ".join(parts) + "\n\n") if parts else ""

    if player.queue.is_empty:
        desc = f"{status}The queue is empty."
        if ai_mode:
            desc += "\n*(Auto-playing similar tracks…)*"
    else:
        desc = status
        for i, t in enumerate(player.queue[:10]):
            desc += f"**{i + 1}.** {t.title}\n"
        if len(player.queue) > 10:
            desc += f"\n… and {len(player.queue) - 10} more."

    embed.description = desc
    return embed


def build_timer_embed(player: wavelink.Player) -> discord.Embed:
    """Create the Sleep Timer embed showing active countdown or quick-set instructions."""
    task = getattr(player, "_sleep_timer_task", None)
    ends_at = getattr(player, "_sleep_timer_ends_at", None)
    ends_unix = getattr(player, "_sleep_timer_ends_unix", None)

    if task and not task.done() and ends_at is not None:
        remaining = max(0, int(ends_at - time.monotonic()))
        mins, secs = divmod(remaining, 60)
        hours, mins = divmod(mins, 60)
        parts = []
        if hours:
            parts.append(f"{hours}h")
        if mins or hours:
            parts.append(f"{mins}m")
        parts.append(f"{secs}s")
        countdown = f" (ends <t:{ends_unix}:R>)" if ends_unix else ""
        return discord.Embed(
            title="⏲️ Sleep Timer",
            description=(
                f"Active — **{' '.join(parts)}** remaining{countdown}.\n\n"
                "Choose a new duration below to reset, or click **Cancel**."
            ),
            color=discord.Color.green(),
        )

    return discord.Embed(
        title="⏲️ Sleep Timer",
        description=(
            "No sleep timer is currently active.\n\n"
            "Pick a duration below to automatically stop playback and disconnect."
        ),
        color=discord.Color.blurple(),
    )


def build_song_info_embed(
    track: wavelink.Playable,
    position_ms: int | float = 0,
) -> discord.Embed:
    """Build a detailed Track Info & Album Details embed."""
    title_text = f"[{track.title}]({track.uri})" if track.uri else f"**{track.title}**"
    source = str(getattr(track, "source", "unknown")).capitalize()
    requester = getattr(track.extras, "requester_mention", "Unknown")
    album_obj = getattr(track, "album", None)
    album_name = getattr(album_obj, "name", None) if album_obj else None
    isrc = getattr(track, "isrc", None)

    lines = [
        title_text,
        "",
        f"👤 **Artist:** {track.author}",
        f"📡 **Source:** {source}",
        f"⏱️ **Progress:** `{format_time(position_ms)} / {format_time(track.length)}`",
        f"🙋 **Requested by:** {requester}",
    ]
    if album_name:
        lines.append(f"💿 **Album:** {album_name}")
    if isrc:
        lines.append(f"🏷️ **ISRC:** `{isrc}`")

    embed = discord.Embed(
        title="ℹ️ Track Info",
        description="\n".join(lines),
        color=discord.Color.blurple(),
    )
    if track.artwork:
        embed.set_thumbnail(url=track.artwork)
    return embed


async def update_progress_task(player: wavelink.Player) -> None:
    """Background task that refreshes the Now Playing progress bar every 5 seconds."""
    try:
        ticks = 0
        while player.connected and player.current:
            await asyncio.sleep(1)

            if not player.playing or player.paused:
                continue

            ticks += 1
            interval = 3 if getattr(player, "live_lyrics", False) and getattr(player, "_synced_lyrics", None) else 5
            if ticks % interval == 0:
                msg = getattr(player, "last_msg", None)
                if not msg:
                    break

                track = player.current
                desc = format_now_playing_description(
                    track,
                    player.position,
                    active_filter=getattr(player, "active_filter", "off"),
                    sleep_timer_unix=getattr(player, "_sleep_timer_ends_unix", None),
                    synced_lyrics=getattr(player, "_synced_lyrics", None),
                    live_lyrics=getattr(player, "live_lyrics", False),
                )
                try:
                    embed = msg.embeds[0]
                    embed.description = desc
                    await msg.edit(embed=embed)
                except discord.NotFound:
                    break
                except Exception:
                    pass
    except asyncio.CancelledError:
        pass
