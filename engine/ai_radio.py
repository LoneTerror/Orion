import random
import wavelink

from db.queue_repo import QueueRepository
from engine.base import MusicEngine
from shared.config import MUSIC_CATEGORIES, log
from shared.models import TrackDTO
from shared.utils import clean_title


async def resolve_playable(track: TrackDTO, engine: MusicEngine) -> wavelink.Playable | None:
    """Convert a TrackDTO into a playable Wavelink track, resolving stream URL if needed."""
    if isinstance(track.raw, wavelink.Playable):
        playable = track.raw
    else:
        target = track.stream_url or await engine.resolve_stream(track.uri) or track.uri
        found = None
        if target:
            try:
                found = await wavelink.Playable.search(target)
            except wavelink.LavalinkLoadException as e:
                log.warning(f"[Resolve] Direct load failed for {target!r}: {e}")
        if found:
            playable = found.tracks[0] if isinstance(found, wavelink.Playlist) else found[0]
        elif track.title:
            fallback_query = f"{track.title} {track.author}".strip()
            resp = await engine.search(fallback_query)
            if not resp.tracks or not isinstance(resp.tracks[0].raw, wavelink.Playable):
                return None
            playable = resp.tracks[0].raw
        else:
            return None

    playable.extras = {
        "requester_name": track.requester_name,
        "requester_id": track.requester_id,
        "requester_mention": track.requester_mention,
    }
    return playable


async def ai_radio_pick(
    player: wavelink.Player,
    last_track: wavelink.Playable,
    bot_user_id: int,
    engine: MusicEngine,
    repo: QueueRepository | None = None,
) -> wavelink.Playable | None:
    """Pick and resolve the next recommended track when AI Radio mode is enabled."""
    try:
        history = getattr(player, "history_buffer", None)
        if not history:
            if repo and player.guild:
                history = await repo.get_history(player.guild.id, limit=25)
            else:
                history = []

        author = last_track.author.replace(" - Topic", "").strip().lower()
        title = clean_title(last_track.title).lower()
        full_text = f"{author} {title}"

        # 1. Determine active genre & search prefix
        active_category = "general"
        active_vibes: list[str] = []
        active_prefix = "ytsearch:"

        for category, data in MUSIC_CATEGORIES.items():
            if any(trigger in full_text for trigger in data["triggers"]):
                active_category = category
                active_vibes = data["vibes"]
                active_prefix = data["prefix"]
                break

        log.info(f"[AI Radio] Detected Category: {active_category.upper()} | Prefix: {active_prefix}")

        # 2. Genre query generation
        if active_category == "general":
            options = [f"{author} mix", f"{author} {title} mix", f"{author} similar tracks"]
            search_str = random.choice(options)
        else:
            if random.random() < 0.5:
                search_str = f"{title} {random.choice(active_vibes)}"
            else:
                search_str = f"{author} {random.choice(active_vibes)}"

        # 3. Dynamic search execution via pluggable engine
        query = f"{active_prefix}{search_str}"
        response = await engine.search(query)

        if not response.tracks:
            response = await engine.search(f"{active_prefix}{author} audio")

        if not response.tracks:
            log.warning("[AI Radio] Search engines returned nothing. Stopping AI.")
            return None

        tracks = response.tracks

        # 4. Filter out recently played tracks and remixes of the current song
        valid_candidates = []
        for t in tracks:
            t_title = t.title.lower()
            in_history = any(t_title in h.lower() or h.lower() in t_title for h in history)
            is_remix = title in t_title or t_title in title
            if not in_history and not is_remix:
                valid_candidates.append(t)

        # 5. Fallback if strict filter removed all candidates
        if not valid_candidates:
            valid_candidates = [
                t for t in tracks if t.uri != last_track.uri and t.title != last_track.title
            ]

        if not valid_candidates:
            log.warning("[AI Radio] Found tracks, but they were all duplicates. Stopping AI.")
            return None

        # 6. Resolve from top 3 candidates
        chosen = random.choice(valid_candidates[:3])
        display_mode = "Auto-Radio" if active_category == "general" else active_category.capitalize()
        chosen.requester_name = "Orion AI"
        chosen.requester_id = bot_user_id
        chosen.requester_mention = f"📻 **Orion AI ({display_mode} Mode)**"

        return await resolve_playable(chosen, engine)
    except Exception as e:
        log.error(f"[AI Radio Crash] {e}")
        return None


async def ai_radio_next(
    player: wavelink.Player,
    last_track: wavelink.Playable,
    bot_user_id: int,
    engine: MusicEngine,
    repo: QueueRepository | None = None,
) -> None:
    """Pick and play the next recommended track when AI Radio mode is enabled."""
    playable = await ai_radio_pick(player, last_track, bot_user_id, engine, repo)
    if playable:
        await player.play(playable)
