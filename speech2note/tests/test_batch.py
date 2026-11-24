"""Parallel batch transcription (batch.py) using fake transcribers and real generated files."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from speech2note.audio import discover_inputs
from speech2note.batch import BatchTranscriber
from speech2note.config import BatchConfig
from speech2note.engine import Segment


def _run(factory, files, output_dir: Path, workers: int, **kwargs):
    config = BatchConfig(list(files), output_dir, workers)
    runner = BatchTranscriber(factory, config, workers=workers, model_name="fake", **kwargs)
    return runner.run(list(files))


@pytest.fixture
def six_files(audio_factory):
    return [audio_factory.audio(f"file{i}.wav") for i in range(6)]



def test_model_is_loaded_once_per_worker_thread_not_per_file(six_files, fake_factory, tmp_path):
    factory = fake_factory()

    report = _run(factory, six_files, tmp_path / "out", workers=2)

    assert len(report.successes) == 6
    assert 1 <= len(factory.instances) <= 2
    for transcriber in factory.instances:
        assert len(set(transcriber.thread_names)) == 1, "a transcriber must stay on one thread"
    assert sum(len(t.calls) for t in factory.instances) == 6


def test_each_worker_thread_gets_its_own_transcriber(six_files, fake_factory, tmp_path):
    factory = fake_factory(delay=0.05)

    _run(factory, six_files, tmp_path / "out", workers=3)

    owners = [t.thread_names[0] for t in factory.instances]
    assert len(owners) == len(set(owners)) == len(factory.instances)




@pytest.mark.timeout(30)
def test_files_are_transcribed_in_parallel(audio_factory, fake_factory, tmp_path):
    files = [audio_factory.audio(f"p{i}.wav") for i in range(4)]
    factory = fake_factory(delay=0.3)

    started = time.monotonic()
    report = _run(factory, files, tmp_path / "out", workers=4)
    elapsed = time.monotonic() - started

    assert len(report.successes) == 4
    assert elapsed < 1.2, f"4 x 0.3 s run serially would take >=1.2 s, took {elapsed:.2f} s"
    assert len({name for t in factory.instances for name in t.thread_names}) == 4


def test_workers_greater_than_files_still_works(audio_factory, fake_factory, tmp_path):
    files = [audio_factory.audio("only.wav"), audio_factory.audio("two.flac")]

    report = _run(fake_factory(), files, tmp_path / "out", workers=8)

    assert len(report.successes) == 2


def test_single_worker_processes_sequentially(six_files, fake_factory, tmp_path):
    factory = fake_factory()

    report = _run(factory, six_files, tmp_path / "out", workers=1)

    assert len(report.successes) == 6
    assert len(factory.instances) == 1
    assert len(set(factory.instances[0].thread_names)) == 1




def test_one_failing_file_does_not_stop_others_and_order_is_kept(six_files, fake_factory, tmp_path):
    factory = fake_factory(fail_for={"file2.wav"})

    report = _run(factory, six_files, tmp_path / "out", workers=3)

    assert [r.path for r in report.results] == six_files
    assert [r.path.name for r in report.failures] == ["file2.wav"]
    assert len(report.successes) == 5
    assert "fake failure for file2.wav" in report.failures[0].error
    assert report.failures[0].output_path is None


def test_factory_failure_marks_files_failed_without_crashing(six_files, tmp_path):
    def broken_factory():
        raise RuntimeError("model load failed")

    report = _run(broken_factory, six_files, tmp_path / "out", workers=2)

    assert len(report.failures) == 6
    assert all("model load failed" in r.error for r in report.failures)


@pytest.mark.timeout(30)
def test_corrupt_and_empty_inputs_fail_individually(audio_factory, fake_factory, tmp_path):
    good = audio_factory.audio("good.wav")
    empty = audio_factory.empty_file("empty.wav")
    corrupt = audio_factory.corrupt_file("corrupt.wav")
    video = audio_factory.video_without_audio("silent.mp4")
    files = [good, empty, corrupt, video]

    report = _run(fake_factory(), files, tmp_path / "out", workers=2)

    assert [r.path.name for r in report.successes] == ["good.wav"]
    errors = {r.path.name: r.error for r in report.failures}
    assert "empty" in errors["empty.wav"]
    assert "silent.mp4" in errors and "no audio stream" in errors["silent.mp4"]
    assert set(errors) == {"empty.wav", "corrupt.wav", "silent.mp4"}


@pytest.mark.timeout(30)
def test_keyboard_interrupt_inside_transcription_propagates_promptly(six_files, tmp_path):
    class InterruptingTranscriber:
        def transcribe(self, audio, options=None):
            raise KeyboardInterrupt

    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        _run(InterruptingTranscriber, six_files, tmp_path / "out", workers=2)

    assert time.monotonic() - started < 10



def test_output_files_have_expected_names_and_content(audio_factory, fake_factory, tmp_path):
    wav = audio_factory.audio("spotkanie.wav")
    flac = audio_factory.audio("wykład.flac")
    factory = fake_factory(segments=[Segment(0.0, 1.5, "Dzień *dobry*."), Segment(65.0, 66.0, "Do widzenia.")])
    out = tmp_path / "notes"

    report = _run(factory, [wav, flac], out, workers=2)

    assert sorted(p.name for p in out.iterdir()) == ["spotkanie.md", "wykład.md"]
    content = (out / "spotkanie.md").read_text(encoding="utf-8")
    assert content.startswith("# Transcript: spotkanie.wav")
    assert "**[00:00:00]** Dzień \\*dobry\\*." in content
    assert "**[00:01:05]** Do widzenia." in content
    assert all(r.output_path is not None and r.output_path.exists() for r in report.successes)


def test_same_stem_in_two_directories_produces_two_outputs(audio_factory, fake_factory, tmp_path):
    (audio_factory.directory / "a").mkdir()
    (audio_factory.directory / "b").mkdir()
    first = audio_factory.audio("a/x.wav")
    second = audio_factory.audio("b/x.wav")
    out = tmp_path / "notes"

    report = _run(fake_factory(), [first, second], out, workers=2)

    assert sorted(p.name for p in out.iterdir()) == ["x.md", "x_1.md"]
    assert len(report.successes) == 2


def test_existing_output_is_kept_unless_overwrite(audio_factory, fake_factory, tmp_path):
    wav = audio_factory.audio("stare.wav")
    out = tmp_path / "notes"
    out.mkdir()
    (out / "stare.md").write_text("STARA", encoding="utf-8")

    _run(fake_factory(), [wav], out, workers=1)

    assert (out / "stare.md").read_text(encoding="utf-8") == "STARA"
    assert (out / "stare_1.md").exists()


def test_discovered_inputs_drive_a_real_batch(audio_factory, fake_factory, tmp_path):
    audio_factory.audio("one.wav")
    audio_factory.audio("two.mp3")
    audio_factory.audio("three.mp4")
    files = discover_inputs([audio_factory.directory])

    report = _run(fake_factory(), files, tmp_path / "out", workers=2)

    assert len(report.successes) == 3
    assert len(list((tmp_path / "out").glob("*.md"))) == 3


def test_no_temp_files_left_behind_by_batch(six_files, fake_factory, tmp_path):
    out = tmp_path / "notes"

    _run(fake_factory(fail_for={"file0.wav"}), six_files, out, workers=3)

    assert list(out.glob("*.tmp")) == []
    assert threading.active_count() >= 1
