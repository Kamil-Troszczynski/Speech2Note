"""Configuration dataclasses with early validation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional, Sequence, Tuple

from speech2note.exceptions import ConfigError

DEVICES = ("auto", "cpu", "cuda")
DEFAULT_MODEL = "small"
SUGGESTED_MODELS = (
    "tiny", "tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en",
    "large-v1", "large-v2", "large-v3", "turbo", "distil-large-v3",
)

LANGUAGE_NAMES: Mapping[str, str] = {
    "en": "English", "zh": "Chinese", "de": "German", "es": "Spanish", "ru": "Russian",
    "ko": "Korean", "fr": "French", "ja": "Japanese", "pt": "Portuguese", "tr": "Turkish",
    "pl": "Polish", "ca": "Catalan", "nl": "Dutch", "ar": "Arabic", "sv": "Swedish",
    "it": "Italian", "id": "Indonesian", "hi": "Hindi", "fi": "Finnish", "vi": "Vietnamese",
    "he": "Hebrew", "uk": "Ukrainian", "el": "Greek", "ms": "Malay", "cs": "Czech",
    "ro": "Romanian", "da": "Danish", "hu": "Hungarian", "ta": "Tamil", "no": "Norwegian",
    "th": "Thai", "ur": "Urdu", "hr": "Croatian", "bg": "Bulgarian", "lt": "Lithuanian",
    "la": "Latin", "mi": "Maori", "ml": "Malayalam", "cy": "Welsh", "sk": "Slovak",
    "te": "Telugu", "fa": "Persian", "lv": "Latvian", "bn": "Bengali", "sr": "Serbian",
    "az": "Azerbaijani", "sl": "Slovenian", "kn": "Kannada", "et": "Estonian",
    "mk": "Macedonian", "br": "Breton", "eu": "Basque", "is": "Icelandic", "hy": "Armenian",
    "ne": "Nepali", "mn": "Mongolian", "bs": "Bosnian", "kk": "Kazakh", "sq": "Albanian",
    "sw": "Swahili", "gl": "Galician", "mr": "Marathi", "pa": "Punjabi", "si": "Sinhala",
    "km": "Khmer", "sn": "Shona", "yo": "Yoruba", "so": "Somali", "af": "Afrikaans",
    "oc": "Occitan", "ka": "Georgian", "be": "Belarusian", "tg": "Tajik", "sd": "Sindhi",
    "gu": "Gujarati", "am": "Amharic", "yi": "Yiddish", "lo": "Lao", "uz": "Uzbek",
    "fo": "Faroese", "ht": "Haitian Creole", "ps": "Pashto", "tk": "Turkmen",
    "nn": "Norwegian Nynorsk", "mt": "Maltese", "sa": "Sanskrit", "lb": "Luxembourgish",
    "my": "Burmese", "bo": "Tibetan", "tl": "Tagalog", "mg": "Malagasy", "as": "Assamese",
    "tt": "Tatar", "haw": "Hawaiian", "ln": "Lingala", "ha": "Hausa", "ba": "Bashkir",
    "jw": "Javanese", "su": "Sundanese", "yue": "Cantonese",
}
WHISPER_LANGUAGES = frozenset(LANGUAGE_NAMES)
_CODES_BY_NAME = {name.lower(): code for code, name in LANGUAGE_NAMES.items()}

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


def validate_language(code: Optional[str]) -> Optional[str]:
    """Return the lowercase Whisper code for ``code`` (a code or an English name); None = auto-detect."""
    if code is None:
        return None
    key = code.strip().lower()
    if key in WHISPER_LANGUAGES:
        return key
    if key in _CODES_BY_NAME:
        return _CODES_BY_NAME[key]
    raise ConfigError(f"Invalid language code: '{code}' (e.g. pl, en, or a name such as Polish).")


def language_name(code: str) -> str:
    """Full English name of a Whisper language code (the code itself if unknown)."""
    return LANGUAGE_NAMES.get(code, code)


def parse_language_list(text: str) -> Tuple[str, ...]:
    """Parse ``"en, Polish"`` into lowercase, de-duplicated, validated codes (empty: no restriction)."""
    codes = (validate_language(part.strip()) for part in text.split(",") if part.strip())
    return tuple(dict.fromkeys(code for code in codes if code))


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

    inputs: Sequence[Path] = field(default_factory=tuple)
    output_dir: Path = Path("notes")
    workers: Optional[int] = None
    overwrite: bool = False
    file_languages: Mapping[Path, str] = field(default_factory=dict)
    multilingual: bool = False
    languages: Tuple[str, ...] = ()
    speakers: bool = False
    num_speakers: Optional[int] = None

    def __post_init__(self) -> None:
        if self.workers is not None and self.workers < 1:
            raise ConfigError("The number of workers must be >= 1.")
        if self.num_speakers is not None and self.num_speakers < 1:
            raise ConfigError("The number of speakers must be >= 1.")
        object.__setattr__(self, "file_languages", {
            path: validate_language(code) for path, code in self.file_languages.items()})
        object.__setattr__(self, "languages", tuple(dict.fromkeys(
            validate_language(code) for code in self.languages)))

    @property
    def mixed_languages(self) -> bool:
        """Per-utterance language detection is on when requested or implied by a candidate set."""
        return self.multilingual or bool(self.languages)

    @property
    def identify_speakers(self) -> bool:
        """Speaker identification is on when requested, or implied by a fixed count."""
        return self.speakers or self.num_speakers is not None


@dataclass(frozen=True)
class LiveConfig:
    """Settings of live (microphone) transcription."""

    output: Path = Path("notes/live.md")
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
