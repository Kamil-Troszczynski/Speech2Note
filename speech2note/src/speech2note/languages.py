"""Whisper language codes: the table of names, validation and parsing of user input."""

from __future__ import annotations

from typing import Mapping, Optional, Tuple

from speech2note.exceptions import ConfigError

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


def parse_language_list(text: str) -> Tuple[str, ...]:
    """Parse ``"en, Polish"`` into lowercase, de-duplicated, validated codes (empty: no restriction)."""
    codes = (validate_language(part.strip()) for part in text.split(",") if part.strip())
    return tuple(dict.fromkeys(code for code in codes if code))
