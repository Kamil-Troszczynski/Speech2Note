"""Models shipped inside the installed app (read-only, preferred over cache and downloads).

Layout of the ``models/`` directory::

    models/whisper/<size>/     CTranslate2 model, e.g. whisper/small/ (model.bin, config.json, tokenizer.json, ...)
    models/diarization/        the sherpa-onnx files of ``diarization_models.py``

It is found next to the frozen executable (PyInstaller one-folder: ``_internal/models``,
macOS ``.app``: ``Contents/Resources/models``) or through ``SPEECH2NOTE_MODELS_DIR``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional

MODELS_ENV_VAR = "SPEECH2NOTE_MODELS_DIR"
MODELS_DIRNAME = "models"
WHISPER_SUBDIR = "whisper"
DIARIZATION_SUBDIR = "diarization"
WHISPER_REQUIRED_FILES = ("model.bin", "config.json")
# Alternative names faster-whisper treats as the same model; other sizes use their own name.
WHISPER_ALIASES = {"large-v3-turbo": "turbo"}


def _candidate_roots() -> List[Path]:
    """Places a ``models/`` directory may live, most specific first."""
    env = os.environ.get(MODELS_ENV_VAR)
    if env:
        return [Path(env)]
    if not getattr(sys, "frozen", False):
        return []
    bundle_dir = getattr(sys, "_MEIPASS", None)
    exe_dir = Path(sys.executable).resolve().parent
    roots = [Path(bundle_dir) / MODELS_DIRNAME] if bundle_dir else []
    roots += [
        exe_dir / "_internal" / MODELS_DIRNAME,
        exe_dir / MODELS_DIRNAME,
        exe_dir.parent / "Resources" / MODELS_DIRNAME,  # macOS: Speech2Note.app/Contents/Resources
    ]
    return roots


def models_root(base: Optional[Path] = None) -> Optional[Path]:
    """The bundled ``models/`` directory: ``base`` itself when given, else the first existing candidate."""
    if base is not None:
        return base if base.is_dir() else None
    return next((root for root in _candidate_roots() if root.is_dir()), None)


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
