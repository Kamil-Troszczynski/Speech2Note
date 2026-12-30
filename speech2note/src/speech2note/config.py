"""Configuration dataclasses with early validation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional, Tuple

from speech2note.exceptions import ConfigError
from speech2note.languages import validate_language

DEVICES = ("auto", "cpu", "cuda")
DEFAULT_MODEL = "small"
# Hears Polish much better than "small" for about twice the time. Not used for live mode, which has to keep
# up with speech, nor for mixed languages, where every utterance is encoded separately (4x the time).
DEFAULT_RECORDING_MODEL = "turbo"
DEFAULT_OUTPUT_DIR = Path("transcripts")

_MODEL_NAME = re.compile(
    r"^(?:(?:tiny|base|small|medium)(?:\.en)?|large(?:-v[123])?|turbo|large-v3-turbo|distil-[\w.\-]+)$"
)


def validate_model(name: str) -> str:
    """Return ``name`` if it is a known faster-whisper size or an existing directory."""
    if name.strip() and (_MODEL_NAME.match(name) or Path(name).is_dir()):
        return name
    raise ConfigError(
        f"Unknown model: '{name}'. Allowed: tiny, base, small, medium, large-v1/v2/v3, "
        "turbo, .en variants, distil-*, or a path to a local model directory."
    )


@dataclass(frozen=True)
class EngineConfig:
    """Settings of the speech-to-text engine."""

    model_size: str = DEFAULT_MODEL
    device: str = "auto"
    compute_type: str = "auto"
    cpu_threads: int = 0
    language: Optional[str] = None
    beam_size: int = 5
    vad_filter: bool = True

    def __post_init__(self) -> None:
        validate_model(self.model_size)
        object.__setattr__(self, "language", validate_language(self.language))
        if self.device not in DEVICES:
            raise ConfigError(f"Invalid device: '{self.device}' (auto, cpu, cuda).")
        if self.cpu_threads < 0:
            raise ConfigError("The number of CPU threads cannot be negative.")
        if self.beam_size < 1:
            raise ConfigError("beam_size must be >= 1.")


@dataclass(frozen=True)
class BatchConfig:
    """Settings of batch transcription."""

    output_dir: Path = DEFAULT_OUTPUT_DIR
    workers: Optional[int] = None
    overwrite: bool = False
    file_languages: Mapping[Path, str] = field(default_factory=dict)
    multilingual: bool = False
    languages: Tuple[str, ...] = ()
    speakers: bool = False

    def __post_init__(self) -> None:
        if self.workers is not None and self.workers < 1:
            raise ConfigError("The number of workers must be >= 1.")
        object.__setattr__(self, "file_languages", {
            path: validate_language(code) for path, code in self.file_languages.items()})
        object.__setattr__(self, "languages", tuple(dict.fromkeys(
            validate_language(code) for code in self.languages)))

    @property
    def mixed_languages(self) -> bool:
        """Per-utterance language detection is on when requested or implied by a candidate set."""
        return self.multilingual or bool(self.languages)


@dataclass(frozen=True)
class LiveConfig:
    """Settings of live (microphone) transcription."""

    output: Path = DEFAULT_OUTPUT_DIR / "live.md"
    max_chunk_seconds: float = 30.0
    silence_ms: int = 700
    min_speech_ms: int = 200
    sample_rate: int = 16000
    queue_maxsize: int = 8

    def __post_init__(self) -> None:
        if self.max_chunk_seconds <= 0:
            raise ConfigError("max-chunk-seconds must be greater than zero.")
        if self.silence_ms <= 0 or self.min_speech_ms < 0:
            raise ConfigError("Silence and minimum speech durations must be positive.")
        if self.sample_rate <= 0 or self.queue_maxsize < 1:
            raise ConfigError("sample_rate and queue_maxsize must be positive.")
