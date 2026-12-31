"""Is there a newer version on GitHub? Asked once, when the window opens.

It only looks and offers (the owner, 31 Dec 2026): the browser does the
downloading, and nothing on this PC is replaced from here. No connection, or an
answer that is no version, is no news and never an error: the dash has a race
to plan. Nothing is sent but the request for one small file.
"""
from __future__ import annotations

import re
import threading
import urllib.request
from typing import Callable, Optional

from . import __version__

REPO = "scavidus/ultimate-strategy-dash"
# The file that holds the version, as last released: no releases page to keep
# up, and none of the hourly limit of GitHub's API.
SOURCE = f"https://raw.githubusercontent.com/{REPO}/main/usd/__init__.py"
TIMEOUT = 5.0       # seconds
MOST = 20_000       # bytes: the file is a few lines

Version = tuple[int, int, int]


def version_in(text: str) -> Optional[Version]:
    """The version a `usd/__init__.py` gives, or None."""
    m = re.search(r'^__version__ = "(\d{1,4})\.(\d{1,4})\.(\d{1,4})"\s*$', text, re.M)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def fetch() -> str:
    with urllib.request.urlopen(SOURCE, timeout=TIMEOUT) as resp:
        return resp.read(MOST).decode("utf-8", "replace")


def newer(fetch: Callable[[], str] = fetch, own: str = __version__) -> str:
    """The version to offer, as "8.27.0"; "" if there is none, or no answer."""
    try:
        there = version_in(fetch())
    except Exception:       # offline, a proxy, a certificate: all no news
        return ""
    here = version_in(f'__version__ = "{own}"')
    if there is None or here is None or there <= here:
        return ""
    return ".".join(map(str, there))


def download_url(version: str) -> str:
    """The zip of that version, as GitHub packs it from its tag."""
    return f"https://github.com/{REPO}/archive/refs/tags/v{version}.zip"


class Check:
    """`newer`, off the window's thread: a slow connection holds nothing up."""

    def __init__(self, look: Callable[[], str] = newer) -> None:
        self._look, self.found = look, ""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self.found = self._look()

    @property
    def done(self) -> bool:
        return not self._thread.is_alive()
