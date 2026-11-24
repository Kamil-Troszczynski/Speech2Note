"""Entry point edge cases: --smoke-test, missing PySide6, --help."""

from __future__ import annotations

import builtins

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from speech2note.gui import app as app_module  # noqa: E402
from speech2note.gui import main_window as main_window_module  # noqa: E402
from gui_support import Harness  # noqa: E402


@pytest.fixture
def harness(qtbot, tmp_path, monkeypatch, fake_factory):
    monkeypatch.chdir(tmp_path)
    h = Harness(tmp_path, fake_factory)
    yield h
    h.close_all()


def test_smoke_test_flag_returns_zero_and_never_touches_the_real_settings(harness, monkeypatch, capsys):
    settings_calls = []

    def fake_settings(*args, **kwargs):
        settings_calls.append(args)
        return harness.settings()

    monkeypatch.setattr(main_window_module, "Services", harness.services)
    monkeypatch.setattr(main_window_module, "QSettings", fake_settings)

    assert app_module.main(["--smoke-test"]) == 0

    assert "smoke test OK" in capsys.readouterr().out
    assert settings_calls == []  # smoke mode uses throw-away settings, never the default store


def test_missing_pyside6_prints_install_hint_and_returns_one(monkeypatch, capsys):
    real_import = builtins.__import__

    def hide_pyside6(name, *args, **kwargs):
        if name == "PySide6" or name.startswith("PySide6."):
            raise ImportError(f"No module named {name!r}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", hide_pyside6)

    assert app_module.main(["--smoke-test"]) == 1

    captured = capsys.readouterr()
    assert captured.err.strip() == app_module.INSTALL_HINT
    assert "pip install speech2note[gui]" in captured.err
    assert captured.out == ""


def test_help_exits_cleanly_and_lists_the_smoke_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        app_module.main(["--help"])

    assert exc.value.code == 0
    assert "--smoke-test" in capsys.readouterr().out


def test_unknown_argument_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        app_module.main(["--no-such-flag"])

    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_smoke_test_subprocess_creates_no_user_config(tmp_path):
    import os
    import subprocess
    import sys

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
           "HOME": str(tmp_path)}

    result = subprocess.run([sys.executable, "-m", "speech2note.gui", "--smoke-test"], env=env,
                            capture_output=True, text=True, timeout=60)

    assert result.returncode == 0 and "smoke test OK" in result.stdout
    assert not (tmp_path / "cfg" / "Speech2Note").exists()


@pytest.mark.parametrize(
    ("platform", "env", "library", "expected"),
    [
        ("linux", {}, None, True),
        ("linux", {}, "libxcb-cursor.so.0", False),
        ("linux", {"QT_QPA_PLATFORM": "xcb"}, None, True),
        ("linux", {"QT_QPA_PLATFORM": "offscreen"}, None, False),
        ("linux", {"WAYLAND_DISPLAY": "wayland-0"}, None, False),
        ("win32", {}, None, False),
        ("darwin", {}, None, False),
    ],
)
def test_missing_xcb_cursor_detection(monkeypatch, platform, env, library, expected):
    monkeypatch.setattr(app_module.sys, "platform", platform)
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(app_module.ctypes.util, "find_library", lambda _name: library)
    assert app_module._missing_xcb_cursor() is expected


def test_missing_xcb_cursor_prints_hint_instead_of_crashing(monkeypatch, capsys):
    monkeypatch.setattr(app_module, "_missing_xcb_cursor", lambda: True)
    assert app_module.main([]) == 1
    assert "libxcb-cursor0" in capsys.readouterr().err
