"""Injectable collaborators of the GUI; tests replace them with fakes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from speech2note.config import EngineConfig
from speech2note.devices import InputDevice, list_input_devices
from speech2note.diarization import DiarizerFactory, SherpaDiarizer, require_speaker_support
from speech2note.engine import TranscriberFactory, WhisperTranscriber
from speech2note.hardware import HardwareInfo, detect_hardware
from speech2note.live import AudioSource, SoundDeviceSource


def whisper_factory(config: EngineConfig) -> TranscriberFactory:
    """Factory creating a real faster-whisper transcriber."""
    return lambda: WhisperTranscriber(config)


def sounddevice_source(sample_rate: int, device: Optional[int]) -> AudioSource:
    """Microphone source for the given device index (``None`` = system default)."""
    return SoundDeviceSource(sample_rate, device)


def open_in_desktop(path: Path) -> None:
    """Open a file or folder with the system's default application."""
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.absolute())))


def sherpa_diarizer_factory(num_speakers: Optional[int]) -> DiarizerFactory:
    """Factory creating a real sherpa-onnx diarizer."""
    return lambda: SherpaDiarizer(num_speakers)


@dataclass(frozen=True)
class Services:
    """Everything the GUI needs from the outside world."""

    detect_hardware: Callable[[], HardwareInfo] = detect_hardware
    make_factory: Callable[[EngineConfig], TranscriberFactory] = whisper_factory
    list_devices: Callable[[], List[InputDevice]] = list_input_devices
    make_source: Callable[[int, Optional[int]], AudioSource] = sounddevice_source
    open_path: Callable[[Path], None] = open_in_desktop
    make_diarizer: Callable[[Optional[int]], DiarizerFactory] = sherpa_diarizer_factory
    check_speakers: Callable[[], None] = require_speaker_support
