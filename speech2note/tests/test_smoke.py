"""Minimal smoke tests: imports, CLI entry points and a fake-engine batch run."""

from __future__ import annotations

import pytest

from speech2note.audio import discover_inputs
from speech2note.batch import BatchTranscriber
from speech2note.cli import main
from speech2note.config import BatchConfig


def test_package_imports() -> None:
    import speech2note.live  # noqa: F401  (must not require sounddevice)

    assert speech2note.__version__


def test_info_returns_zero(capsys: pytest.CaptureFixture) -> None:
    assert main(["info"]) == 0
    assert "CPU cores" in capsys.readouterr().out


def test_help_returns_zero(capsys: pytest.CaptureFixture) -> None:
    assert main(["--help"]) == 0
    assert "transcribe" in capsys.readouterr().out


def test_invalid_language_is_usage_error() -> None:
    assert main(["transcribe", "x.wav", "--language", "zz"]) == 2


def test_batch_with_fake_transcriber(audio_factory, fake_factory, tmp_path) -> None:
    files = [audio_factory.audio("a.wav"), audio_factory.audio("b.flac")]
    config = BatchConfig(files, tmp_path / "out")
    factory = fake_factory()
    report = BatchTranscriber(factory, config, workers=2, model_name="fake").run(
        discover_inputs(files)
    )
    assert len(report.successes) == 2 and not report.failures
    assert (tmp_path / "out" / "a.md").read_text(encoding="utf-8").startswith("# Transcript: a.wav")
