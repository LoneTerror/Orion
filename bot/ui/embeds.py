import asyncio
import discord
import wavelink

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
    return (
        f"**{track.title}**\n\n"
        f"<:Orion_User:1389189744625188884> **Requested by:** {requester}\n"
        f"<:Orion_Timer:1386211890774151219> **Music Duration:** {format_time(total_ms)}\n"
        f"<:Orion_Partner:1386212658453151815> **Music Author:** {track.author}\n"
        f"{filter_line}\n"
        f"`{format_time(current_ms)} / {format_time(total_ms)}`{status_text}\n"
        f"{create_progress_bar(current_ms, total_ms)}"
    )


def now_playing_embed(
    track: wavelink.Playable,
    current_ms: int | float = 0,
    active_filter: str = "off",
) -> discord.Embed:
    """Create the Now Playing embed for a track."""
    embed = discord.Embed(
        title="<a:Orion_VinylRecord:1386211619410804756>    Now Playing",
        description=format_now_playing_description(
            track, current_ms, active_filter=active_filter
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


async def update_progress_task(player: wavelink.Player) -> None:
    """Background task that refreshes the Now Playing progress bar every 5 seconds."""
    try:
        ticks = 0
        while player.connected and player.current:
            await asyncio.sleep(1)

            if not player.playing or player.paused:
                continue

            ticks += 1
            if ticks % 5 == 0:
                msg = getattr(player, "last_msg", None)
                if not msg:
                    break

                track = player.current
                desc = format_now_playing_description(
                    track,
                    player.position,
                    active_filter=getattr(player, "active_filter", "off"),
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
