"""Pre-fetched models in a local folder (read-only, preferred over cache and downloads).

Layout of the ``models/`` directory::

    models/whisper/<size>/     CTranslate2 model, e.g. whisper/small/ (model.bin, config.json, tokenizer.json, ...)
    models/diarization/        the sherpa-onnx files of ``diarization_models.py``

The directory is named by the ``SPEECH2NOTE_MODELS_DIR`` environment variable; fill it with
``packaging/fetch_models.py``. Without the variable nothing is bundled.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

MODELS_ENV_VAR = "SPEECH2NOTE_MODELS_DIR"
WHISPER_SUBDIR = "whisper"
DIARIZATION_SUBDIR = "diarization"
WHISPER_REQUIRED_FILES = ("model.bin", "config.json")
# Alternative names faster-whisper treats as the same model; other sizes use their own name.
WHISPER_ALIASES = {"large-v3-turbo": "turbo"}


def models_root(base: Optional[Path] = None) -> Optional[Path]:
    """The bundled ``models/`` directory: ``base`` when given, else the one named by the env var."""
    if base is None:
        env = os.environ.get(MODELS_ENV_VAR)
        base = Path(env) if env else None
    return base if base is not None and base.is_dir() else None


def bundled_whisper_dir(model: str, base: Optional[Path] = None) -> Optional[Path]:
    """Directory of the bundled Whisper ``model`` when it is complete, else None."""
    if not model or "/" in model or "\\" in model or model.startswith("."):
        return None  # a local path, not a model size
    name = WHISPER_ALIASES.get(model, model)
    root = models_root(base)
    if root is None:
        return None
    folder = root / WHISPER_SUBDIR / name
    return folder if all((folder / file).is_file() for file in WHISPER_REQUIRED_FILES) else None


def bundled_diarization_dir(base: Optional[Path] = None) -> Optional[Path]:
    """Directory holding the bundled diarization files (may be incomplete), else None."""
    root = models_root(base)
    folder = root / DIARIZATION_SUBDIR if root is not None else None
    return folder if folder is not None and folder.is_dir() else None
