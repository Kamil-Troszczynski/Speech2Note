"""Persistent GUI settings stored in ``QSettings``; invalid values fall back to defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import QByteArray, QSettings

from speech2note.config import DEFAULT_MODEL, validate_language, validate_model
from speech2note.exceptions import ConfigError

MAX_WORKERS = 64
MAX_SPEAKERS = 20


@dataclass
class FilesSettings:
    """Options of the Files tab."""

    model: str = DEFAULT_MODEL
    language: Optional[str] = None
    workers: Optional[int] = None
    output_dir: str = "notes"
    overwrite: bool = False
    multilingual: bool = False
    languages: str = ""
    speakers: bool = False
    num_speakers: Optional[int] = None


@dataclass
class LiveSettings:
    """Options of the Live tab."""

    model: str = DEFAULT_MODEL
    language: Optional[str] = None
    microphone: str = ""
    output: str = ""


class SettingsStore:
    """Typed, validated access to a ``QSettings`` object."""

    def __init__(self, backend: QSettings) -> None:
        self._qs = backend

    def load_files(self) -> FilesSettings:
        defaults = FilesSettings()
        return FilesSettings(
            model=self._model("files/model"),
            language=self._language("files/language"),
            workers=self._workers("files/workers"),
            output_dir=self._text("files/output_dir", defaults.output_dir),
            overwrite=self._flag("files/overwrite", defaults.overwrite),
            multilingual=self._flag("files/multilingual", defaults.multilingual),
            languages=self._text("files/languages", defaults.languages),
            speakers=self._flag("files/speakers", defaults.speakers),
            num_speakers=self._positive_int("files/num_speakers", MAX_SPEAKERS),
        )

    def save_files(self, s: FilesSettings) -> None:
        self._qs.setValue("files/model", s.model)
        self._qs.setValue("files/language", s.language or "")
        self._qs.setValue("files/workers", s.workers or 0)
        self._qs.setValue("files/output_dir", s.output_dir)
        self._qs.setValue("files/overwrite", s.overwrite)
        self._qs.setValue("files/multilingual", s.multilingual)
        self._qs.setValue("files/languages", s.languages)
        self._qs.setValue("files/speakers", s.speakers)
        self._qs.setValue("files/num_speakers", s.num_speakers or 0)

    def load_live(self) -> LiveSettings:
        return LiveSettings(
            model=self._model("live/model"),
            language=self._language("live/language"),
            microphone=self._text("live/microphone", ""),
            output=self._text("live/output", ""),
        )

    def save_live(self, s: LiveSettings) -> None:
        self._qs.setValue("live/model", s.model)
        self._qs.setValue("live/language", s.language or "")
        self._qs.setValue("live/microphone", s.microphone)
        self._qs.setValue("live/output", s.output)

    def load_geometry(self) -> Optional[QByteArray]:
        value = self._qs.value("window/geometry")
        return value if isinstance(value, QByteArray) and not value.isEmpty() else None

    def save_geometry(self, geometry: QByteArray) -> None:
        self._qs.setValue("window/geometry", geometry)

    def _raw(self, key: str) -> Any:
        return self._qs.value(key)

    def _text(self, key: str, default: str) -> str:
        value = self._raw(key)
        return value if isinstance(value, str) else default

    def _flag(self, key: str, default: bool) -> bool:
        value = self._raw(key)
        if isinstance(value, bool):
            return value
        return {"true": True, "false": False}.get(str(value).lower(), default)

    def _model(self, key: str) -> str:
        value = self._text(key, DEFAULT_MODEL)
        try:
            return validate_model(value)
        except ConfigError:
            return DEFAULT_MODEL

    def _language(self, key: str) -> Optional[str]:
        value = self._text(key, "") or None
        try:
            return validate_language(value)
        except ConfigError:
            return None

    def _workers(self, key: str) -> Optional[int]:
        return self._positive_int(key, MAX_WORKERS)

    def _positive_int(self, key: str, maximum: int) -> Optional[int]:
        try:
            value = int(self._raw(key))
        except (TypeError, ValueError):
            return None
        return value if 1 <= value <= maximum else None
