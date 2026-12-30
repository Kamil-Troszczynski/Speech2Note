"""Command-line behaviour: exit codes, messages and end-to-end runs (cli.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, List

import pytest

from speech2note import cli
from speech2note.exceptions import Speech2NoteError
from speech2note.hardware import HardwareInfo
from speech2note.transcript import Segment, TranscriptionResult

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_INTERRUPTED = 0, 1, 2, 130


class FakeWhisper:
    instances: List["FakeWhisper"] = []

    def __init__(self, config: Any) -> None:
        self.config = config
        FakeWhisper.instances.append(self)

    def transcribe(self, audio: Any, options: Any = None) -> TranscriptionResult:
        return TranscriptionResult([Segment(0.0, 1.5, "Dzień dobry.")], "pl", 1.0,
                                   self.config.device, self.config.compute_type)


@pytest.fixture
def fake_whisper(monkeypatch):
    FakeWhisper.instances = []
    monkeypatch.setattr(cli, "WhisperTranscriber", FakeWhisper)
    return FakeWhisper


@pytest.fixture
def cpu_machine(monkeypatch):
    monkeypatch.setattr(cli, "detect_hardware", lambda: HardwareInfo(cpu_cores=4, ram_available_mb=16000))


@pytest.fixture
def media_dir(audio_factory) -> Path:
    audio_factory.audio("a.wav")
    audio_factory.audio("b.flac")
    audio_factory.audio("c.mp3")
    audio_factory.video_without_audio("silent.mp4")
    return audio_factory.directory



@pytest.mark.parametrize("argv", [["--help"], ["transcribe", "--help"], ["live", "--help"]])
def test_help_exits_zero(argv, capsys):
    assert cli.main(argv) == EXIT_OK
    assert "usage" in capsys.readouterr().out.lower()


def test_no_arguments_is_usage_error():
    assert cli.main([]) == EXIT_USAGE


def test_unknown_subcommand_is_usage_error():
    assert cli.main(["transkrybuj"]) == EXIT_USAGE


def test_info_prints_device_and_succeeds(cpu_machine, capsys):
    assert cli.main(["info"]) == EXIT_OK

    out = capsys.readouterr().out
    assert "Device" in out and "cpu" in out


def test_nonexistent_input_gives_clear_message_without_traceback(tmp_path, capsys):
    assert cli.main(["transcribe", str(tmp_path / "brak.wav")]) == EXIT_USAGE

    captured = capsys.readouterr()
    assert "Path does not exist" in captured.out
    assert "Traceback" not in captured.out + captured.err


@pytest.mark.parametrize(
    "extra",
    [["--language", "klingon"], ["--model", "huge"], ["--workers", "0"], ["--workers", "-2"],
     ["--device", "tpu"]],
)
def test_invalid_option_values_are_usage_errors(audio_factory, extra, cpu_machine, capsys):
    path = audio_factory.audio("ok.wav")

    assert cli.main(["transcribe", str(path), *extra]) == EXIT_USAGE
    assert "Traceback" not in capsys.readouterr().out



def test_mixed_directory_reports_ok_and_error_lines_and_exits_one(media_dir, tmp_path, fake_whisper, cpu_machine, capsys):
    out_dir = tmp_path / "notes"

    code = cli.main(["transcribe", str(media_dir), "-o", str(out_dir)])

    text = capsys.readouterr().out
    assert code == EXIT_FAILED
    assert "OK     a.wav" in text
    assert "FAILED silent.mp4" in text
    assert "Total: 3 OK, 1 failed." in text
    assert sorted(p.name for p in out_dir.iterdir()) == ["a.md", "b.md", "c.md"]


def test_all_files_ok_exits_zero(audio_factory, tmp_path, fake_whisper, cpu_machine):
    files = [audio_factory.audio("x.wav"), audio_factory.audio("y.ogg")]

    code = cli.main(["transcribe", *map(str, files), "-o", str(tmp_path / "notes")])

    assert code == EXIT_OK
    assert len(list((tmp_path / "notes").glob("*.md"))) == 2


def test_second_run_suffixes_outputs_unless_overwrite(audio_factory, tmp_path, fake_whisper, cpu_machine):
    wav = audio_factory.audio("spotkanie.wav")
    out_dir = tmp_path / "notes"
    args = ["transcribe", str(wav), "-o", str(out_dir)]

    assert cli.main(args) == EXIT_OK
    first = (out_dir / "spotkanie.md").read_text(encoding="utf-8")

    assert cli.main(args) == EXIT_OK
    assert (out_dir / "spotkanie_1.md").exists()
    assert (out_dir / "spotkanie.md").read_text(encoding="utf-8") == first

    assert cli.main([*args, "--overwrite"]) == EXIT_OK
    assert not (out_dir / "spotkanie_2.md").exists()
    assert sorted(p.name for p in out_dir.iterdir()) == ["spotkanie.md", "spotkanie_1.md"]


def test_device_cuda_without_gpu_still_runs_on_cpu(audio_factory, tmp_path, fake_whisper, cpu_machine, capsys):
    wav = audio_factory.audio("gpu.wav")

    code = cli.main(["transcribe", str(wav), "-o", str(tmp_path / "n"), "--device", "cuda"])

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert fake_whisper.instances[0].config.device == "cpu"
    assert "device: cpu" in captured.out
    # cli.main reconfigures logging (basicConfig force=True), so the warning is read from stderr.
    assert "cuda" in captured.err


def test_directories_are_scanned_with_subfolders(audio_factory, tmp_path, fake_whisper, cpu_machine):
    audio_factory.audio("top.wav")
    (audio_factory.directory / "sub").mkdir()
    audio_factory.audio("sub/inner.flac")
    out_dir = tmp_path / "notes"

    assert cli.main(["transcribe", str(audio_factory.directory), "-o", str(out_dir)]) == EXIT_OK
    assert (out_dir / "top.md").exists() and (out_dir / "inner.md").exists()


def test_recursive_flag_no_longer_exists():
    assert cli.main(["transcribe", "x.wav", "--recursive"]) == EXIT_USAGE



class FakeSession:
    captured: List[Any] = []
    behaviour: Any = None

    def __init__(self, config, factory, model_name, language=None, **_: Any) -> None:
        FakeSession.captured.append(config)

    def run(self) -> None:
        if FakeSession.behaviour is not None:
            FakeSession.behaviour()


@pytest.fixture
def fake_session(monkeypatch):
    FakeSession.captured = []
    FakeSession.behaviour = None
    monkeypatch.setattr(cli, "LiveSession", FakeSession)
    return FakeSession


def test_live_never_truncates_existing_output_without_overwrite(tmp_path, fake_session, cpu_machine):
    existing = tmp_path / "moje.md"
    existing.write_text("IMPORTANT NOTES", encoding="utf-8")

    assert cli.main(["live", "-o", str(existing), "--device", "cpu"]) == EXIT_OK

    config = fake_session.captured[0]
    assert config.output != existing
    assert config.output.name == "moje_1.md"
    assert existing.read_text(encoding="utf-8") == "IMPORTANT NOTES"


def test_live_overwrite_flag_reuses_existing_output(tmp_path, fake_session, cpu_machine):
    existing = tmp_path / "moje.md"
    existing.write_text("stare", encoding="utf-8")

    assert cli.main(["live", "-o", str(existing), "--overwrite"]) == EXIT_OK

    assert fake_session.captured[0].output == existing


def test_live_keyboard_interrupt_from_session_exits_130(tmp_path, fake_session, cpu_machine, capsys):
    def ctrl_c():
        raise KeyboardInterrupt

    fake_session.behaviour = ctrl_c

    assert cli.main(["live", "-o", str(tmp_path / "live.md")]) == EXIT_INTERRUPTED
    assert "Transcript saved" in capsys.readouterr().out


def test_live_device_cuda_without_gpu_runs_on_cpu(tmp_path, fake_session, cpu_machine, monkeypatch):
    captured_engine = []
    monkeypatch.setattr(cli, "_factory", lambda config: captured_engine.append(config) or (lambda: None))

    assert cli.main(["live", "-o", str(tmp_path / "live.md"), "--device", "cuda"]) == EXIT_OK

    assert captured_engine[0].device == "cpu"


def test_live_with_unusable_output_name_does_not_crash(tmp_path, fake_session, cpu_machine):
    too_long = tmp_path / ("ż" * 200 + ".md")  # 400 bytes of name: the filesystem rejects it

    try:
        code = cli.main(["live", "-o", str(too_long)])
    except OSError as exc:  # pragma: no cover - the bug under test
        pytest.fail(f"live mode let an OSError escape instead of reporting it: {exc}")
    assert code in (EXIT_OK, EXIT_FAILED, EXIT_USAGE)


def test_speech2note_errors_from_handlers_map_to_exit_codes(monkeypatch, capsys):
    def failing(args):
        raise Speech2NoteError("something went wrong")

    monkeypatch.setitem(cli._HANDLERS, "info", failing)

    assert cli.main(["info"]) == EXIT_FAILED
    assert "something went wrong" in capsys.readouterr().out


def test_json_report_is_the_only_output_and_lists_every_file(media_dir, tmp_path, fake_whisper, cpu_machine, capsys):
    code = cli.main(["transcribe", str(media_dir), "-o", str(tmp_path / "out"), "--json"])

    files = {Path(f["input"]).name: f for f in json.loads(capsys.readouterr().out)["files"]}
    assert code == EXIT_FAILED
    assert Path(files["a.wav"]["output"]).is_file() and files["a.wav"]["error"] is None
    assert files["silent.mp4"]["output"] is None and files["silent.mp4"]["error"]


def test_json_usage_error_is_json(tmp_path, capsys):
    assert cli.main(["transcribe", str(tmp_path / "missing.wav"), "--json"]) == EXIT_USAGE

    assert "Path does not exist" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("command, model", [
    (["transcribe", "a.wav"], "turbo"),
    (["transcribe", "a.wav", "--languages", "en,pl"], "small"),
    (["transcribe", "a.wav", "--multilingual"], "small"),
    (["transcribe", "a.wav", "--multilingual", "--model", "medium"], "medium"),
    (["live"], "small"),
])
def test_default_model_depends_on_the_kind_of_run(command, model):
    assert cli._engine_config(cli.build_parser().parse_args(command)).model_size == model
