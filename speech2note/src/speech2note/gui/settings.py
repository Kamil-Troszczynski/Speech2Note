"""Persistent GUI settings stored in ``QSettings``; invalid values fall back to defaults.

Keys of removed options (e.g. ``files/model``) are simply ignored."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import QByteArray, QSettings

from speech2note.config import validate_language
from speech2note.exceptions import ConfigError

MAX_WORKERS = 64


@dataclass
class FilesSettings:
    """Options of the Files tab."""

    language: Optional[str] = None
    workers: Optional[int] = None
    output_dir: str = "notes"
    overwrite: bool = False
    multilingual: bool = False
    languages: str = ""
    speakers: bool = False


@dataclass
class LiveSettings:
    """Options of the Live tab."""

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
            language=self._language("files/language"),
            workers=self._workers("files/workers"),
            output_dir=self._text("files/output_dir", defaults.output_dir),
            overwrite=self._flag("files/overwrite", defaults.overwrite),
            multilingual=self._flag("files/multilingual", defaults.multilingual),
            languages=self._text("files/languages", defaults.languages),
            speakers=self._flag("files/speakers", defaults.speakers),
        )

    def save_files(self, s: FilesSettings) -> None:
        self._qs.setValue("files/language", s.language or "")
        self._qs.setValue("files/workers", s.workers or 0)
        self._qs.setValue("files/output_dir", s.output_dir)
        self._qs.setValue("files/overwrite", s.overwrite)
        self._qs.setValue("files/multilingual", s.multilingual)
        self._qs.setValue("files/languages", s.languages)
        self._qs.setValue("files/speakers", s.speakers)

    def load_live(self) -> LiveSettings:
        return LiveSettings(
            language=self._language("live/language"),
            microphone=self._text("live/microphone", ""),
            output=self._text("live/output", ""),
        )

    def save_live(self, s: LiveSettings) -> None:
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
