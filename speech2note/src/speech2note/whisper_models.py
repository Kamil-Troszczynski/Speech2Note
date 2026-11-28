"""Locating Whisper models: a local directory, a pre-fetched copy, the cache, or a download."""

from __future__ import annotations

import logging
from pathlib import Path

from speech2note.bundled import bundled_whisper_dir

logger = logging.getLogger(__name__)


def resolve_model_path(model: str) -> str:
    """Return a local path for ``model``: a directory, the bundled copy, the cache, or a download.

    Checking the local cache first avoids a Hugging Face Hub request on every start,
    so a downloaded model works offline and no rate-limit warnings are printed.
    """
    if Path(model).is_dir():
        return model
    bundled = bundled_whisper_dir(model)
    if bundled is not None:
        return str(bundled)
    from faster_whisper.utils import download_model

    try:
        return download_model(model, local_files_only=True)
    except Exception:
        logger.info("Model %s not found locally, downloading it (first run only)...", model)
        return download_model(model)


def model_source(model: str) -> str:
    """Where ``model`` would come from: a local directory, bundled, cached, or downloaded on first use."""
    if Path(model).is_dir():
        return "local directory"
    if bundled_whisper_dir(model) is not None:
        return "bundled"
    try:
        from faster_whisper.utils import download_model

        download_model(model, local_files_only=True)
        return "cached"
    except Exception:  # not cached, or faster-whisper missing
        return "downloaded on first use"
