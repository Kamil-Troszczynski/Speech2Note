# Speech2Note

Offline speech-to-text plus Claude skills that turn a recording into a verified study note in Markdown and PDF.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-555555?style=flat-square)

<img src="assets/architecture.svg" width="1152" alt="Speech2Note is the whole repository. Inside it, a recording in input/ is transcribed locally by the engine in the speech2note/ folder with Whisper small into transcripts/. Claude, following the transcript-notes skill, writes a checked note to output/ as Markdown and PDF. The rules of that skill are adapted from four other skills.">

- Transcription is local: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with the Whisper `small`
  model on CPU or an NVIDIA GPU. Audio is never uploaded.
- There is no app. Put a recording in `input/` and ask Claude for notes, for example *"Make notes from
  input/lecture.m4a"*. Claude installs what is missing, transcribes the recording and writes the note.
- The note is in the recording's language, checked against cited sources, and ends with self-test questions and a
  cram sheet.

## Folders

| Folder | Holds | Written by |
|---|---|---|
| `input/` | recordings and videos (`.m4a`, `.mp3`, `.wav`, `.mp4`, …) | you |
| `transcripts/` | timestamped Markdown transcripts | `speech2note transcribe` |
| `output/` | notes: `.md`, `.pdf` and a `-diagrams/` folder | `transcript-notes` |
| `skills/` | the Claude skills | repository |
| `speech2note/` | the transcription engine and CLI | repository |

## Skills

[`transcript-notes`](skills/transcript-notes/SKILL.md) is the skill Claude runs. It takes a recording or a
transcript to a checked note in Markdown and PDF, and holds short extracts of the skills below, so Claude does not
have to read them in full for every note.

| Skill | What the notes take from it |
|---|---|
| [`study-notes-synthesizer`](skills/study-notes-synthesizer/SKILL.md) | study-guide parts: plain then formal, confusable pairs, gaps, self-test, cram sheet |
| [`minimal-notes`](skills/minimal-notes/SKILL.md) | content budget and monochrome design of the note, PDF and diagrams |
| [`diagram-design`](skills/diagram-design/SKILL.md) | diagram layout rules and the scripts that check and export diagrams |
| [`humanizer`](skills/humanizer/SKILL.md) | plain, direct prose without AI writing patterns |

MathJax, Mermaid and the fonts are downloaded once into `~/.cache/transcript-notes/`.

## Requirements

- Python 3.9 or newer. The first run downloads the `small` model, then it works offline.
- GPU (optional): NVIDIA driver with CUDA 12 and cuDNN 9. Without them, or if the GPU fails, the CPU is used.
- Live mode: PortAudio (`sudo apt install libportaudio2` on Linux, `brew install portaudio` on macOS, bundled on
  Windows).

## More

The engine's options, mixed-language and speaker modes, output format, troubleshooting, tests and code layout are in
[speech2note/README.md](speech2note/README.md). The note rules are in
[skills/transcript-notes/SKILL.md](skills/transcript-notes/SKILL.md).

## Credits

The skills come from these projects, all under the MIT license. Each folder keeps the original license file.

| Skill | Source | Author |
|---|---|---|
| `study-notes-synthesizer` | [mohitagw15856/pm-claude-skills](https://github.com/mohitagw15856/pm-claude-skills) | Mohit Aggarwal |
| `minimal-notes` | adapted from [ibelick/ui-skills](https://github.com/ibelick/ui-skills) | Julien Thibeaut |
| `diagram-design` | [cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design) | Cathryn Lavery |
| `humanizer` | [blader/humanizer](https://github.com/blader/humanizer), extended here with the plain-language rules | Siqi Chen |

Transcription uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with OpenAI's
[Whisper](https://github.com/openai/whisper) models, and speaker identification uses
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx). Notes are rendered with
[MathJax](https://www.mathjax.org), [Mermaid](https://mermaid.js.org), [Playwright](https://playwright.dev) and the
[Geist](https://github.com/vercel/geist-font) font.
