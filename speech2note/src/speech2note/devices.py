"""Audio input device discovery (requires the optional ``[live]`` extra)."""

from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType
from typing import List

from speech2note.exceptions import AudioDeviceError, DependencyMissingError

MISSING_PORTAUDIO_MESSAGE = (
    "Live mode requires the sounddevice package and the PortAudio library. "
    "Install: pip install speech2note[live] (Linux: sudo apt install libportaudio2)."
)


@dataclass(frozen=True)
class InputDevice:
    """A microphone-capable audio device."""

    index: int
    name: str
    is_default: bool = False


def import_sounddevice() -> ModuleType:
    """Import ``sounddevice`` lazily, raising ``DependencyMissingError`` if unavailable."""
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        raise DependencyMissingError(MISSING_PORTAUDIO_MESSAGE) from exc
    return sounddevice


def list_input_devices() -> List[InputDevice]:
    """Return all devices that can record, flagging the system default."""
    sd = import_sounddevice()
    try:
        devices = sd.query_devices()
        default_index = _default_input_index(sd)
    except (sd.PortAudioError, ValueError) as exc:
        raise AudioDeviceError(f"Cannot query audio devices ({exc}).") from exc
    return [
        InputDevice(index, str(device["name"]), index == default_index)
        for index, device in enumerate(devices)
        if device["max_input_channels"] > 0
    ]


def _default_input_index(sd: ModuleType) -> int:
    return int(sd.default.device[0])
