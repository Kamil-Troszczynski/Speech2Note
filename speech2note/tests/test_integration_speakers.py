"""Slow end-to-end tests with real models (tiny Whisper, sherpa-onnx diarization).

Synthetic harmonic tones are only partly treated as speech by the segmentation model
(a low-pitched "voice" is detected, a higher one often is not), so these tests check
that the real pipelines run and return well-formed results rather than exact speakers.
"""

from __future__ import annotations

import numpy as np
import pytest

from speech2note import cli
from speech2note.config import EngineConfig
from speech2note.engine import TranscribeOptions, WhisperTranscriber

pytestmark = [pytest.mark.slow, pytest.mark.timeout(900)]
RATE = 16000


def _voice(f0: float, seconds: float) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    envelope = 0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)  # syllable-like modulation
    harmonics = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 15))
    return (0.1 * envelope * harmonics).astype(np.float32)


def _two_voice_audio() -> np.ndarray:
    gap = np.zeros(RATE // 2, dtype=np.float32)
    return np.concatenate([_voice(110, 3), gap, _voice(240, 3), gap, _voice(110, 3)])


def test_real_diarizer_returns_well_formed_turns():
    pytest.importorskip("sherpa_onnx")
    from speech2note.diarization import SherpaDiarizer

    audio = _two_voice_audio()

    turns = SherpaDiarizer().diarize(audio)

    assert all(0 <= t.start < t.end <= len(audio) / RATE + 0.5 for t in turns)
    assert [t.start for t in turns] == sorted(t.start for t in turns)


def test_real_multilingual_transcription_runs(audio_factory):
    path = audio_factory.audio("mixed.wav", samples=_two_voice_audio())
    transcriber = WhisperTranscriber(EngineConfig(model_size="tiny", device="cpu"))

    result = transcriber.transcribe(path, TranscribeOptions(multilingual=True, word_timestamps=True))

    assert result.language
    assert all(s.language for s in result.segments)


def test_cli_speakers_and_multilingual_end_to_end(audio_factory, tmp_path):
    pytest.importorskip("sherpa_onnx")
    audio_factory.audio("talk.wav", samples=_two_voice_audio())
    out_dir = tmp_path / "notes"

    code = cli.main(["transcribe", str(audio_factory.directory / "talk.wav"), "--model", "tiny",
                     "--device", "cpu", "--speakers", "--multilingual", "-o", str(out_dir)])

    assert code == 0
    assert (out_dir / "talk.md").read_text(encoding="utf-8").startswith("# Transcript: talk.wav")
