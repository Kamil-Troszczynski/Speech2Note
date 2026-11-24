# PyInstaller spec: windowed, one-folder build of the Speech2Note desktop app.
# Run from the speech2note/ directory:  pyinstaller packaging/speech2note-gui.spec --noconfirm
# The installers bundle packaging/models (made by packaging/fetch_models.py) under models/.
# Set SPEECH2NOTE_REQUIRE_MODELS=1 (CI) to fail the build when they are missing.
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_data_files

PACKAGING_DIR = os.path.join(SPECPATH)  # noqa: F821  (SPECPATH is provided by PyInstaller)

MODELS_DIR = os.path.join(PACKAGING_DIR, "models")
NOTICES = os.path.join(PACKAGING_DIR, "THIRD_PARTY_NOTICES.md")
REQUIRED_MODEL_FILES = (
    os.path.join("whisper", "small", "model.bin"),
    os.path.join("diarization", "pyannote-segmentation-3.0.onnx"),
    os.path.join("diarization", "wespeaker_en_voxceleb_CAM++.onnx"),
)
missing = [f for f in REQUIRED_MODEL_FILES if not os.path.isfile(os.path.join(MODELS_DIR, f))]
if missing and os.environ.get("SPEECH2NOTE_REQUIRE_MODELS") == "1":
    raise SystemExit(f"Bundled models are missing in {MODELS_DIR}: {missing}. Run packaging/fetch_models.py first.")
if missing:
    print(f"WARNING: building WITHOUT bundled models (missing: {missing}); the app will download them.")

datas, binaries, hiddenimports = [], [], []
if not missing:
    datas.append((MODELS_DIR, "models"))  # found at runtime by speech2note.bundled
datas.append((NOTICES, "."))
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

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="Speech2Note.app",
        bundle_identifier="io.speech2note.app",
        info_plist={
            "CFBundleDisplayName": "Speech2Note",
            "NSHighResolutionCapable": True,
            "NSMicrophoneUsageDescription": "Speech2Note transcribes your voice in the Live tab.",
        },
    )
