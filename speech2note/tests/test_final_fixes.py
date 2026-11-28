"""Integrity checks of model downloads, cache errors, whole-file detection and snapping details."""

from __future__ import annotations

import io

import numpy as np
import pytest

from speech2note import diarization_models
from speech2note import engine as engine_module
from speech2note.cache import download_atomic
from speech2note.config import EngineConfig
from speech2note.diarization import SpeakerTurn
from speech2note.engine import TranscribeOptions, WhisperTranscriber
from speech2note.exceptions import ModelDownloadError
from speech2note.speakers import assign_speakers
from speech2note.transcript import Segment, Word


class Response(io.BytesIO):
    def __init__(self, data: bytes, content_length=None) -> None:
        super().__init__(data)
        self.headers = {} if content_length is None else {"Content-Length": str(content_length)}

    def __enter__(self):
        return self


def test_size_mismatch_with_content_length_is_rejected_and_nothing_is_cached(tmp_path):
    target = tmp_path / "m.onnx"

    with pytest.raises(ModelDownloadError, match="Incomplete download"):
        download_atomic("http://x", target, lambda url, timeout: Response(b"abc", content_length=10))

    assert not target.exists() and not list(tmp_path.glob("*.part"))


def test_checksum_mismatch_is_rejected_and_a_matching_one_is_accepted(tmp_path):
    import hashlib

    good = hashlib.sha256(b"abc").hexdigest()
    target = tmp_path / "m.onnx"

    with pytest.raises(ModelDownloadError, match="Checksum"):
        download_atomic("http://x", target, lambda url, timeout: Response(b"abd"), sha256=good)
    assert not target.exists()

    download_atomic("http://x", target, lambda url, timeout: Response(b"abc", 3), sha256=good)
    assert target.read_bytes() == b"abc"


def test_truncated_cached_model_is_detected_and_downloaded_again(tmp_path, monkeypatch):
    import hashlib

    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(tmp_path))
    payload = b"E" * 2048
    monkeypatch.setattr(diarization_models, "MODEL_SHA256", {
        diarization_models.EMBEDDING_FILE: hashlib.sha256(payload).hexdigest(),
        diarization_models.SEGMENTATION_MODEL: hashlib.sha256(b"S").hexdigest()})
    models = tmp_path / "diarization"
    models.mkdir()
    (models / diarization_models.EMBEDDING_FILE).write_bytes(payload[:100])  # truncated
    (models / diarization_models.SEGMENTATION_MODEL).write_bytes(b"S")

    assert not diarization_models.diarization_models_cached()
    assert not diarization_models._is_intact(models / diarization_models.EMBEDDING_FILE)
    (models / diarization_models.EMBEDDING_FILE).write_bytes(payload)
    assert diarization_models.diarization_models_cached()


def test_cache_directory_errors_do_not_blame_the_network(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")

    with pytest.raises(ModelDownloadError) as caught:
        download_atomic("http://x", blocker / "sub" / "m.onnx", lambda url, timeout: Response(b"x"))

    assert "cache directory" in str(caught.value) and "internet" not in str(caught.value)


def test_whole_file_language_is_detected_once_for_a_silent_recording(monkeypatch):
    class Model:
        detections = 0

        def detect_language(self, audio):
            Model.detections += 1
            return "pl", 0.9, [("pl", 0.9)]

        def transcribe(self, audio, **kwargs):
            raise AssertionError("nothing to transcribe")

    transcriber = object.__new__(WhisperTranscriber)
    transcriber._config = EngineConfig(model_size="tiny")
    transcriber._model = Model()
    transcriber.device, transcriber.compute_type = "cpu", "int8"
    monkeypatch.setattr(engine_module, "silero_speech_spans", lambda audio: [])

    result = transcriber.transcribe(np.zeros(16000, np.float32), TranscribeOptions(multilingual=True))

    assert Model.detections == 1 and result.language == "pl" and result.segments == []


def _segment(texts):
    words = tuple(Word(f" {t}", i * 0.3, (i + 1) * 0.3) for i, t in enumerate(texts))
    return Segment(0, len(texts) * 0.3, " ".join(texts), words=words)


def test_closing_bracket_after_a_sentence_end_counts_and_polish_abbreviations_do_not():
    bracket = _segment(["done", "(ok!)", "then", "next", "part", "starts", "here"])
    polish = _segment(["pytał", "np.", "Kowalskiego", "o", "to", "wczoraj", "wieczorem"])
    turns_at_4 = [SpeakerTurn(0, 1.2, 0), SpeakerTurn(1.2, 99, 1)]   # raw change before word index 4
    turns_at_3 = [SpeakerTurn(0, 0.9, 0), SpeakerTurn(0.9, 99, 1)]   # raw change before word index 3

    assert [s.text for s in assign_speakers([bracket], turns_at_4)] == ["done (ok!)", "then next part starts here"]
    assert [s.text for s in assign_speakers([polish], turns_at_3)] == ["pytał np. Kowalskiego", "o to wczoraj wieczorem"]
