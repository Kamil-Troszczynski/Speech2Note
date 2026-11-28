"""Model resolution: local cache first, download only when missing."""
from __future__ import annotations

from typing import List, Tuple

import pytest

from speech2note.whisper_models import resolve_model_path

faster_whisper_utils = pytest.importorskip("faster_whisper.utils")


def _fake_download(cached: bool, calls: List[Tuple[str, bool]]):
    def download_model(model: str, local_files_only: bool = False) -> str:
        calls.append((model, local_files_only))
        if local_files_only and not cached:
            raise FileNotFoundError("not in cache")
        return f"/cache/{model}"

    return download_model


def test_cached_model_is_used_without_network(monkeypatch):
    calls: List[Tuple[str, bool]] = []
    monkeypatch.setattr(faster_whisper_utils, "download_model", _fake_download(True, calls))
    assert resolve_model_path("small") == "/cache/small"
    assert calls == [("small", True)]


def test_missing_model_is_downloaded_once(monkeypatch):
    calls: List[Tuple[str, bool]] = []
    monkeypatch.setattr(faster_whisper_utils, "download_model", _fake_download(False, calls))
    assert resolve_model_path("small") == "/cache/small"
    assert calls == [("small", True), ("small", False)]


def test_local_directory_is_returned_as_is(monkeypatch, tmp_path):
    monkeypatch.setattr(faster_whisper_utils, "download_model", lambda *a, **k: pytest.fail("no lookup"))
    assert resolve_model_path(str(tmp_path)) == str(tmp_path)
