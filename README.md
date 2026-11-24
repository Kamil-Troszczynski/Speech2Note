# Speech2Note

Offline speech-to-text app that turns audio / video recordings or your voice into Markdown notes.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-555555?style=flat-square)

Speech2Note transcribes audio and video files in parallel or live from your microphone and writes each result as a
timestamped Markdown note. Recognition runs locally with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
and the Whisper **turbo** model (large-v3-turbo) on CPU or an NVIDIA GPU, so nothing is ever uploaded. The desktop
installers ship the model, so they work offline right after installation. Decoding goes through PyAV, so no
system ffmpeg is needed.

**Quick start**

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
speech2note transcribe interview.mp3 --language en   # writes notes/interview.md
```

## Features

- Batch mode - files and directories (subfolders included), many files at once on a worker pool.
- Languages and speakers - a language per file, mixed-language recordings, and dialogue output with speaker labels.
- Live mode - speak into the microphone and watch the note grow. Ctrl+C finishes cleanly.
- Hardware-aware defaults - picks CUDA with `float16` when a GPU is present, otherwise CPU with `int8`, and sizes
  the worker pool from cores, free RAM and VRAM.
- Robust output - unique names for colliding inputs, atomic writes, UTF-8, Markdown-escaped transcript text.
- One failed file never stops the rest of a batch.

## Installation

Requires Python 3.9 or newer. When installed from source, the first run downloads the default `turbo` model
(about 1.6 GB, cached afterwards). The desktop installers (below) already contain it.

```bash
pip install -e .              # batch mode: transcribe, info
pip install -e ".[live]"      # adds microphone support
pip install -e ".[gui]"       # adds the desktop app
pip install -e ".[speakers]"  # adds speaker identification
pip install -e ".[live,dev]"  # adds test tools
```

Live mode needs the PortAudio library:

| OS      | Command                                                          |
|---------|------------------------------------------------------------------|
| Linux   | `sudo apt install libportaudio2`                                 |
| macOS   | `brew install portaudio`                                         |
| Windows | Nothing to do, PortAudio is bundled with the `sounddevice` wheel |

**NVIDIA GPU as an option** - Install a current driver plus the CUDA 12 and cuDNN 9 libraries required by
faster-whisper. Without them Speech2Note uses the CPU. If the model fails to start on the GPU it falls back to the CPU
with a warning.

## Usage

```bash
# Transcribe files and directories into notes/ (use -o to change the directory)
speech2note transcribe interview.mp3 recordings/ --language en
speech2note transcribe recordings/ --workers 4 --model small --overwrite   # other sizes: --model

# Live transcription from the microphone (output defaults to notes/live_YYYYMMDD_HHMMSS.md)
speech2note live --language en --max-chunk-seconds 20
speech2note live -o meeting.md

# Show detected hardware and the device, compute type and workers that would be used
speech2note info
```

`python -m speech2note ...` works the same way. Run `speech2note --help`, `speech2note transcribe --help` or
`speech2note live --help` for all options.

<details>
<summary>Options</summary>

| Option | Applies to | Meaning |
|---|---|---|
| `--model` | all | `turbo` (default), `tiny`, `base`, `small`, `medium`, `large-v1/v2/v3`, `*.en` variants, `distil-*`, or a local model directory. Models other than `turbo` download on first use |
| `--language` | transcribe, live | Whisper language code such as `en` or `pl`, auto-detected when omitted. In `transcribe`, `file:pl` overrides it per file |
| `--device` | all | `auto` (default), `cpu` or `cuda` |
| `--compute-type` | transcribe, live | for example `int8` or `float16`; `auto` by default |
| `-o`, `--output-dir` | transcribe | output directory, `notes` by default |
| `--workers N` | transcribe | number of parallel workers, auto-sized when omitted |
| `--multilingual` | transcribe | detect the language of every segment (see Multiple languages) |
| `--languages en,pl` | transcribe | languages that occur in a recording, restricts detection to them and implies `--multilingual` |
| `--speakers` | transcribe | identify speakers (their number is detected automatically) and write a dialogue (needs the `[speakers]` extra) |
| `--overwrite` | transcribe, live | overwrite existing `.md` files instead of adding `_1`, `_2`, ... |
| `-o`, `--output` | live | output file |
| `--max-chunk-seconds` | live | force a cut after this much continuous speech (default 30) |
| `-v`, `--verbose` | all | debug logs and tracebacks |

</details>

## Multiple languages

Give each input its own language by appending `:<code>` to the path; inputs without one use `--language`, or are
auto-detected. A suffix on a directory applies to every file inside it.

```bash
speech2note transcribe lecture.mp3:pl podcast.mp3:en other.wav
speech2note transcribe interviews/:de --language en    # interviews/ is German, anything else English
```

The suffix is only read when the part before the last colon is an existing path and the suffix is a Whisper language
code of two or three letters, so Windows paths such as `C:\audio\talk.mp3` and file names containing colons are left
alone. Language codes are case-insensitive (`talk.mp3:PL`, `--languages EN,pl`). An unknown code on an existing path is
reported before anything starts. If the same file is given twice, the spelling with a language wins; two different
languages for one file are an error.

For one recording that switches language, use `--multilingual` (GUI: "Mixed languages"). If you know which languages
occur, add `--languages` (GUI: "Languages in recording"); this is the most reliable setup:

```bash
speech2note transcribe meeting.mp3 --multilingual --model small
speech2note transcribe meeting.mp3 --languages en,pl --model small   # implies --multilingual
```

```markdown
- **Language:** mixed (pl, en)

**[00:00:03]** *(pl)* Zaczynamy spotkanie.

**[00:00:09]** *(en)* Let's start with the budget.

**[00:00:15]** And then the roadmap.
```

<details>
<summary>How it works and limits</summary>

Whisper decodes a whole 30-second window in one language, so a recording that switches language between sentences
loses or garbles the minority language (faster-whisper's own `multilingual` flag only re-detects per window). In mixed
mode Speech2Note instead:

1. cuts the audio into utterances (speech between pauses) with Silero VAD, merging utterances closer than 0.3 s while
   they fit one 30-second window and cutting longer ones into 30-second windows;
2. detects the language of each utterance on its own audio;
3. joins consecutive utterances of the same language into runs and transcribes each run in that language (timestamps
   are shifted to their place in the recording). Whisper always processes whole 30-second windows, so transcribing every
   short utterance on its own would be very slow.

Detection is damped so that accented speech is not mistaken for another language. Accented English, for example, is
often detected as Polish with a probability of only 0.5 to 0.7, while genuine switches score above 0.9. An utterance
therefore leaves the language in effect only when the detection probability reaches `SWITCH_CONFIDENCE` (0.85, in
`multilingual.py`). The first utterance needs `MIN_CONFIDENCE` (0.5), utterances shorter than one second keep the
language in effect. With `--languages`, languages outside the list are dropped and the best listed one is used with its raw
probability (it is not renormalised, which would inflate a language that merely beat a weak rival), if no listed
language has any probability the language in effect is kept. This removes stray tags such as a third language. The tag is printed only when the language changes.

Limits:

- A switch inside one sentence without a pause is not split, and a very short utterance in another language inherits
  its neighbour's language.
- An explicit language wins: with `--language pl` or `file.mp3:pl`, mixed mode is ignored for that file (logged at
  info level). Use mixed mode on files without a language.
- Utterances are transcribed separately, so Whisper does not carry context from one utterance to the next. English-only
  models (`*.en`) are not suited to mixed recordings.
- Mixed mode costs extra time because every utterance needs a language detection: about twice the plain run on a
  35-minute recording with the `small` model (11 versus 5 minutes). Detection can still be wrong on accented or very
  short speech, which shows up as a stray tag.
- Without `--multilingual`, Whisper picks one language for the whole recording; speech in another language may be
  dropped or garbled, and with the VAD filter timestamps follow the speech Whisper kept.

</details>

## Speaker identification in dialogues

Install the extra and add `--speakers` to turn the transcript into a dialogue. No PyTorch is needed. It uses ONNX models
through [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx).

```bash
pip install -e ".[speakers]"
speech2note transcribe call.mp3 --speakers                 # number of speakers detected automatically
speech2note transcribe call.mp3 --speakers --language en
speech2note transcribe call.mp3 --speakers --multilingual
```

```markdown
**[00:00:01] Speaker 1:** A pencil with black lead writes best.

**[00:00:09] Speaker 2:** Close and lodging are free to new men.
```

With `--multilingual` the language tag follows the label: `**[00:00:09] Speaker 2:** *(en)* Hello`. A single speaker is
still labelled "Speaker 1". In the desktop app tick "Identify speakers"; the number of speakers is always detected automatically.

<details>
<summary>How it works and limits</summary>

- The file is decoded once. Whisper runs with word timestamps, and a pyannote segmentation 3.0 model plus a WeSpeaker
  CAM++ speaker-embedding model (trained on VoxCeleb) find who speaks when. Each word goes to the speaker whose turn
  overlaps it most, segments are split where the speaker changes, and neighbouring text of the same speaker is merged.
  Turn boundaries are imprecise by a few hundred milliseconds, so a split is moved to the nearest sentence end within
  three words and one second of speech (a sentence end may be followed by a closing quote or bracket; common
  abbreviations such as "Dr." or "np." do not count), and isolated one- or two-word blips between two runs are absorbed (a complete one-word
  sentence such as "Yes." stays its own turn).
- Models (about 35 MB) download on first use into the user cache: `~/.cache/speech2note/diarization` on Linux
  (`$XDG_CACHE_HOME`), `~/Library/Caches/speech2note` on macOS, `%LOCALAPPDATA%\speech2note` on Windows. Set
  `SPEECH2NOTE_CACHE_DIR` to change it. Downloads are checked against the announced size and pinned SHA-256 checksums,
  and a truncated or empty cached file is downloaded again. Once cached, nothing is downloaded again.
- Labels are generic ("Speaker 1", "Speaker 2", numbered by first appearance), not names, and are not comparable
  between files.
- Overlapping speech is assigned to a single speaker, and very short turns may be misattributed.
- Identification takes roughly a tenth of the audio's duration on a 12-core CPU (about 3.5 minutes for a 35-minute
  recording), on top of transcription. Every worker thread holds its own diarizer.
- Live mode does not support it (`speech2note live --speakers` explains this), and the Live tab has no such option.
- `speech2note info` shows whether the extra is installed and the models are cached.

</details>

## Desktop app

A PySide6 window wraps the same engine and always uses the bundled turbo model (there is no model choice; the System
tab shows which model is used and whether it is bundled, cached or downloaded on first use): a **Files** tab (drag and drop files or folders, a language per file, mixed
languages and speaker options, per-file status, progress, double-click a finished row to open its note), a **Live** tab (microphone picker, level meter, transcript as it
arrives) and a **System** tab (detected hardware and auto-chosen settings). Settings are remembered between runs.

```bash
pip install -e ".[gui,live,speakers]"
speech2note-gui              # or: python -m speech2note.gui
```

**Installers** (built by the GitHub Actions workflow `build-desktop.yml`, about 1.2 GB each because they contain the
turbo model quantised to int8 and the speaker models, so they run fully offline): `Speech2Note-Setup.exe` for Windows,
`Speech2Note.dmg` for macOS and a `.tar.gz` for Linux. They are unsigned, so Windows SmartScreen and macOS Gatekeeper
ask for confirmation on first start. Details and local builds: [packaging/README.md](packaging/README.md).

The app looks for bundled models in its own `models/` folder. When running from source you can point
`SPEECH2NOTE_MODELS_DIR` at a folder with the same layout (`whisper/turbo/`, `diarization/`) to use pre-fetched models;
they win over the cache and downloads and are never written to.

Build locally (needs `pip install -e ".[gui,live,speakers]" pyinstaller transformers torch`):

```bash
python packaging/fetch_models.py && pyinstaller packaging/speech2note-gui.spec
```

<details>
<summary>Desktop troubleshooting</summary>

- **"Could not load the Qt platform plugin xcb" on Linux**: install `libxcb-cursor0` (`sudo apt install libxcb-cursor0`),
  which Qt 6.5 and newer require.
- **The Live tab says the microphone is unavailable**: install the `[live]` extra and PortAudio (see Installation).
- **Headless check**: `QT_QPA_PLATFORM=offscreen speech2note-gui --smoke-test` opens the window and exits.

</details>

## Supported formats

Directories are scanned for these extensions, case-insensitively, skipping hidden files:

- Audio: `mp3 wav flac ogg opus m4a aac wma aiff aif amr webm mka`
- Video: `mp4 mkv mov avi webm m4v` (the audio track is used)

Files named explicitly are accepted whatever their extension and the format is detected from the content. Any channel
count and sample rate is converted to mono 16 kHz. With several audio streams, the first is used. Files that are
empty, corrupt or have no audio stream are reported as errors for that file only.

## Output example

```markdown
# Transcript: interview.mp3
- **Date:** 2026-11-23 14:02
- **Model:** small (cpu, int8)
- **Language:** en
- **Duration:** 00:12:34

## Transcript

**[00:00:03]** Good morning, let's get started.

**[00:00:09]** The first question is about...
```

A recording without speech yields `_No speech detected in the recording._`. Markdown special characters in the
transcript are escaped so the text cannot break the note's formatting.

<details>
<summary>Troubleshooting</summary>

- **"Live mode requires the sounddevice package and the PortAudio library"**: install the `[live]` extra and the
  PortAudio package for your OS (see Installation).
- **Hugging Face Hub rate-limit or unauthenticated-request warning**: the model download works without a token, but
  you can set the `HF_TOKEN` environment variable to a read token to avoid throttling.
- **Where are models stored?** The desktop installers keep theirs in the app folder. Otherwise, in the Hugging Face cache, `~/.cache/huggingface/hub` by default; override it with
  `HF_HOME` or `HF_HUB_CACHE`. Pass a local directory to `--model` to use a model you downloaded yourself.
- **CUDA errors**: run `speech2note info` to see what was detected, or force the CPU with `--device cpu`.

</details>

## Development and tests

```bash
pip install -e ".[gui,live,speakers,dev]"
pytest              # fast suite, uses fake transcribers and needs no model
pytest -m slow      # end-to-end tests that download and run the real tiny model
```

Source is in `src/speech2note/`: `config`, `hardware`, `planning`, `engine`, `audio`, `devices`, `markdown_writer`, `batch`, `live`, `cli`, and `gui/`
(a thin Qt layer: tabs plus `workers.py`, which turns core callbacks into Qt signals).
The transcriber factory, probe function, audio source and voice activity detector are injected, so the logic is
testable without a model or microphone.
