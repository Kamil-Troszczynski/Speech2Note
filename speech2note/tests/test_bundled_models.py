"""Bundled models: lookup, preference over cache/download, and the GUI without a model choice."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import List

import pytest

from speech2note import bundled, diarization_models, engine
from speech2note.config import DEFAULT_MODEL, EngineConfig
from speech2note.planning import summarize_system
from speech2note.hardware import HardwareInfo

faster_whisper_utils = pytest.importorskip("faster_whisper.utils")

SEGMENTATION_BYTES = b"segmentation"
EMBEDDING_BYTES = b"embedding"


def make_models(root: Path, whisper: bool = True, diarization: bool = True) -> Path:
    """A fake ``models/`` directory (tiny placeholder files)."""
    if whisper:
        folder = root / "whisper" / "turbo"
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


def test_default_model_is_turbo():
    assert DEFAULT_MODEL == "turbo" and EngineConfig().model_size == "turbo"
    assert faster_whisper_utils._MODELS["turbo"]  # faster-whisper resolves the name


def test_lookup_with_explicit_base(tmp_path):
    root = make_models(tmp_path / "models")
    assert bundled.bundled_whisper_dir("turbo", root) == root / "whisper" / "turbo"
    assert bundled.bundled_whisper_dir("large-v3-turbo", root) == root / "whisper" / "turbo"
    assert bundled.bundled_whisper_dir("small", root) is None
    assert bundled.bundled_diarization_dir(root) == root / "diarization"


def test_incomplete_or_missing_bundle_is_ignored(tmp_path):
    root = make_models(tmp_path / "models", diarization=False)
    (root / "whisper" / "turbo" / "model.bin").unlink()
    assert bundled.bundled_whisper_dir("turbo", root) is None
    assert bundled.bundled_diarization_dir(root) is None
    assert bundled.bundled_whisper_dir("turbo", tmp_path / "nope") is None


def test_env_override_is_used(tmp_path, monkeypatch):
    root = make_models(tmp_path / "custom")
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    assert bundled.models_root() == root
    assert bundled.bundled_whisper_dir("turbo") == root / "whisper" / "turbo"


def test_nothing_bundled_when_running_from_source(monkeypatch):
    monkeypatch.delenv(bundled.MODELS_ENV_VAR, raising=False)
    assert bundled.models_root() is None


def test_frozen_lookup_finds_pyinstaller_and_macos_layouts(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    # one-folder build: models live in _internal (sys._MEIPASS)
    internal = make_models(tmp_path / "app" / "_internal" / "models")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app" / "speech2note-gui"))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "app" / "_internal"), raising=False)
    assert bundled.models_root() == internal
    # macOS .app: Contents/MacOS/exe with Contents/Resources/models
    mac = make_models(tmp_path / "S.app" / "Contents" / "Resources" / "models")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "S.app" / "Contents" / "MacOS" / "exe"))
    monkeypatch.delattr(sys, "_MEIPASS")
    assert bundled.models_root() == mac


def test_bundled_dir_is_preferred_and_nothing_is_downloaded(tmp_path, monkeypatch):
    root = make_models(tmp_path / "models")
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(root))
    monkeypatch.setattr(faster_whisper_utils, "download_model",
                        lambda *a, **k: pytest.fail("must not look up or download"))
    assert engine.resolve_model_path("turbo") == str(root / "whisper" / "turbo")
    assert engine.model_source("turbo") == "bundled"


def test_other_models_still_use_cache_or_download(tmp_path, monkeypatch):
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(make_models(tmp_path / "models")))
    calls: List[str] = []
    monkeypatch.setattr(faster_whisper_utils, "download_model",
                        lambda m, local_files_only=False: calls.append(m) or f"/cache/{m}")
    assert engine.resolve_model_path("small") == "/cache/small"
    assert calls == ["small"]


def test_model_source_cached_and_download(monkeypatch):
    monkeypatch.setattr(faster_whisper_utils, "download_model", lambda m, local_files_only=False: "/c")
    assert engine.model_source("turbo") == "cached"

    def missing(m, local_files_only=False):
        raise FileNotFoundError

    monkeypatch.setattr(faster_whisper_utils, "download_model", missing)
    assert engine.model_source("turbo") == "downloaded on first use"


def test_system_summary_row_names_model_and_origin(tmp_path, monkeypatch):
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(make_models(tmp_path / "models")))
    summary = summarize_system(HardwareInfo(cpu_cores=4, ram_available_mb=8000), DEFAULT_MODEL, "auto")
    assert ("Model", "turbo (bundled)") in summary.rows()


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


# ---- GUI ----------------------------------------------------------------------------------

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QComboBox, QLabel  # noqa: E402

from gui_support import Harness, wait_idle  # noqa: E402
from speech2note.gui.settings import FilesSettings, LiveSettings, SettingsStore  # noqa: E402


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


def test_tabs_have_no_model_widget(harness):
    win = harness.window()
    for tab in (win.files_tab, win.live_tab):
        assert not hasattr(tab.choices, "model_combo")
        assert "Model:" not in [label.text() for label in tab.findChildren(QLabel)]
        for combo in tab.findChildren(QComboBox):
            items = [combo.itemText(i) for i in range(combo.count())]
            assert "small" not in items and "turbo" not in items


def test_settings_have_no_model_and_old_keys_are_ignored(harness):
    assert not hasattr(FilesSettings(), "model") and not hasattr(LiveSettings(), "model")
    store = harness.settings()
    store.setValue("files/model", "medium")
    store.setValue("live/model", "large-v2")
    loaded = SettingsStore(store)
    assert loaded.load_files().language is None and loaded.load_live().language is None


def test_jobs_always_use_turbo(harness, qtbot, audio_factory):
    win = harness.window()
    win.files_tab.add_paths([audio_factory.audio("a.wav")])
    win.files_tab.start()
    wait_idle(qtbot, win)
    win.live_tab.start()
    win.live_tab.stop()
    wait_idle(qtbot, win)
    assert harness.make_factory_calls
    assert {config.model_size for config in harness.make_factory_calls} == {"turbo"}


def test_system_tab_shows_model_and_origin(harness, tmp_path, monkeypatch):
    monkeypatch.setenv(bundled.MODELS_ENV_VAR, str(make_models(tmp_path / "models")))
    win = harness.window()
    texts = [label.text() for label in win.system_tab.findChildren(QLabel)]
    assert "turbo (bundled)" in texts
