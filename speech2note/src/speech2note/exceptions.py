"""Custom exceptions. Messages are user-facing (English)."""


class Speech2NoteError(Exception):
    """Base class for all expected Speech2Note errors."""


class ConfigError(Speech2NoteError):
    """Invalid configuration or command-line values."""


class InputError(Speech2NoteError):
    """Missing, unreadable or empty input path."""


class InvalidAudioError(Speech2NoteError):
    """File is empty, corrupt or cannot be decoded."""


class NoAudioStreamError(InvalidAudioError):
    """Media file contains no audio stream."""


class OutputError(Speech2NoteError):
    """Output directory or file cannot be created or written."""


class AudioDeviceError(Speech2NoteError):
    """Microphone is missing or cannot be opened."""


class TranscriptionError(Speech2NoteError):
    """The transcription pipeline failed unexpectedly (e.g. a worker thread died)."""


class ModelDownloadError(Speech2NoteError):
    """A model file could not be downloaded or unpacked."""


class DiarizationError(Speech2NoteError):
    """Speaker identification failed."""


class DependencyMissingError(Speech2NoteError):
    """An optional dependency required by the command is not installed."""
