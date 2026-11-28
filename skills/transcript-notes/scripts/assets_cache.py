"""One download cache for everything the note scripts fetch once (MathJax, Mermaid, fonts)."""

from __future__ import annotations

import urllib.request
from pathlib import Path

CACHE_DIR = Path.home() / ".cache" / "transcript-notes"


def cached_download(url: str, name: str, timeout: float = 120) -> Path:
    """Return the cached copy of ``url`` at ``CACHE_DIR/name``, downloading it on first use.

    The file is written under a temporary name and renamed, so an interrupted download never
    leaves a truncated file behind. Raises ``OSError`` when the download fails.
    """
    path = CACHE_DIR / name
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".part")
        with urllib.request.urlopen(url, timeout=timeout) as response:
            partial.write_bytes(response.read())
        partial.replace(path)
    return path
