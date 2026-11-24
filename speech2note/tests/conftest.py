"""Shared fixtures: a fake transcriber (no model download) and audio file generators."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Set, Union

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SPEECH2NOTE_NO_ANIMATIONS", "1")  # instant transitions keep GUI tests deterministic

import av
import numpy as np
import pytest

from speech2note.engine import Segment, TranscribeOptions, TranscriptionResult

SAMPLE_RATE = 16000
_OPUS_RATE = 48000  # libopus only accepts 8/12/16/24/48 kHz; 48 kHz is the safe choice
_AUDIO_CODECS = {
    ".wav": "pcm_s16le",
    ".flac": "flac",
    ".ogg": "libopus",
    ".mp3": "libmp3lame",
    ".mp4": "aac",
}


@pytest.fixture(autouse=True)
def _no_bundled_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never pick up a models directory from the developer's environment."""
    monkeypatch.delenv("SPEECH2NOTE_MODELS_DIR", raising=False)


class FakeTranscriber:
    def __init__(self, segments: Optional[Sequence[Segment]] = None, language: str = "pl", duration: float = 1.0, 
                 delay: float = 0.0, fail_for: Optional[Set[str]] = None) -> None:
        self.segments = list(segments) if segments is not None else [Segment(3.0, 5.0, "Test.")]
        self.language = language
        self.duration = duration
        self.delay = delay
        self.fail_for = fail_for or set()
        self.calls: List[Union[Path, np.ndarray]] = []
        self.options: List[Optional[TranscribeOptions]] = []
        self.thread_names: List[str] = []

    def transcribe(self, audio: Union[Path, np.ndarray], options: Optional[TranscribeOptions] = None) -> TranscriptionResult:
        self.calls.append(audio)
        self.options.append(options)
        self.thread_names.append(threading.current_thread().name)
        time.sleep(self.delay)
        if isinstance(audio, Path) and audio.name in self.fail_for:
            raise RuntimeError(f"fake failure for {audio.name}")
        return TranscriptionResult(self.segments, self.language, self.duration, "cpu", "int8")


class FakeFactory:
    def __init__(self, **transcriber_kwargs: object) -> None:
        self._kwargs = transcriber_kwargs
        self._lock = threading.Lock()
        self.instances: List[FakeTranscriber] = []

    def __call__(self) -> FakeTranscriber:
        transcriber = FakeTranscriber(**self._kwargs)
        with self._lock:
            self.instances.append(transcriber)
        return transcriber


@pytest.fixture
def fake_factory() -> Callable[..., FakeFactory]:
    return FakeFactory


class AudioFactory:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @staticmethod
    def sine(seconds: float = 1.0, rate: int = SAMPLE_RATE, freq: float = 440.0) -> np.ndarray:
        t = np.arange(int(seconds * rate)) / rate
        return (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)

    @staticmethod
    def silence(seconds: float = 1.0, rate: int = SAMPLE_RATE) -> np.ndarray:
        return np.zeros(int(seconds * rate), dtype=np.float32)

    def audio(self, name: str, samples: Optional[np.ndarray] = None, rate: int = SAMPLE_RATE, channels: int = 1) -> Path:
        path = self.directory / name
        data = self.sine(rate=rate) if samples is None else samples
        pcm = (np.clip(data, -1.0, 1.0) * 32767).astype(np.int16)
        interleaved = np.repeat(pcm[:, None], channels, axis=1).reshape(1, -1)
        layout = "mono" if channels == 1 else "stereo"
        codec = _AUDIO_CODECS[path.suffix.lower()]
        stream_rate = _OPUS_RATE if codec == "libopus" else rate
        with av.open(str(path), "w") as container:
            stream = container.add_stream(codec, rate=stream_rate)
            stream.codec_context.layout = layout
            frame = av.AudioFrame.from_ndarray(interleaved, format="s16", layout=layout)
            frame.sample_rate = rate

            resampler = av.AudioResampler(
                format=stream.codec_context.format.name,
                layout=layout,
                rate=stream_rate,
                frame_size=stream.codec_context.frame_size or None,
            )
            for chunk in [*resampler.resample(frame), *resampler.resample(None)]:
                for packet in stream.encode(chunk):
                    container.mux(packet)
            for packet in stream.encode(None):
                container.mux(packet)
        return path

    def video_without_audio(self, name: str = "silent_video.mp4", frames: int = 10) -> Path:
        path = self.directory / name
        with av.open(str(path), "w") as container:
            stream = container.add_stream("mpeg4", rate=10)
            stream.width, stream.height, stream.pix_fmt = 64, 64, "yuv420p"
            image = np.zeros((64, 64, 3), dtype=np.uint8)
            for _ in range(frames):
                frame = av.VideoFrame.from_ndarray(image, format="rgb24").reformat(format="yuv420p")
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode(None):
                container.mux(packet)
        return path

    def empty_file(self, name: str = "empty.wav") -> Path:
        path = self.directory / name
        path.write_bytes(b"")
        return path

    def corrupt_file(self, name: str = "corrupt.wav") -> Path:
        path = self.directory / name
        path.write_bytes(b"this is definitely not audio" * 20)
        return path


@pytest.fixture
def audio_factory(tmp_path: Path) -> AudioFactory:
    """Audio generator writing into a fresh temporary directory."""
    directory = tmp_path / "media"
    directory.mkdir()
    return AudioFactory(directory)
