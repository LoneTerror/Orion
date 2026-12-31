import re
import aiohttp

from shared.config import log
from shared.utils import clean_title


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
