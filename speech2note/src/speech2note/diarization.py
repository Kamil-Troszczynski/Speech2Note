"""Speaker diarization: who spoke when, using sherpa-onnx (no PyTorch)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Protocol

import numpy as np

from speech2note.diarization_models import INSTALL_HINT, ensure_diarization_models
from speech2note.exceptions import DependencyMissingError, DiarizationError

SAMPLE_RATE = 16000
CLUSTER_THRESHOLD = 0.5  # used when the number of speakers is not fixed
MIN_DURATION_ON = 0.3
MIN_DURATION_OFF = 0.5
DEFAULT_THREADS = 2


@dataclass(frozen=True)
class SpeakerTurn:
    """A time span (seconds) during which one speaker talks; ``speaker`` is a raw cluster id."""

    start: float
    end: float
    speaker: int


class Diarizer(Protocol):
    """Anything that can split a mono float32 recording into speaker turns."""

    def diarize(self, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> List[SpeakerTurn]: ...


DiarizerFactory = Callable[[], Diarizer]


def require_speaker_support() -> None:
    """Raise ``DependencyMissingError`` early if sherpa-onnx is not installed."""
    _import_sherpa()


def _import_sherpa() -> Any:
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise DependencyMissingError(
            f"Speaker identification requires sherpa-onnx. Install: {INSTALL_HINT}"
        ) from exc
    return sherpa_onnx


class SherpaDiarizer:
    """``Diarizer`` backed by ``sherpa_onnx.OfflineSpeakerDiarization``.

    Models are fetched on first use (see ``diarization_models``). ``num_speakers``
    fixes the speaker count; ``None`` lets clustering decide. Not thread-safe: use one
    instance per thread.
    """

    def __init__(self, num_speakers: Optional[int] = None, num_threads: int = DEFAULT_THREADS) -> None:
        sherpa = _import_sherpa()
        models = ensure_diarization_models()
        config = sherpa.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(models.segmentation)
                ),
                num_threads=num_threads,
            ),
            embedding=sherpa.SpeakerEmbeddingExtractorConfig(
                model=str(models.embedding), num_threads=num_threads
            ),
            clustering=sherpa.FastClusteringConfig(
                num_clusters=num_speakers or -1, threshold=CLUSTER_THRESHOLD
            ),
            min_duration_on=MIN_DURATION_ON,
            min_duration_off=MIN_DURATION_OFF,
        )
        if not config.validate():
            raise DiarizationError("Invalid speaker diarization configuration or model files.")
        self._engine = sherpa.OfflineSpeakerDiarization(config)

    def diarize(self, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> List[SpeakerTurn]:
        if sample_rate != self._engine.sample_rate:
            raise DiarizationError(
                f"Diarization needs {self._engine.sample_rate} Hz audio, got {sample_rate} Hz."
            )
        result = self._engine.process(audio.astype(np.float32, copy=False)).sort_by_start_time()
        return [SpeakerTurn(r.start, r.end, int(r.speaker)) for r in result]
