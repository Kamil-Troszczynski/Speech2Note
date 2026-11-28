"""Bundled models: lookup and preference over cache/download."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List

import pytest

from speech2note import bundled, diarization_models, whisper_models
from speech2note.config import DEFAULT_MODEL, EngineConfig
from speech2note.hardware import HardwareInfo
from speech2note.planning import summarize_system

faster_whisper_utils = pytest.importorskip("faster_whisper.utils")

SEGMENTATION_BYTES = b"segmentation"
EMBEDDING_BYTES = b"embedding"


def make_models(root: Path, whisper: bool = True, diarization: bool = True) -> Path:
    """A fake ``models/`` directory (tiny placeholder files)."""
    if whisper:
        folder = root / "whisper" / "small"
        folder.mkdir(parents=True)
        (folder / "model.bin").write_bytes(b"x")
        (folder / "config.json").write_text("{}")
    if diarization:
        folder = root / "diarization"
        folder.mkdir(parents=True)
        (folder / diarization_models.SEGMENTATION_MODEL).write_bytes(SEGMENTATION_BYTES)
        (folder / diarization_models.EMBEDDING_FILE).write_bytes(EMBEDDING_BYTES)
    return root


@pytest.fixture
def pinned_checksums(monkeypatch):
    monkeypatch.setattr(diarization_models, "MODEL_SHA256", {
        diarization_models.SEGMENTATION_MODEL: hashlib.sha256(SEGMENTATION_BYTES).hexdigest(),
        diarization_models.EMBEDDING_FILE: hashlib.sha256(EMBEDDING_BYTES).hexdigest()})


def test_default_model_is_small():
    assert DEFAULT_MODEL == "small" and EngineConfig().model_size == "small"
    assert faster_whisper_utils._MODELS["small"]  # faster-whisper resolves the name


def test_lookup_with_explicit_base(tmp_path):
    root = make_models(tmp_path / "models")
    assert bundled.bundled_whisper_dir("small", root) == root / "whisper" / "small"
    assert bundled.bundled_whisper_dir("medium", root) is None
    assert bundled.bundled_whisper_dir("../small", root) is None  # a path, not a size
    assert bundled.bundled_diarization_dir(root) == root / "diarization"


def test_incomplete_or_missing_bundle_is_ignored(tmp_path):
    root = make_models(tmp_path / "models", diarization=False)
    (root / "whisper" / "small" / "model.bin").unlink()
    assert bundled.bundled_whisper_dir("small", root) is None
    assert bundled.bundled_diarization_dir(root) is None
    assert bundled.bundled_whisper_dir("small", tmp_path / "nope") is None


def test_env_override_is_used(tmp_path, monkeypatch):
    root = make_models(tmp_path / "custom")
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    assert bundled.models_root() == root
    assert bundled.bundled_whisper_dir("small") == root / "whisper" / "small"


def test_nothing_bundled_without_the_env_var(monkeypatch):
    monkeypatch.delenv(bundled.MODELS_ENV_VAR, raising=False)
    assert bundled.models_root() is None


def test_bundled_dir_is_preferred_and_nothing_is_downloaded(tmp_path, monkeypatch):
    root = make_models(tmp_path / "models")
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    monkeypatch.setattr(faster_whisper_utils, "download_model",
                        lambda *a, **k: pytest.fail("must not look up or download"))
    assert whisper_models.resolve_model_path("small") == str(root / "whisper" / "small")
    assert whisper_models.model_source("small") == "bundled"


def test_other_models_still_use_cache_or_download(tmp_path, monkeypatch):
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(make_models(tmp_path / "models")))
    calls: List[str] = []
    monkeypatch.setattr(faster_whisper_utils, "download_model",
                        lambda m, local_files_only=False: calls.append(m) or f"/cache/{m}")
    assert whisper_models.resolve_model_path("medium") == "/cache/medium"
    assert calls == ["medium"]


def test_model_source_cached_and_download(monkeypatch):
    monkeypatch.setattr(faster_whisper_utils, "download_model", lambda m, local_files_only=False: "/c")
    assert whisper_models.model_source("small") == "cached"

    def missing(m, local_files_only=False):
        raise FileNotFoundError

    monkeypatch.setattr(faster_whisper_utils, "download_model", missing)
    assert whisper_models.model_source("small") == "downloaded on first use"


def test_system_summary_row_names_model_and_origin(tmp_path, monkeypatch):
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(make_models(tmp_path / "models")))
    summary = summarize_system(HardwareInfo(cpu_cores=4, ram_available_mb=8000), DEFAULT_MODEL, "auto")
    assert ("Model", "small (bundled)") in summary.rows()


def test_diarization_uses_bundled_files_without_writing(tmp_path, monkeypatch, pinned_checksums):
    root = make_models(tmp_path / "models")
    cache = tmp_path / "cache"
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(cache))
    before = sorted(p.name for p in root.rglob("*"))

    def no_network(*args, **kwargs):
        pytest.fail("must not download")

    models = diarization_models.ensure_diarization_models(opener=no_network)

    assert models.segmentation.parent == root / "diarization"
    assert diarization_models.diarization_models_cached()
    monkeypatch.setattr(diarization_models, "sherpa_installed", lambda: True)
    assert diarization_models.speaker_support_status() == "available (models bundled)"
    assert not cache.exists()
    assert sorted(p.name for p in root.rglob("*")) == before


def test_damaged_bundled_diarization_falls_back_to_cache_path(tmp_path, monkeypatch, pinned_checksums):
    root = make_models(tmp_path / "models")
    (root / "diarization" / diarization_models.EMBEDDING_FILE).write_bytes(b"bad")
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    monkeypatch.setenv("SPEECH2NOTE_CACHE_DIR", str(tmp_path / "cache"))
    assert diarization_models.bundled_diarization_models() is None
    assert diarization_models.models_dir().parent == tmp_path / "cache"


def test_download_into_explicit_folder_reuses_intact_files(tmp_path, pinned_checksums):
    make_models(tmp_path, whisper=False)
    paths = diarization_models.download_diarization_models(
        tmp_path / "diarization", opener=lambda *a, **k: pytest.fail("intact files need no download"))
    assert paths.embedding.parent == tmp_path / "diarization"
