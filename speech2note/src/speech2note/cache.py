"""Per-user cache directory plus atomic download and safe extraction helpers."""

from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import sys
import tarfile
import urllib.request
import uuid
from pathlib import Path
from typing import IO, Any, Callable, Optional

from speech2note.exceptions import ModelDownloadError

APP_DIR_NAME = "speech2note"
CACHE_ENV_VAR = "SPEECH2NOTE_CACHE_DIR"
DOWNLOAD_TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1024 * 256

Opener = Callable[..., Any]  # urlopen-compatible: returns a context-managed response


def user_cache_dir() -> Path:
    """Return the per-user cache directory (honours ``SPEECH2NOTE_CACHE_DIR``)."""
    override = os.environ.get(CACHE_ENV_VAR)
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / APP_DIR_NAME


def cache_error(path: Path, exc: BaseException) -> ModelDownloadError:
    """Error for a cache location that cannot be created or written."""
    return ModelDownloadError(f"Cannot use the cache directory {path}: {exc}")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_file(path: Path, expected_sha256: Optional[str]) -> None:
    """Raise ``ModelDownloadError`` unless ``path`` matches the pinned SHA-256 (if any)."""
    if expected_sha256 is not None and file_sha256(path) != expected_sha256:
        raise ModelDownloadError(f"Checksum mismatch for {path.name}; the file was not saved.")


def download_atomic(
    url: str, destination: Path, opener: Opener = urllib.request.urlopen, sha256: Optional[str] = None
) -> Path:
    """Download ``url`` to ``destination`` via a temp file and ``os.replace``.

    The size is checked against ``Content-Length`` when the server sends it, and the
    content against ``sha256`` when given; on any mismatch nothing is cached.
    """
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.part")
        out = open(temp, "wb")  # noqa: SIM115 (opened here so that an open failure is a cache error)
    except OSError as exc:
        raise cache_error(destination.parent, exc) from exc
    try:
        with out:
            expected_size = _copy_response(url, out, opener, destination.name)
        _check_size(temp, expected_size, destination.name)
        verify_file(temp, sha256)
        os.replace(temp, destination)
    except OSError as exc:
        raise cache_error(destination.parent, exc) from exc
    finally:
        temp.unlink(missing_ok=True)
    return destination


def _copy_response(url: str, out: IO[bytes], opener: Opener, name: str) -> Optional[int]:
    """Stream the response into ``out``; return the announced ``Content-Length`` if any."""
    try:
        with opener(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            shutil.copyfileobj(response, out, CHUNK_BYTES)
            return _content_length(response)
    except (OSError, ValueError, http.client.HTTPException) as exc:  # URLError is an OSError
        raise ModelDownloadError(
            f"Could not download {name} from {url}: {exc}. Check your internet connection and try again."
        ) from exc


def _check_size(path: Path, expected: Optional[int], name: str) -> None:
    if expected is not None and path.stat().st_size != expected:
        raise ModelDownloadError(
            f"Incomplete download of {name} ({path.stat().st_size} of {expected} bytes). "
            "Check your internet connection and try again."
        )


def _content_length(response: object) -> Optional[int]:
    headers = getattr(response, "headers", None)
    value = headers.get("Content-Length") if headers is not None else None
    return int(value) if value is not None and str(value).isdigit() else None


def extract_member_atomic(archive: Path, member_suffix: str, destination: Path, sha256: Optional[str] = None) -> Path:
    """Copy the single archive member whose name ends with ``member_suffix`` to ``destination``.

    Only that one regular file is read, and it is written to a path chosen by the caller,
    so member names can never cause path traversal.
    """
    temp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.part")
    try:
        with tarfile.open(archive, "r:*") as tar:
            member = next(
                (m for m in tar.getmembers() if m.isfile() and m.name.endswith(member_suffix)), None
            )
            source = tar.extractfile(member) if member is not None else None
            if source is None:
                raise ModelDownloadError(f"{archive.name} does not contain {member_suffix}.")
            with source, open(temp, "wb") as out:
                shutil.copyfileobj(source, out, CHUNK_BYTES)
        verify_file(temp, sha256)
        os.replace(temp, destination)
    except (OSError, tarfile.TarError) as exc:
        raise ModelDownloadError(f"Could not unpack {archive.name}: {exc}") from exc
    finally:
        temp.unlink(missing_ok=True)
    return destination


def cached_file(path: Path) -> Optional[Path]:
    """Return ``path`` if it exists as a non-empty file, else ``None``."""
    return path if path.is_file() and path.stat().st_size > 0 else None
