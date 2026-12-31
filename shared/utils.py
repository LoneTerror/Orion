import re


def format_time(ms: int | float | None) -> str:
    """Format milliseconds as MM:SS, or 'LIVE' when duration is falsy."""
    if not ms:
        return "LIVE"
    m, s = divmod(ms // 1000, 60)
    return f"{int(m):02}:{int(s):02}"


def create_progress_bar(current: int | float, total: int | float | None, length: int = 20) -> str:
    """Render a text progress bar for the current playback position."""
    if not total:
        return "LIVE"
    filled = int(length * current // total)
    return "▬" * filled + "🔘" + "▬" * (length - filled - 1)


def clean_title(title: str) -> str:
    """Strip parenthetical tags, featured artists, and separators from a track title."""
    title = re.sub(r"[\(\[].*?[\)\]]", "", title)
    title = re.sub(r"\b(ft|feat)\b.*", "", title, flags=re.IGNORECASE)
    return re.sub(r"[-_]", " ", title).strip()
