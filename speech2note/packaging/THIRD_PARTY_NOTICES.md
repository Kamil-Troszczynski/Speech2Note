# Third-party notices

Speech2Note ships the following third-party models and libraries. Each remains under its own license.

## Bundled models

### Whisper large-v3-turbo (speech recognition)
- Authors: OpenAI — https://huggingface.co/openai/whisper-large-v3-turbo
- License: MIT
- Shipped as a CTranslate2 conversion quantised to int8 (made with `ctranslate2.converters.TransformersConverter`).

### pyannote segmentation 3.0 (speaker segmentation)
- Authors: pyannote (Hervé Bredin et al.) — https://huggingface.co/pyannote/segmentation-3.0
- License: MIT
- Shipped in the ONNX export distributed by the sherpa-onnx project.

### WeSpeaker CAM++ trained on VoxCeleb (speaker embeddings)
- Authors: the WeSpeaker project — https://github.com/wenet-e2e/wespeaker
- License: Creative Commons Attribution 4.0 International (CC BY 4.0) — https://creativecommons.org/licenses/by/4.0/
- Attribution: "WeSpeaker CAM++ VoxCeleb model" by the WeSpeaker contributors, used in the ONNX export
  distributed by the sherpa-onnx project. No changes were made to the model.

## Libraries

| Library | License |
|---|---|
| faster-whisper | MIT |
| CTranslate2 | MIT |
| sherpa-onnx | Apache-2.0 |
| ONNX Runtime | MIT |
| PyAV / FFmpeg | BSD-3-Clause / LGPL-2.1+ |
| NumPy | BSD-3-Clause |
| psutil | BSD-3-Clause |
| sounddevice / PortAudio | MIT / MIT |
| PySide6 (Qt for Python) | LGPL-3.0 |

PySide6 and Qt are used under the GNU Lesser General Public License v3. They are bundled as separate,
dynamically loaded libraries; you may replace them with your own compatible build. The Qt source code is
available at https://code.qt.io and the license text at https://www.gnu.org/licenses/lgpl-3.0.html.
