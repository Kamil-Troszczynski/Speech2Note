"""End-to-end tests with a real faster-whisper model. Slow: deselected by default (-m slow)."""

from __future__ import annotations

import pytest

from speech2note import cli
from speech2note.config import EngineConfig
from speech2note.engine import WhisperTranscriber
from speech2note.transcript import TranscriptionResult

pytestmark = [pytest.mark.slow, pytest.mark.timeout(600)]


def test_whisper_transcriber_on_two_second_sine(audio_factory):
    path = audio_factory.audio("sine2s.wav", samples=audio_factory.sine(seconds=2.0))
    transcriber = WhisperTranscriber(EngineConfig(model_size="tiny", device="cpu"))

    result = transcriber.transcribe(path)

    assert isinstance(result, TranscriptionResult)
    assert result.duration == pytest.approx(2.0, abs=0.1)
    assert result.device == "cpu"
    assert all(segment.text for segment in result.segments)


def test_batch_of_mixed_formats_through_real_cli(audio_factory, tmp_path):
    audio_factory.audio("one.wav", samples=audio_factory.sine(seconds=1.0))
    audio_factory.audio("two.flac", samples=audio_factory.sine(seconds=1.0))
    audio_factory.audio("three.mp4", samples=audio_factory.sine(seconds=1.0))
    out_dir = tmp_path / "notes"

    code = cli.main([
        "transcribe", str(audio_factory.directory), "-o", str(out_dir),
        "--model", "tiny", "--workers", "2",
    ])

    assert code == 0
    assert sorted(p.name for p in out_dir.glob("*.md")) == ["one.md", "three.md", "two.md"]
    assert all("# Transcript" in p.read_text(encoding="utf-8") for p in out_dir.glob("*.md"))
