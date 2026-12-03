import asyncio
from pathlib import Path


HEARTBEAT_FILE = Path("/tmp/heartbeat")


def beat() -> None:
    """Update the heartbeat file."""
    HEARTBEAT_FILE.touch()


async def heartbeat_loop(interval: float = 10.0) -> None:
    while True:
        beat()
        await asyncio.sleep(interval)