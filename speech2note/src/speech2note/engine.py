"""Speech-to-text engine abstraction and the faster-whisper implementation."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, List, Optional, Protocol, Sequence, Tuple, Union

from speech2note.audio import WHISPER_SAMPLE_RATE, load_audio
from speech2note.bundled import bundled_whisper_dir
from speech2note.config import EngineConfig
from speech2note.multilingual import Detection, restrict_to_candidates, silero_speech_spans, transcribe_mixed

if TYPE_CHECKING:
    import numpy as np

logger = logging.getLogger(__name__)

FALLBACK_DEVICE = "cpu"
FALLBACK_COMPUTE_TYPE = "int8"


@dataclass(frozen=True)
class Word:
    """A word with optional timing (seconds); ``text`` keeps its leading space."""

    text: str
    start: Optional[float] = None
    end: Optional[float] = None


@dataclass(frozen=True)
class Segment:
    """A recognised piece of speech; times are in seconds.

    ``language`` is set in multilingual mode, ``speaker`` (1-based) after speaker
    identification, and ``words`` when word timestamps were requested.
    """

    start: float
    end: float
    text: str
    language: Optional[str] = None
    speaker: Optional[int] = None
    words: Tuple[Word, ...] = ()


@dataclass(frozen=True)
class TranscribeOptions:
    """Per-call overrides of the engine settings.

    ``language`` None means "use the engine's configured language" (auto-detect if unset).
    """

    language: Optional[str] = None
    multilingual: bool = False
    word_timestamps: bool = False
    languages: Tuple[str, ...] = ()


@dataclass(frozen=True)
class TranscriptionResult:
    """Outcome of transcribing one recording or chunk."""

    segments: List[Segment] = field(default_factory=list)
    language: str = ""
    duration: float = 0.0
    device: str = ""
    compute_type: str = ""


class Transcriber(Protocol):
    """Anything that turns audio (a file or a 16 kHz mono float32 array) into text."""

    def transcribe(self, audio: Union[Path, "np.ndarray"], options: Optional[TranscribeOptions] = None) -> TranscriptionResult: ...


TranscriberFactory = Callable[[], Transcriber]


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


def _to_segment(raw: Any) -> Segment:
    words = tuple(Word(w.word, w.start, w.end) for w in (raw.words or ()))
    return Segment(raw.start, raw.end, raw.text.strip(), words=words)


class WhisperTranscriber:
    """faster-whisper backed transcriber. Not thread-safe: use one instance per thread."""

    def __init__(self, config: EngineConfig) -> None:
        self._config = config
        self.device, self.compute_type = config.device, config.compute_type
        self._model = self._load_model()

    def _load_model(self) -> Any:
        from faster_whisper import WhisperModel

        model_path = resolve_model_path(self._config.model_size)

        def build(device: str, compute_type: str) -> Any:
            return WhisperModel(
                model_path,
                device=device,
                compute_type=compute_type,
                cpu_threads=self._config.cpu_threads,
            )

        try:
            return build(self.device, self.compute_type)
        except Exception as exc:
            if self.device != "cuda":
                raise
            logger.warning("Could not start the model on the GPU (%s). Falling back to CPU.", exc)
            self.device, self.compute_type = FALLBACK_DEVICE, FALLBACK_COMPUTE_TYPE
            return build(self.device, self.compute_type)

    def transcribe(self, audio: Union[Path, "np.ndarray"], options: Optional[TranscribeOptions] = None) -> TranscriptionResult:
        """Transcribe a file path or a 16 kHz mono float32 array.

        With ``options.multilingual`` the language of every utterance is detected
        (see ``multilingual.py``), unless a language is fixed for the call or the
        engine, in which case that language wins.
        """
        options = options or TranscribeOptions()
        source = load_audio(audio) if isinstance(audio, Path) else audio
        language = options.language or self._config.language
        if options.multilingual and language:
            logger.info("Language is fixed to '%s'; ignoring mixed-language detection.", language)
        elif options.multilingual:
            return self._transcribe_mixed(source, options)
        segments, info = self._run(source, language, self._config.vad_filter, options.word_timestamps)
        return self._result(segments, info.language, info.duration)

    def _transcribe_mixed(self, audio: "np.ndarray", options: TranscribeOptions) -> TranscriptionResult:
        segments, dominant = transcribe_mixed(
            audio,
            silero_speech_spans,
            detect=lambda clip: self._detect_language(clip, options.languages),
            transcribe=lambda clip, lang: self._run(
                clip, lang, self._config.vad_filter, options.word_timestamps)[0],
            fallback_language=lambda: self._whole_file_language(audio, options.languages),
        )
        return self._result(segments, dominant, len(audio) / WHISPER_SAMPLE_RATE)

    def _detect_language(self, audio: "np.ndarray", allowed: Sequence[str] = ()) -> Optional[Detection]:
        language, confidence, probabilities = self._model.detect_language(audio)
        if allowed:
            return restrict_to_candidates(probabilities, allowed)
        return Detection(language, confidence)

    def _whole_file_language(self, audio: "np.ndarray", allowed: Sequence[str]) -> str:
        detection = self._detect_language(audio, allowed)
        return detection.language if detection else allowed[0]

    def _run(
        self, audio: "np.ndarray", language: Optional[str], vad_filter: bool, word_timestamps: bool
    ) -> Tuple[List[Segment], Any]:
        raw_segments, info = self._model.transcribe(
            audio,
            language=language,
            beam_size=self._config.beam_size,
            vad_filter=vad_filter,
            word_timestamps=word_timestamps,
        )
        return [_to_segment(s) for s in raw_segments if s.text.strip()], info

    def _result(self, segments: List[Segment], language: str, duration: float) -> TranscriptionResult:
        return TranscriptionResult(
            segments=segments,
            language=language,
            duration=duration,
            device=self.device,
            compute_type=self.compute_type,
        )
