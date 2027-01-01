import logging
import os
import sys

import wavelink
from dotenv import load_dotenv


class _OrionFormatter(logging.Formatter):
    """Clean, aligned console formatter with optional ANSI colors for TTY output."""

    _LEVEL_MAP = {
        logging.DEBUG: ("DEBUG", "\033[36m"),
        logging.INFO: ("INFO ", "\033[32m"),
        logging.WARNING: ("WARN ", "\033[33m"),
        logging.ERROR: ("ERROR", "\033[31m"),
        logging.CRITICAL: ("CRIT ", "\033[1;31m"),
    }
    _DIM = "\033[2m"
    _RESET = "\033[0m"

    def __init__(self, use_color: bool = False):
        super().__init__(datefmt="%H:%M:%S")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        timestamp = self.formatTime(record, self.datefmt)
        level_label, level_color = self._LEVEL_MAP.get(
            record.levelno, (record.levelname[:5].ljust(5), "")
        )
        name = record.name.split(".")[0][:10].ljust(10)
        message = record.getMessage()

        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"

        if self.use_color:
            return (
                f"{self._DIM}{timestamp}{self._RESET} │ "
                f"{level_color}{level_label}{self._RESET} │ "
                f"{self._DIM}{name}{self._RESET} │ {message}"
            )
        return f"{timestamp} | {level_label} | {name} | {message}"


def _setup_logging() -> logging.Logger:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    use_color = hasattr(sys.stdout, "isatty") and sys.stdout.isatty() and not os.getenv("NO_COLOR")

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_OrionFormatter(use_color=use_color))

    logging.basicConfig(level=level, handlers=[handler], force=True)
    for noisy in ("discord", "discord.http", "discord.gateway", "wavelink"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return logging.getLogger("orion")


# Environment
load_dotenv()

# Logging
log = _setup_logging()

PREFERRED_AUDIO_ENGINE = os.getenv("PREFERRED_AUDIO_ENGINE", "youtube")
ENGINE_PROVIDER = os.getenv("ENGINE_PROVIDER", "wavelink")  # "wavelink" or "http"
ENGINE_HTTP_URL = os.getenv("ENGINE_HTTP_URL", "http://127.0.0.1:8787")
DB_PATH = os.getenv("ORION_DB_PATH", "orion_queue.db")

DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "")

WEB_ENABLED = os.getenv("WEB_ENABLED", "true").lower() in ("1", "true", "yes")
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.getenv("WEB_PORT", os.getenv("SERVER_PORT", "8080")))

# AI Radio Category Matrix
MUSIC_CATEGORIES = {
    "soundtrack": {
        "triggers": ["theme", "ost", "soundtrack", "mandalorian", "hans zimmer", "epic", "score", "cinematic", "shakari"],
        "vibes": ["epic cinematic", "orchestral cover", "movie ost", "epic soundtrack", "synthwave remix"],
        "prefix": "ytsearch:",
    },
    "bollywood": {
        "triggers": ["hindi", "bollywood", "arijit", "shreya", "lofi flip", "t-series", "zee music"],
        "vibes": ["hindi acoustic", "bollywood lofi", "coke studio", "hindi indie", "unplugged"],
        "prefix": "ytmsearch:",
    },
    "lofi": {
        "triggers": ["lofi", "lo-fi", "chill", "study", "beats", "ambient", "aesthetic"],
        "vibes": ["chillhop", "jazzhop", "study beats", "midnight lofi", "rain lofi"],
        "prefix": "ytsearch:",
    },
    "electronic": {
        "triggers": ["remix", "bass", "dubstep", "trap", "edm", "house", "trance", "ncs", "monstercat"],
        "vibes": ["trap remix", "future bass", "house mix", "festival anthems", "gaming mix"],
        "prefix": "ytsearch:",
    },
    "acoustic": {
        "triggers": ["acoustic", "cover", "live", "unplugged", "guitar", "piano"],
        "vibes": ["live lounge", "acoustic cover", "coffeehouse", "raw vocals", "piano version"],
        "prefix": "ytmsearch:",
    },
    "pop": {
        "triggers": ["pop", "viral", "tiktok", "hits", "vevo", "official"],
        "vibes": ["viral hits", "acoustic pop", "live covers", "top charts", "indie pop"],
        "prefix": "ytmsearch:",
    },
}


def build_lavalink_nodes() -> list[wavelink.Node]:
    """Build Wavelink node definitions from environment variables or fallback defaults."""
    nodes = []
    idx = 1
    while True:
        uri = os.getenv(f"LAVALINK_NODE_{idx}_URI")
        if not uri:
            break
        nodes.append(
            wavelink.Node(
                identifier=os.getenv(f"LAVALINK_NODE_{idx}_IDENTIFIER", f"node_{idx}"),
                uri=uri,
                password=os.getenv(f"LAVALINK_NODE_{idx}_PASSWORD", "youshallnotpass"),
            )
        )
        idx += 1

    if not nodes:
        nodes.append(
            wavelink.Node(
                identifier="default",
                uri="https://lavalinkv4.serenetia.com:443",
                password="https://dsc.gg/ajidevserver",
            )
        )
    return nodes
