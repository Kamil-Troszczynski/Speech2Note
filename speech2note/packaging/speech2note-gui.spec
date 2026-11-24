# PyInstaller spec: windowed, one-folder build of the Speech2Note desktop app.
# Run from the speech2note/ directory:  pyinstaller packaging/speech2note-gui.spec --noconfirm
# Whisper models are NOT bundled; they are downloaded on first use.
import os

from PyInstaller.utils.hooks import collect_all, collect_data_files

PACKAGING_DIR = os.path.join(SPECPATH)  # noqa: F821  (SPECPATH is provided by PyInstaller)

datas, binaries, hiddenimports = [], [], []
# faster_whisper ships the Silero VAD onnx model; the others carry native libraries.
datas += collect_data_files("faster_whisper")
datas += collect_data_files("speech2note")  # GUI theme icons (gui/assets/*.svg)
for package in ("ctranslate2", "onnxruntime", "tokenizers", "av", "sounddevice", "_sounddevice_data",
                "sherpa_onnx", "sherpa_onnx_core"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:  # optional package missing in this environment
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(  # noqa: F821
    [os.path.join(PACKAGING_DIR, "gui_entry.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="speech2note-gui",
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="speech2note-gui")  # noqa: F821
