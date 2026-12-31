import asyncio
import socket
import sys

# Force IPv4 socket resolution to prevent hanging on unreachable IPv6 routes in containers
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(*args, **kwargs):
    responses = _orig_getaddrinfo(*args, **kwargs)
    return [r for r in responses if r[0] == socket.AF_INET] or responses


socket.getaddrinfo = _ipv4_getaddrinfo

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from bot.client import Orion  # noqa: E402
from shared.config import DISCORD_TOKEN, log  # noqa: E402


async def main() -> None:
    if not DISCORD_TOKEN:
        log.critical("DISCORD_BOT_TOKEN not set in .env — aborting.")
        sys.exit(1)

    bot = Orion()
    async with bot:
        await bot.start(DISCORD_TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Keyboard interrupt received. Stopping event loop...")
    finally:
        log.info("Orion has successfully shut down.")
