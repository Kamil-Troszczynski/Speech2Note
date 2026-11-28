#!/usr/bin/env python3
"""Download the default models into one folder, for running Speech2Note fully offline.

Point ``SPEECH2NOTE_MODELS_DIR`` at the output folder and the CLI uses these models instead of the
Hugging Face cache or downloads (see ``bundled.py``).

Output (``--output-dir``, default ``packaging/models``)::

    whisper/small/    Whisper small in CTranslate2 format (about 465 MB)
    diarization/      the sherpa-onnx segmentation + embedding models (about 36 MB, SHA-256 verified)

The Whisper model is the ready-made CTranslate2 conversion faster-whisper itself downloads
(``Systran/faster-whisper-small``), so no conversion tooling is needed. The script is idempotent
(complete outputs are skipped), downloads into a temporary folder that is renamed on success, and
finishes by loading the result with faster-whisper on the CPU.

    python packaging/fetch_models.py              # everything
    python packaging/fetch_models.py --dry-run    # only report what would be done
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path
from typing import List, Sequence

PACKAGING_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PACKAGING_DIR / "models"
WHISPER_MODEL = "small"
WHISPER_REQUIRED = ("model.bin", "config.json", "tokenizer.json")
MIN_MODEL_BYTES = 300 * 1024 * 1024  # small's model.bin is about 465 MB


def whisper_complete(folder: Path) -> bool:
    """True when ``folder`` holds a usable model (checked by presence and size)."""
    files_present = all((folder / name).is_file() for name in WHISPER_REQUIRED)
    has_vocabulary = (folder / "vocabulary.json").is_file() or (folder / "vocabulary.txt").is_file()
    return files_present and has_vocabulary and (folder / "model.bin").stat().st_size >= MIN_MODEL_BYTES


def diarization_complete(folder: Path) -> bool:
    """True when both diarization files exist and match their pinned checksums."""
    from speech2note.diarization_models import EMBEDDING_FILE, SEGMENTATION_MODEL, _is_intact

    return _is_intact(folder / SEGMENTATION_MODEL) and _is_intact(folder / EMBEDDING_FILE)


def download_whisper(destination: Path) -> None:
    """Download the CTranslate2 Whisper model to ``destination`` (atomically)."""
    from faster_whisper.utils import download_model

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staged = Path(scratch) / WHISPER_MODEL
        print(f"Downloading Whisper {WHISPER_MODEL} (about 465 MB)...", flush=True)
        download_model(WHISPER_MODEL, output_dir=str(staged))
        shutil.rmtree(staged / ".cache", ignore_errors=True)  # huggingface_hub bookkeeping, not needed
        if destination.exists():
            shutil.rmtree(destination)
        staged.rename(destination)


def verify_whisper(folder: Path) -> None:
    """Raise unless the model is complete and loads with faster-whisper on the CPU."""
    if not whisper_complete(folder):
        raise SystemExit(f"Incomplete model in {folder}.")
    from faster_whisper import WhisperModel

    WhisperModel(str(folder), device="cpu", compute_type="int8")
    print(f"Verified: {folder} loads with faster-whisper (cpu, int8).")


def fetch_diarization(folder: Path) -> None:
    """Download the diarization models into ``folder`` (reuses the app's verified download logic)."""
    from speech2note.diarization_models import download_diarization_models

    print("Fetching diarization models...", flush=True)
    download_diarization_models(folder)
    if not diarization_complete(folder):
        raise SystemExit(f"Diarization models in {folder} are incomplete.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch and prepare the models bundled with the installers.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
                        help=f"target models directory (default: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("--skip-whisper", action="store_true", help="do not prepare the Whisper model")
    parser.add_argument("--skip-diarization", action="store_true", help="do not fetch the diarization models")
    parser.add_argument("--dry-run", action="store_true", help="only report what would be done")
    return parser


def main(argv: Sequence[str] = ()) -> int:
    args = build_parser().parse_args(list(argv) if argv else None)
    whisper_dir = args.output_dir / "whisper" / WHISPER_MODEL
    diarization_dir = args.output_dir / "diarization"
    steps: List[str] = []
    if not args.skip_whisper:
        steps.append("whisper")
    if not args.skip_diarization:
        steps.append("diarization")
    for step in steps:
        done = whisper_complete(whisper_dir) if step == "whisper" else diarization_complete(diarization_dir)
        target = whisper_dir if step == "whisper" else diarization_dir
        if args.dry_run:
            print(f"[dry-run] {step}: {'present, would skip' if done else 'missing, would fetch'} ({target})")
        elif done:
            print(f"{step}: already present in {target}, skipping.")
        elif step == "whisper":
            download_whisper(whisper_dir)
        else:
            fetch_diarization(diarization_dir)
        if step == "whisper" and not args.dry_run:
            verify_whisper(whisper_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
