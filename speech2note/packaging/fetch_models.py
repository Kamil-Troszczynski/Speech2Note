#!/usr/bin/env python3
"""Prepare the models that the installers ship (run in CI before PyInstaller).

Output (``--output-dir``, default ``packaging/models``)::

    whisper/turbo/    Whisper large-v3-turbo as a CTranslate2 model quantised to int8 (about 810 MB)
    diarization/      the sherpa-onnx segmentation + embedding models (about 36 MB, SHA-256 verified)

Why a conversion instead of downloading the ready-made CTranslate2 repo
(``mobiuslabsgmbh/faster-whisper-large-v3-turbo``)? That repo stores float16 weights (about
1.6 GB) and CTranslate2 cannot re-quantise a converted model on disk (``ctranslate2.models.Whisper``
can only quantise at load time). The supported route to a *stored* int8 model is the transformers
converter, run on the original ``openai/whisper-large-v3-turbo`` checkpoint with
``quantization="int8"`` (the same tool faster-whisper's own models are made with). It needs
``transformers``, ``torch`` and ``ctranslate2`` -- install them only in the CI step, never in the
app. ``tokenizer.json`` and ``preprocessor_config.json`` are copied along: the latter holds the
128 mel bins large-v3 models need, without it faster-whisper silently assumes 80 and fails.

The script is idempotent (complete outputs are skipped), converts into a temporary folder that is
renamed on success, and finishes by loading the result with faster-whisper on the CPU.

    python packaging/fetch_models.py              # everything
    python packaging/fetch_models.py --dry-run    # only report what would be done
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import List, Sequence

PACKAGING_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PACKAGING_DIR / "models"
SOURCE_MODEL = "openai/whisper-large-v3-turbo"
QUANTIZATION = "int8"
COPY_FILES = ["tokenizer.json", "preprocessor_config.json"]
WHISPER_REQUIRED = ("model.bin", "config.json", "tokenizer.json", "preprocessor_config.json")
MIN_MODEL_BYTES = 500 * 1024 * 1024  # an int8 turbo model.bin is about 810 MB
EXPECTED_MEL_BINS = 128


def whisper_complete(folder: Path) -> bool:
    """True when ``folder`` holds a usable converted model (checked by presence and size)."""
    files_present = all((folder / name).is_file() for name in WHISPER_REQUIRED)
    has_vocabulary = (folder / "vocabulary.json").is_file() or (folder / "vocabulary.txt").is_file()
    return files_present and has_vocabulary and (folder / "model.bin").stat().st_size >= MIN_MODEL_BYTES


def diarization_complete(folder: Path) -> bool:
    """True when both diarization files exist and match their pinned checksums."""
    from speech2note.diarization_models import EMBEDDING_FILE, SEGMENTATION_MODEL, _is_intact

    return _is_intact(folder / SEGMENTATION_MODEL) and _is_intact(folder / EMBEDDING_FILE)


def convert_turbo(destination: Path) -> None:
    """Convert the original checkpoint to an int8 CTranslate2 model at ``destination`` (atomically)."""
    from ctranslate2.converters import TransformersConverter

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staged = Path(scratch) / "turbo"
        print(f"Converting {SOURCE_MODEL} to {QUANTIZATION} (downloads about 1.6 GB)...", flush=True)
        TransformersConverter(SOURCE_MODEL, copy_files=COPY_FILES, load_as_float16=True).convert(
            str(staged), quantization=QUANTIZATION)
        if destination.exists():
            shutil.rmtree(destination)
        staged.rename(destination)


def verify_turbo(folder: Path) -> None:
    """Raise unless the converted model has 128 mel bins and loads with faster-whisper on the CPU."""
    if not whisper_complete(folder):
        raise SystemExit(f"Incomplete model in {folder}.")
    mel_bins = json.loads((folder / "preprocessor_config.json").read_text(encoding="utf-8")).get("feature_size")
    if mel_bins != EXPECTED_MEL_BINS:
        raise SystemExit(f"preprocessor_config.json has feature_size={mel_bins}, expected {EXPECTED_MEL_BINS}.")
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
    whisper_dir = args.output_dir / "whisper" / "turbo"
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
            convert_turbo(whisper_dir)
        else:
            fetch_diarization(diarization_dir)
        if step == "whisper" and not args.dry_run:
            verify_turbo(whisper_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
