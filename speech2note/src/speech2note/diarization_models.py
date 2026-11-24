"""Locating and downloading the speaker-diarization models (local-first).

Two ONNX models are used through sherpa-onnx:

* segmentation: pyannote segmentation 3.0 (about 7 MB archive);
* embedding: WeSpeaker CAM++ trained on VoxCeleb (about 29 MB). VoxCeleb contains
  speech from celebrities of many nationalities, and speaker embeddings depend on the
  voice rather than the words, so it behaves well on non-English recordings too. It is
  small and CPU-friendly. Change ``EMBEDDING_FILE`` to swap models.
"""

from __future__ import annotations

import importlib.util
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from speech2note.bundled import bundled_diarization_dir
from speech2note.cache import (
    Opener,
    cache_error,
    cached_file,
    download_atomic,
    extract_member_atomic,
    file_sha256,
    user_cache_dir,
)


RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENTATION_ARCHIVE_URL = (
    f"{RELEASES}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
)
EMBEDDING_FILE = "wespeaker_en_voxceleb_CAM++.onnx"
EMBEDDING_URL = f"{RELEASES}/speaker-recongition-models/{quote(EMBEDDING_FILE)}"  # sic: upstream typo
SEGMENTATION_MODEL = "pyannote-segmentation-3.0.onnx"
INSTALL_HINT = "pip install speech2note[speakers]"
# SHA-256 of the model files as stored in the cache (the segmentation one is the unpacked model.onnx).
MODEL_SHA256 = {
    SEGMENTATION_MODEL: "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079",
    EMBEDDING_FILE: "7acd352a0372de23ce49379b02864833b7f3f501b4ea25248fc977389f08e5fc",
}

_DOWNLOAD_LOCK = threading.Lock()


@dataclass(frozen=True)
class DiarizationModels:
    """Paths of the two model files."""

    segmentation: Path
    embedding: Path


def models_dir() -> Path:
    return user_cache_dir() / "diarization"


def _expected_paths(folder: Optional[Path] = None) -> DiarizationModels:
    folder = folder or models_dir()
    return DiarizationModels(folder / SEGMENTATION_MODEL, folder / EMBEDDING_FILE)


def bundled_diarization_models() -> Optional[DiarizationModels]:
    """The models shipped with the app when both files are present and intact, else None."""
    folder = bundled_diarization_dir()
    if folder is None:
        return None
    paths = _expected_paths(folder)
    return paths if _is_intact(paths.segmentation) and _is_intact(paths.embedding) else None


def _is_intact(path: Path) -> bool:
    """True for a non-empty file that matches its pinned checksum (a truncated file does not)."""
    if cached_file(path) is None:
        return False
    expected = MODEL_SHA256.get(path.name)
    return expected is None or file_sha256(path) == expected


def diarization_models_cached() -> bool:
    """True when both model files are bundled or already in the cache and intact."""
    if bundled_diarization_models() is not None:
        return True
    paths = _expected_paths()
    return _is_intact(paths.segmentation) and _is_intact(paths.embedding)


def sherpa_installed() -> bool:
    """True when the optional ``sherpa-onnx`` package is importable."""
    return importlib.util.find_spec("sherpa_onnx") is not None


def speaker_support_status() -> str:
    """One-line description for ``speech2note info`` and the System tab."""
    if not sherpa_installed():
        return f"not installed ({INSTALL_HINT})"
    if bundled_diarization_models() is not None:
        return "available (models bundled)"
    if diarization_models_cached():
        return "available (models cached)"
    return "available (models are downloaded on first use, about 40 MB)"


def ensure_diarization_models(opener: Opener = urllib.request.urlopen) -> DiarizationModels:
    """Return the model paths, downloading whatever is missing or damaged (thread-safe).

    Bundled files win and are never written to; the user cache is the fallback.
    """
    bundled = bundled_diarization_models()
    if bundled is not None:
        return bundled
    return download_diarization_models(models_dir(), opener)


def download_diarization_models(folder: Path, opener: Opener = urllib.request.urlopen) -> DiarizationModels:
    """Make sure both verified model files exist in ``folder``, downloading missing or damaged ones."""
    paths = _expected_paths(folder)
    with _DOWNLOAD_LOCK:
        if not _is_intact(paths.embedding):
            download_atomic(EMBEDDING_URL, paths.embedding, opener, MODEL_SHA256.get(EMBEDDING_FILE))
        if not _is_intact(paths.segmentation):
            _download_segmentation(paths.segmentation, opener)
    return paths


def _download_segmentation(destination: Path, opener: Opener) -> None:
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=destination.parent)
    except OSError as exc:
        raise cache_error(destination.parent, exc) from exc
    with scratch as folder:
        archive = download_atomic(SEGMENTATION_ARCHIVE_URL, Path(folder) / "segmentation.tar.bz2", opener)
        extract_member_atomic(archive, "model.onnx", destination, MODEL_SHA256.get(SEGMENTATION_MODEL))
