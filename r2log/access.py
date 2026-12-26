"""Who may open the dashboard, when it runs on a server instead of your own computer.

R2LOG_HOSTS     names or addresses you'll type in the browser, such as "homelab,192.168.1.20"
R2LOG_PASSWORD  asked for by the browser; any user name works. "none" if something in
                front of this, such as a login proxy, already checks who's visiting
"""

import asyncio
import base64
import binascii
import secrets
from collections.abc import Mapping

LOCAL = ["localhost", "127.0.0.1"]
# No password for these: the health check, and icons, which phones may fetch without signing in
OPEN = {"/healthz", "/favicon.ico", "/icon.svg", "/apple-touch-icon.png"}


def read(env: Mapping[str, str]) -> tuple[list[str], str | None]:
    hosts = [h.strip().lower() for h in env.get("R2LOG_HOSTS", "").split(",") if h.strip()]
    password = env.get("R2LOG_PASSWORD") or None
    if "*" in hosts:
        raise ValueError("R2LOG_HOSTS needs the actual names or addresses, not *.")
    # Docker's published address, passed along by compose.yaml
    opened = env.get("R2LOG_LISTEN", "") not in ("", "::1", *LOCAL)
    if (hosts or opened) and not password:
        raise ValueError("This opens the dashboard to other devices, and it holds your car's location"
                         " history. Set R2LOG_PASSWORD too.")
    return LOCAL + hosts, None if password == "none" else password


def given(header: str) -> str:
    """The password in a browser's Authorization header."""
    kind, _, value = header.partition(" ")
    try:
        return base64.b64decode(value).decode().partition(":")[2] if kind.lower() == "basic" else ""
    except (binascii.Error, UnicodeDecodeError):
        return ""


async def allowed(header: str, password: str | None) -> bool:
    if password is None or secrets.compare_digest(given(header).encode(), password.encode()):
        return True
    if header:
        await asyncio.sleep(1)  # slows down guessing
    return False
