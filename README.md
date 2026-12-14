# Speech2Note

Offline speech-to-text plus Claude skills that turn a recording into a verified study note in Markdown and PDF.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-555555?style=flat-square)

<img src="assets/architecture.svg" width="1152" alt="A recording in input/ is transcribed locally by speech2note (Whisper small) into transcripts/, and the transcript-notes skill, with four helper skills, writes the note to output/ as .md and .pdf">

- Transcription is local: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with the Whisper `small`
  model on CPU or an NVIDIA GPU. Audio is never uploaded.
- There is no app. Put a recording in `input/` and ask Claude for notes. The `transcript-notes` skill
  transcribes it and writes the note.
- The note is in the recording's language, checked against cited sources, and ends with self-test questions and a
  cram sheet.

## Quick start

```bash
cd speech2note
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[speakers]"
pip install markdown playwright && python -m playwright install chromium   # for the note PDF
```

Then, from the repository root in Claude Code: *"Make notes from input/lecture.m4a"*.

To transcribe without Claude:

```bash
speech2note transcribe input/lecture.m4a -o transcripts                     # language auto-detected
speech2note transcribe input/meeting.mp3 -o transcripts --languages en,pl   # mixed languages
speech2note transcribe input/call.mp3 -o transcripts --speakers             # dialogue with speaker labels
speech2note live                                                            # microphone, needs the [live] extra
```

## Folders

| Folder | Holds | Written by |
|---|---|---|
| `input/` | recordings and videos (`.m4a`, `.mp3`, `.wav`, `.mp4`, …) | you |
| `transcripts/` | timestamped Markdown transcripts | `speech2note transcribe` |
| `output/` | notes: `.md`, `.pdf` and a `-diagrams/` folder | `transcript-notes` |
| `skills/` | the Claude skills | repository |
| `speech2note/` | the transcription engine and CLI | repository |

## Skills

| Skill | Role |
|---|---|
| [`transcript-notes`](skills/transcript-notes/SKILL.md) | main skill: recording or transcript to a verified note in Markdown and PDF |
| [`study-notes-synthesizer`](skills/study-notes-synthesizer/SKILL.md) | study-guide parts: plain then formal, confusable pairs, gaps, self-test, cram sheet ([source](https://github.com/mohitagw15856/pm-claude-skills), MIT) |
| [`minimal-notes`](skills/minimal-notes/SKILL.md) | content budget and monochrome design for the note, PDF and diagrams (adapted from ui-skills-root by ibelick, MIT) |
| [`diagram-design`](skills/diagram-design/SKILL.md) | diagrams as HTML and SVG ([source](https://github.com/cathrynlavery/diagram-design), MIT) |
| [`humanizer`](skills/humanizer/SKILL.md) | plain, direct prose without AI writing patterns ([source](https://github.com/blader/humanizer), MIT) |

MathJax, Mermaid and the diagram fonts are downloaded once into `~/.cache/transcript-notes/`.

## Requirements

- Python 3.9 or newer. The first run downloads the `small` model, then it works offline.
- GPU (optional): NVIDIA driver with CUDA 12 and cuDNN 9. Without them, or if the GPU fails, the CPU is used.
- Live mode: PortAudio (`sudo apt install libportaudio2` on Linux, `brew install portaudio` on macOS, bundled on
  Windows).

## More

The engine's options, mixed-language and speaker modes, output format, troubleshooting, tests and code layout are in
[speech2note/README.md](speech2note/README.md). The note rules are in
[skills/transcript-notes/SKILL.md](skills/transcript-notes/SKILL.md).
