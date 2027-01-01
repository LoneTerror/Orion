import bisect
import re
import aiohttp

from shared.config import log
from shared.utils import clean_title

_LRC_LINE_RE = re.compile(r"\[(\d+):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")


def parse_lrc(lrc_text: str) -> list[tuple[int, str]]:
    """Parse LRC timestamped lyrics into a sorted list of (time_ms, line_text)."""
    entries: list[tuple[int, str]] = []
    for raw_line in lrc_text.splitlines():
        match = _LRC_LINE_RE.match(raw_line.strip())
        if not match:
            continue
        mins = int(match.group(1))
        secs = int(match.group(2))
        frac = match.group(3) or "0"
        ms = int(frac.ljust(3, "0")[:3])
        total_ms = (mins * 60 + secs) * 1000 + ms
        text = match.group(4).strip()
        if text:
            entries.append((total_ms, text))
    entries.sort(key=lambda item: item[0])
    return entries


def get_synced_line_window(
    lines: list[tuple[int, str]], position_ms: int
) -> tuple[str | None, str | None, str | None]:
    """Return (prev_line, current_line, next_line) for the given playback position."""
    if not lines:
        return None, None, None
    timestamps = [t for t, _ in lines]
    idx = bisect.bisect_right(timestamps, position_ms) - 1
    if idx < 0:
        return None, None, lines[0][1]
    prev_line = lines[idx - 1][1] if idx > 0 else None
    curr_line = lines[idx][1]
    next_line = lines[idx + 1][1] if idx + 1 < len(lines) else None
    return prev_line, curr_line, next_line


async def fetch_synced_lyrics(title: str, artist: str) -> list[tuple[int, str]] | None:
    """Fetch and parse LRC synced lyrics from LRCLIB."""
    clean_artist = re.sub(r"[^a-zA-Z0-9\s]", "", artist).strip()
    clean_title_str = clean_title(title)
    try:
        async with aiohttp.ClientSession() as session:
            params = {"track_name": clean_title_str, "artist_name": clean_artist}
            async with session.get("https://lrclib.net/api/search", params=params, timeout=5) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for track in data or []:
                        synced = track.get("syncedLyrics")
                        if synced:
                            parsed = parse_lrc(synced)
                            if parsed:
                                return parsed
    except Exception as e:
        log.warning(f"[LRCLIB Synced] {e}")
    return None


async def fetch_lyrics_ovh(artist: str, title: str) -> str | None:
    """Fetch lyrics from lyrics.ovh API."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"https://api.lyrics.ovh/v1/{artist}/{title}",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                if resp.status == 200:
                    return (await resp.json()).get("lyrics")
    except Exception:
        pass
    return None


async def fetch_lyrics(title: str, artist: str) -> tuple[str | None, str]:
    """Fetch lyrics via LRCLIB API first, falling back to SongLyrics.com scraping."""
    clean_artist = re.sub(r"[^a-zA-Z0-9\s]", "", artist).strip()
    clean_title_str = clean_title(title)

    # 1. Primary: LRCLIB
    try:
        async with aiohttp.ClientSession() as session:
            params = {"track_name": clean_title_str, "artist_name": clean_artist}
            async with session.get("https://lrclib.net/api/search", params=params, timeout=5) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data:
                        for track in data:
                            if track.get("plainLyrics"):
                                return track["plainLyrics"], "LRCLIB"
    except Exception as e:
        log.warning(f"[LRCLIB] {e}")

    # 2. Secondary: SongLyrics.com HTML scraper
    try:
        fmt_artist = clean_artist.lower().replace(" ", "-")
        fmt_title = clean_title_str.lower().replace(" ", "-")
        url = f"https://www.songlyrics.com/{fmt_artist}/{fmt_title}-lyrics/"

        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as resp:
                if resp.status == 200:
                    html = await resp.text()
                    match = re.search(
                        r'id="songLyricsDiv"[^>]*>(.*?)</p>',
                        html,
                        re.DOTALL | re.IGNORECASE,
                    )
                    if match:
                        lyrics_html = match.group(1)
                        lyrics_text = re.sub(r"<br\s*/?>", "\n", lyrics_html)
                        lyrics_text = re.sub(r"<[^>]+>", "", lyrics_text).strip()

                        if "We do not have the lyrics for" not in lyrics_text:
                            return lyrics_text, "Web Scraper"
    except Exception as e:
        log.warning(f"[Scraper] {e}")

    return None, "None"
