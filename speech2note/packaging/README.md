# Packaging

Everything here is run from the `speech2note/` directory. CI does the same steps (see
`../.github/workflows/build-desktop.yml`).

## What ships

The app is a PyInstaller one-folder build. `packaging/models/` is copied into it as `models/`:

```
models/whisper/turbo/   Whisper large-v3-turbo, CTranslate2, int8 (about 810 MB)
models/diarization/     sherpa-onnx segmentation + embedding models (about 36 MB)
```

At run time `speech2note.bundled` finds that folder (next to the executable, `Contents/Resources/models` in the macOS
app, or `SPEECH2NOTE_MODELS_DIR`) and the models are used read-only before any cache or download.

## Build

```bash
pip install -e ".[gui,live,speakers]" pyinstaller transformers torch   # transformers + torch: conversion only
python packaging/fetch_models.py          # downloads and converts; skips what is already there (--dry-run to preview)
SPEECH2NOTE_REQUIRE_MODELS=1 pyinstaller packaging/speech2note-gui.spec --noconfirm
SPEECH2NOTE_REQUIRE_MODELS=1 QT_QPA_PLATFORM=offscreen dist/speech2note-gui/speech2note-gui --smoke-test
```

`SPEECH2NOTE_REQUIRE_MODELS=1` makes the build fail if the models are missing and makes the smoke test load the
bundled turbo model. Without it, a build without models only prints a warning (the app then downloads on first use).

## Installers

| OS | Command | Result |
|---|---|---|
| Windows | `iscc packaging\windows\speech2note.iss` (Inno Setup 6) | `dist\Speech2Note-Setup.exe`, installs to `Program Files\Speech2Note` |
| macOS | `hdiutil create -volname Speech2Note -srcfolder <folder with Speech2Note.app> dist/Speech2Note.dmg` | unsigned `.dmg` |
| Linux | `packaging/linux/make_tarball.sh <version>` | `dist/Speech2Note-<version>-linux-<arch>.tar.gz` with `install.sh` + `.desktop` |

No AppImage: it needs extra tooling (FUSE, appimagetool) and would pack the 1.2 GB payload a second time.

`THIRD_PARTY_NOTICES.md` is included in every package.
