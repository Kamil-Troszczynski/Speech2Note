"""Live mode without a microphone: chunking, sessions and the sounddevice wrapper (live.py)."""

from __future__ import annotations

import sys
import threading
import types
from pathlib import Path
from typing import List, Optional

import numpy as np
import pytest

from speech2note.chunking import ChunkSegmenter, EnergyVad
from speech2note.config import LiveConfig
from speech2note.exceptions import AudioDeviceError, DependencyMissingError, TranscriptionError
from speech2note.live import LiveSession
from speech2note.microphone import SoundDeviceSource
from speech2note.transcript import Segment

RATE = 1000  # 1 sample == 1 ms, so block/second arithmetic in the tests is exact
BLOCK = 100  # 100 ms blocks, matching the real BLOCK_MS
SILENCE = np.zeros(BLOCK, dtype=np.float32)
SPEECH = np.full(BLOCK, 0.5, dtype=np.float32)


class ThresholdVad:
    def is_speech(self, block: np.ndarray) -> bool:
        return bool(block.mean() > 0)


def _segmenter(max_chunk_seconds: float = 30.0, min_speech_ms: int = 200) -> ChunkSegmenter:
    return ChunkSegmenter(
        ThresholdVad(), RATE, max_chunk_seconds, silence_ms=700, min_speech_ms=min_speech_ms,
        preroll_ms=200,
    )


def _feed_all(segmenter: ChunkSegmenter, blocks: List[np.ndarray]):
    chunks = [segmenter.feed(block) for block in blocks]
    return [c for c in chunks if c is not None]




def test_speech_followed_by_silence_yields_one_chunk_with_preroll_offset():
    blocks = [SILENCE] * 5 + [SPEECH] * 3 + [SILENCE] * 7

    chunks = _feed_all(_segmenter(), blocks)

    assert len(chunks) == 1
    # 200 ms of pre-roll (two silent blocks) precede the speech, which starts at 0.5 s.
    assert chunks[0].start_seconds == pytest.approx(0.3)
    assert chunks[0].audio.size == 200 + 300 + 700


def test_chunk_is_emitted_exactly_when_silence_reaches_threshold():
    blocks = [SPEECH] * 2 + [SILENCE] * 7
    segmenter = _segmenter()

    results = [segmenter.feed(block) for block in blocks]

    assert all(r is None for r in results[:-1])
    assert results[-1] is not None


def test_continuous_speech_longer_than_max_is_force_cut():
    blocks = [SPEECH] * 35  # 3.5 s of uninterrupted speech
    segmenter = _segmenter(max_chunk_seconds=1.0)

    chunks = _feed_all(segmenter, blocks)
    tail = segmenter.flush()
    if tail is not None:
        chunks.append(tail)

    assert all(c.audio.size <= RATE for c in chunks)
    assert [c.start_seconds for c in chunks] == pytest.approx([0.0, 1.0, 2.0, 3.0])
    assert sum(c.audio.size for c in chunks) == 35 * BLOCK


def test_ten_minutes_of_silence_produce_no_chunk_and_bounded_buffer():
    segmenter = _segmenter()

    for _ in range(6000):  # 10 minutes of 100 ms blocks
        assert segmenter.feed(SILENCE) is None

    assert segmenter.flush() is None
    assert segmenter._preroll_samples <= 200
    assert sum(block.size for block in segmenter._preroll) <= 200
    assert segmenter._blocks == []


def test_blip_below_min_speech_is_discarded():
    blocks = [SPEECH] + [SILENCE] * 7  # 100 ms of speech, min is 200 ms

    assert _feed_all(_segmenter(), blocks) == []


def test_flush_returns_pending_partial_chunk():
    segmenter = _segmenter()
    for block in [SPEECH] * 5:
        assert segmenter.feed(block) is None

    chunk = segmenter.flush()

    assert chunk is not None
    assert chunk.start_seconds == pytest.approx(0.0)
    assert chunk.audio.size == 500
    assert segmenter.flush() is None  # nothing left after flushing


def test_flush_with_nothing_returns_none():
    assert _segmenter().flush() is None


def test_chunks_from_separate_bursts_have_increasing_start_times():
    blocks = ([SPEECH] * 3 + [SILENCE] * 8) * 3

    chunks = _feed_all(_segmenter(), blocks)

    starts = [c.start_seconds for c in chunks]
    assert len(starts) == 3
    assert starts == sorted(starts) and len(set(starts)) == 3



def test_energy_vad_rejects_silence_and_accepts_loud_sine():
    vad = EnergyVad()
    t = np.arange(1600) / 16000
    loud = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)

    assert vad.is_speech(np.zeros(1600, dtype=np.float32)) is False
    assert vad.is_speech(loud) is True


@pytest.mark.parametrize("amplitude, expected", [(0.001, False), (0.05, True)])
def test_energy_vad_threshold_boundary(amplitude, expected):
    t = np.arange(1600) / 16000
    block = (amplitude * np.sin(2 * np.pi * 440 * t)).astype(np.float32)

    assert EnergyVad().is_speech(block) is expected



class ScriptedSource:
    def __init__(self, blocks: List[np.ndarray], interrupt: bool = False,
                 start_error: Optional[BaseException] = None) -> None:
        self._blocks = blocks
        self._interrupt = interrupt
        self._start_error = start_error
        self.started = False
        self.stopped = False

    def start(self) -> None:
        if self._start_error is not None:
            raise self._start_error
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def blocks(self):
        for block in self._blocks:
            yield block
        if self._interrupt:
            raise KeyboardInterrupt


def _config(tmp_path: Path, queue_maxsize: int = 8) -> LiveConfig:
    return LiveConfig(output=tmp_path / "live.md", max_chunk_seconds=30, silence_ms=700,
                      min_speech_ms=200, sample_rate=RATE, queue_maxsize=queue_maxsize)


def _live_worker_alive() -> bool:
    return any(t.name == "live-worker" and t.is_alive() for t in threading.enumerate())


@pytest.mark.timeout(30)
def test_ctrl_c_mid_stream_flushes_pending_chunk_and_reraises(tmp_path, fake_factory):
    factory = fake_factory(segments=[Segment(1.5, 2.0, "Ahoj")])
    source = ScriptedSource([SILENCE] * 4 + [SPEECH] * 3, interrupt=True)
    lines: List[str] = []
    session = LiveSession(_config(tmp_path), factory, "tiny", "pl", source=source,
                          vad=ThresholdVad(), emit=lines.append)

    with pytest.raises(KeyboardInterrupt):
        session.run()

    text = (tmp_path / "live.md").read_text(encoding="utf-8")
    assert "# Live transcript" in text
    # Chunk starts at 0.2 s (pre-roll), so the segment at 1.5 s appears at 1.7 s: 00:00:01.
    assert "**[00:00:01]** Ahoj" in text
    assert factory.instances[0].thread_names == ["live-worker"]
    assert source.stopped
    assert not _live_worker_alive()


@pytest.mark.timeout(30)
def test_source_ending_normally_writes_all_chunks_and_closes_file(tmp_path, fake_factory):
    blocks = [SPEECH] * 3 + [SILENCE] * 8 + [SPEECH] * 3 + [SILENCE] * 8
    source = ScriptedSource(blocks)
    session = LiveSession(_config(tmp_path), fake_factory(segments=[Segment(0.0, 0.5, "Raz")]),
                          "tiny", source=source, vad=ThresholdVad(), emit=lambda _: None)

    session.run()

    text = (tmp_path / "live.md").read_text(encoding="utf-8")
    assert text.count("Raz") == 2
    assert "**[00:00:00]** Raz" in text
    # Second burst starts after 1.0 s of session time, minus the 100 ms of pre-roll.
    assert "**[00:00:01]** Raz" in text
    assert source.stopped and not _live_worker_alive()


@pytest.mark.timeout(30)
def test_model_load_failure_propagates_from_run_without_hanging(tmp_path):
    def broken_factory():
        raise RuntimeError("model load failed")

    source = ScriptedSource([SPEECH] * 5)
    session = LiveSession(_config(tmp_path), broken_factory, "tiny", source=source,
                          vad=ThresholdVad(), emit=lambda _: None)

    with pytest.raises(RuntimeError, match="model load failed"):
        session.run()
    assert not _live_worker_alive()


@pytest.mark.timeout(30)
def test_audio_device_error_on_start_still_closes_output(tmp_path, fake_factory):
    source = ScriptedSource([], start_error=AudioDeviceError("no microphone"))
    session = LiveSession(_config(tmp_path), fake_factory(), "tiny", source=source,
                          vad=ThresholdVad(), emit=lambda _: None)

    with pytest.raises(AudioDeviceError, match="no microphone"):
        session.run()

    assert (tmp_path / "live.md").read_text(encoding="utf-8").startswith("# Live transcript")
    assert not _live_worker_alive()


@pytest.mark.timeout(60)
def test_slow_transcriber_with_tiny_queue_loses_no_chunks(tmp_path, fake_factory):
    bursts = ([SPEECH] * 3 + [SILENCE] * 8) * 4
    session = LiveSession(_config(tmp_path, queue_maxsize=1),
                          fake_factory(segments=[Segment(0.0, 0.5, "Kawałek")], delay=0.05),
                          "tiny", source=ScriptedSource(bursts), vad=ThresholdVad(),
                          emit=lambda _: None)

    session.run()

    assert (tmp_path / "live.md").read_text(encoding="utf-8").count("Kawałek") == 4




def test_missing_sounddevice_raises_dependency_error_with_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # `import sounddevice` now fails

    with pytest.raises(DependencyMissingError, match=r"speech2note\[live\]"):
        SoundDeviceSource(16000).start()


def test_portaudio_error_on_open_raises_audio_device_error(monkeypatch):
    class PortAudioError(Exception):
        pass

    class InputStream:
        def __init__(self, **kwargs):
            raise PortAudioError("Invalid input device")

    fake = types.ModuleType("sounddevice")
    fake.PortAudioError = PortAudioError
    fake.InputStream = InputStream
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    source = SoundDeviceSource(16000)

    with pytest.raises(AudioDeviceError, match="microphone"):
        source.start()
    source.stop()  # cleanup after a failed start must not raise


def test_blocks_stop_once_source_is_stopped():
    source = SoundDeviceSource(16000)
    source.stop()

    assert list(source.blocks()) == []


class _DeadWorker:
    def is_alive(self) -> bool:
        return False


def test_full_queue_with_dead_worker_raises_instead_of_blocking_forever(tmp_path, fake_factory):
    config = LiveConfig(output=tmp_path / "live.md", queue_maxsize=1)
    session = LiveSession(config, fake_factory(), "fake", source=ScriptedSource([]))
    session._worker = _DeadWorker()
    session._chunks.put(None)  # fill the bounded queue

    with pytest.raises(TranscriptionError):
        session._submit_blocking(None)


class _FailingSounddeviceImport:
    """Meta-path finder making ``import sounddevice`` fail like it does without a sound server."""

    class PortAudioError(Exception):
        pass

    def find_spec(self, name, path=None, target=None):
        if name == "sounddevice":
            raise self.PortAudioError("Error initializing PortAudio: PulseAudio_Initialize: Can't connect to server")
        return None


@pytest.fixture
def no_sound_server(monkeypatch):
    monkeypatch.delitem(sys.modules, "sounddevice", raising=False)
    monkeypatch.setattr(sys, "meta_path", [_FailingSounddeviceImport(), *sys.meta_path])


def test_portaudio_init_failure_on_import_lists_no_devices_with_audio_device_error(no_sound_server):
    from speech2note.devices import list_input_devices

    with pytest.raises(AudioDeviceError, match="Can't connect to server"):
        list_input_devices()


def test_portaudio_init_failure_on_import_is_audio_device_error_when_starting(no_sound_server):
    with pytest.raises(AudioDeviceError):
        SoundDeviceSource(16000).start()
