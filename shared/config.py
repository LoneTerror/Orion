import logging
import os

import wavelink
from dotenv import load_dotenv

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("orion")

# Environment
load_dotenv()

PREFERRED_AUDIO_ENGINE = os.getenv("PREFERRED_AUDIO_ENGINE", "youtube")
ENGINE_PROVIDER = os.getenv("ENGINE_PROVIDER", "wavelink")  # "wavelink" or "http"
ENGINE_HTTP_URL = os.getenv("ENGINE_HTTP_URL", "http://127.0.0.1:8787")
DB_PATH = os.getenv("ORION_DB_PATH", "orion_queue.db")

DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "")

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
