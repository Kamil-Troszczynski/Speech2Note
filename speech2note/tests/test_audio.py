"""Edge cases for input discovery, probing and decoding (audio.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from speech2note.audio import WHISPER_SAMPLE_RATE, load_audio, probe
from speech2note.exceptions import InputError, InvalidAudioError, NoAudioStreamError
from speech2note.inputs import discover_inputs

FORMATS = ["wav", "flac", "ogg", "mp3", "mp4"]
ONE_SECOND = WHISPER_SAMPLE_RATE



@pytest.mark.parametrize("ext", FORMATS)
@pytest.mark.parametrize("rate", [8000, 22050, 44100, 48000])
@pytest.mark.parametrize("channels", [1, 2])
def test_format_decodes_to_mono_16k_float32(audio_factory, ext, rate, channels):
    path = audio_factory.audio(f"clip_{rate}_{channels}.{ext}", rate=rate, channels=channels)

    info = probe(path)
    samples = load_audio(path)

    assert info.audio_streams == 1
    assert samples.dtype == np.float32
    assert samples.ndim == 1
    # AAC priming adds ~1024 encoder-delay frames, which is ~13% of a 1 s clip at 8 kHz.
    tolerance = 0.15 if ext == "mp4" else 0.10
    assert samples.size == pytest.approx(ONE_SECOND, rel=tolerance)
    # Stereo input is a duplicated sine: the downmix must keep its amplitude (no summing).
    peak = float(np.max(np.abs(samples)))
    assert 0.1 < peak < 0.6


@pytest.mark.parametrize("ext", ["wav", "mp3"])
def test_wav_content_with_mp3_extension_still_decodes(audio_factory, ext):
    other = "mp3" if ext == "wav" else "wav"
    original = audio_factory.audio(f"content.{other}")
    disguised = original.with_suffix(f".{ext}")
    original.rename(disguised)

    assert probe(disguised).audio_streams == 1
    assert load_audio(disguised).size == pytest.approx(ONE_SECOND, rel=0.10)


@pytest.mark.parametrize("name", ["REC.WAV", "Mem.Mp3", "clip.FLAC"])
def test_uppercase_extension_is_discovered_in_directory(audio_factory, name):
    path = audio_factory.audio(name)

    assert discover_inputs([audio_factory.directory]) == [path]


def test_nonexistent_path_raises_input_error(tmp_path):
    missing = tmp_path / "nope.wav"

    with pytest.raises(InputError):
        discover_inputs([missing])
    with pytest.raises(InputError):
        probe(missing)


def test_no_inputs_at_all_raises_input_error():
    with pytest.raises(InputError):
        discover_inputs([])


def test_same_file_given_twice_is_deduplicated(audio_factory):
    path = audio_factory.audio("a.wav")

    assert discover_inputs([path, path]) == [path]


def test_same_file_via_different_relative_paths_is_deduplicated(audio_factory, monkeypatch):
    path = audio_factory.audio("a.wav")
    monkeypatch.chdir(path.parent)

    result = discover_inputs([Path("a.wav"), Path("./a.wav"), path])

    assert len(result) == 1


def test_file_listed_together_with_its_directory_is_not_duplicated(audio_factory):
    path = audio_factory.audio("a.wav")

    result = discover_inputs([audio_factory.directory, path])

    assert [p.resolve() for p in result] == [path.resolve()]


def _populate_mixed_directory(audio_factory) -> Path:
    root = audio_factory.directory
    audio_factory.audio("a.wav")
    audio_factory.audio("b.flac")
    (root / "notes.txt").write_text("nie audio", encoding="utf-8")
    (root / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0 jpeg-ish")
    audio_factory.audio(".hidden.wav")
    (root / ".hiddendir").mkdir()
    audio_factory.audio(".hiddendir/x.wav")
    (root / "sub").mkdir()
    audio_factory.audio("sub/e.flac")
    (root / "folder.wav").mkdir()  # a directory whose name looks like media
    return root


def test_directory_scan_includes_subfolders_but_skips_hidden(audio_factory):
    root = _populate_mixed_directory(audio_factory)

    found = discover_inputs([root])

    assert {p.relative_to(root).as_posix() for p in found} == {"a.wav", "b.flac", "sub/e.flac"}


def test_empty_directory_raises_input_error(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(InputError):
        discover_inputs([empty])


@pytest.mark.parametrize("content", [["notes.txt", "cover.jpg"], []])
def test_directory_without_media_raises_input_error(tmp_path, content):
    folder = tmp_path / "docs"
    folder.mkdir()
    for name in content:
        (folder / name).write_text("x", encoding="utf-8")

    with pytest.raises(InputError):
        discover_inputs([folder])


def test_directory_with_only_hidden_media_raises_input_error(audio_factory):
    audio_factory.audio(".secret.wav")

    with pytest.raises(InputError):
        discover_inputs([audio_factory.directory])


def test_polish_characters_and_spaces_in_filename(audio_factory):
    path = audio_factory.audio("żółć nagranie ąę.wav")

    assert discover_inputs([audio_factory.directory]) == [path]
    assert probe(path).audio_streams == 1
    assert load_audio(path).size == pytest.approx(ONE_SECOND, rel=0.10)



def test_empty_file_is_invalid_audio(audio_factory):
    path = audio_factory.empty_file("empty.mp3")

    with pytest.raises(InvalidAudioError, match="empty"):
        probe(path)
    with pytest.raises(InvalidAudioError):
        load_audio(path)


@pytest.mark.timeout(30)
def test_corrupt_file_raises_invalid_audio_without_hanging(audio_factory):
    path = audio_factory.corrupt_file("corrupt.wav")

    with pytest.raises(InvalidAudioError):
        probe(path)
    with pytest.raises(InvalidAudioError):
        load_audio(path)


@pytest.mark.timeout(30)
def test_text_renamed_to_mp3_is_invalid_audio(tmp_path):
    fake = tmp_path / "fake.mp3"
    fake.write_text("To jest zwykły tekst, nie nagranie. " * 40, encoding="utf-8")

    with pytest.raises(InvalidAudioError):
        probe(fake)
    with pytest.raises(InvalidAudioError):
        load_audio(fake)


@pytest.mark.timeout(30)
@pytest.mark.parametrize("ext", ["wav", "mp3"])
def test_truncated_file_decodes_partially_or_raises_invalid_audio(audio_factory, ext):
    full = audio_factory.audio(f"full.{ext}", samples=audio_factory.sine(seconds=3.0))
    cut = audio_factory.directory / f"cut.{ext}"
    cut.write_bytes(full.read_bytes()[: full.stat().st_size // 2])

    try:
        probe(cut)
        samples = load_audio(cut)
    except InvalidAudioError:
        return  # acceptable outcome: a clear error instead of a crash or a hang
    assert 0 <= samples.size <= 3 * WHISPER_SAMPLE_RATE * 1.05


def test_video_without_audio_raises_no_audio_stream(audio_factory):
    path = audio_factory.video_without_audio()

    with pytest.raises(NoAudioStreamError):
        probe(path)
    with pytest.raises(NoAudioStreamError):
        load_audio(path)



@pytest.mark.parametrize("ext", ["wav", "flac", "mp3"])
def test_silent_audio_decodes_to_zeros(audio_factory, ext):
    path = audio_factory.audio(f"silence.{ext}", samples=audio_factory.silence(1.0))

    samples = load_audio(path)

    assert samples.size == pytest.approx(ONE_SECOND, rel=0.10)
    assert float(np.max(np.abs(samples))) < 1e-3


@pytest.mark.parametrize("ext", ["wav", "flac"])
def test_very_short_audio_below_half_second(audio_factory, ext):
    path = audio_factory.audio(f"short.{ext}", samples=audio_factory.sine(seconds=0.2))

    samples = load_audio(path)

    assert samples.size == pytest.approx(0.2 * WHISPER_SAMPLE_RATE, rel=0.05)


@pytest.mark.parametrize("ext", ["ogg", "mp3"])
def test_very_short_lossy_audio_decodes_to_something_small(audio_factory, ext):
    # Lossy encoders add padding, so only bounds are checked here.
    path = audio_factory.audio(f"short.{ext}", samples=audio_factory.sine(seconds=0.2))

    samples = load_audio(path)

    assert 0 < samples.size < 0.5 * WHISPER_SAMPLE_RATE
