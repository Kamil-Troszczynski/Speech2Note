# Speech2Note

Offline speech-to-text for recordings and your voice, plus Claude skills that turn the transcripts into
verified study notes in Markdown and PDF format.

![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-555555?style=flat-square)

There is no desktop app: everything starts from a Claude skill. You put a recording in `input/`, ask Claude
for notes, and the `transcript-notes` skill runs the `speech2note` command-line tool to transcribe it, then
writes the note.

Recognition runs locally with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and the Whisper
**small** model on CPU or an NVIDIA GPU, so audio is never uploaded. Decoding goes through PyAV, so no system
ffmpeg is needed.

## How the project works

<img src="assets/architecture.svg" width="1152" alt="Speech2Note architecture: a recording in input/ goes through the speech2note package (CLI, batch pool, Whisper, optional speakers, Markdown writer) into transcripts/, and the transcript-notes skill writes the note to output/">

| Folder | Holds | Written by |
|---|---|---|
| `input/` | recordings and videos (`.m4a`, `.mp3`, `.wav`, `.mp4`, …) | you |
| `transcripts/` | timestamped Markdown transcripts | `speech2note transcribe` |
| `output/` | finished notes: `.md`, `.pdf` and a `-diagrams/` folder | the `transcript-notes` skill |
| `skills/` | the Claude skills | part of the repository |
| `speech2note/` | the transcription engine and CLI (Python package) | part of the repository |

1. **Transcribe**: `speech2note transcribe input/<file> -o transcripts` writes `transcripts/<file>.md`
   (the skill runs this for you when you give it a recording).
2. **Write the note**: the `transcript-notes` skill reads the transcript, verifies every explanation
   against sources, writes the note in the transcript's language, builds the study parts with
   `study-notes-synthesizer`, keeps the note short and plain with `minimal-notes`, draws diagrams with `diagram-design`, edits the prose with `humanizer`,
   and renders the PDF. Its rules are in
   [skills/transcript-notes/SKILL.md](skills/transcript-notes/SKILL.md).

**Quick start (transcription only)**

```bash
cd speech2note
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
cd .. && speech2note transcribe input/interview.mp3 --language en   # writes transcripts/interview.md
```

## Skills

| Skill | Role |
|---|---|
| [`transcript-notes`](skills/transcript-notes/SKILL.md) | the main skill: transcript (or recording) → verified note in Markdown and PDF |
| [`diagram-design`](skills/diagram-design/SKILL.md) | diagrams as HTML/SVG, called by `transcript-notes` ([source](https://github.com/cathrynlavery/diagram-design), MIT) |
| [`study-notes-synthesizer`](skills/study-notes-synthesizer/SKILL.md) | study-guide structure (plain-then-formal, confusable pairs, self-tests, cram sheet, gaps), applied by `transcript-notes` ([source](https://github.com/mohitagw15856/pm-claude-skills), MIT) |
| [`minimal-notes`](skills/minimal-notes/SKILL.md) | content budget and monochrome design for notes, PDF and diagrams (routing idea from ui-skills-root by ibelick, MIT) |
| [`humanizer`](skills/humanizer/SKILL.md) | removes AI writing patterns, run on every note ([source](https://github.com/blader/humanizer), MIT) |

The note PDF needs `pip install markdown playwright && python -m playwright install chromium`. MathJax, Mermaid
and the diagram fonts are downloaded once into `~/.cache/transcript-notes/`.

## Transcription engine (`speech2note`)

### Features

- Batch mode: files and directories (subfolders included), many files at once on a worker pool.
- Languages and speakers: a language per file, mixed-language recordings, and dialogue output with speaker labels.
- Live mode: speak into the microphone and watch the transcript grow. Ctrl+C finishes cleanly.
- Hardware-aware defaults: CUDA with `float16` when a GPU is present, otherwise CPU with `int8`, and a worker pool
  sized from cores, free RAM and VRAM.
- Safe output: unique names for colliding inputs, atomic writes, UTF-8 and Markdown-escaped transcript text.
- One failed file never stops the rest of a batch.

### Installation

Requires Python 3.9 or newer. Run these in `speech2note/`. The first run downloads the default `small` model
(cached afterwards). To work fully offline, run `python packaging/fetch_models.py` once and point
`SPEECH2NOTE_MODELS_DIR` at `speech2note/packaging/models`: those models win over the cache and downloads.

```bash
pip install -e .              # batch mode: transcribe, info
pip install -e ".[live]"      # adds microphone support
pip install -e ".[speakers]"  # adds speaker identification
pip install -e ".[live,dev]"  # adds test tools
```

Live mode needs the PortAudio library:

| OS      | Command                                                          |
|---------|------------------------------------------------------------------|
| Linux   | `sudo apt install libportaudio2`                                 |
| macOS   | `brew install portaudio`                                         |
| Windows | Nothing to do, PortAudio is bundled with the `sounddevice` wheel |

**NVIDIA GPU (optional).** Install a current driver plus the CUDA 12 and cuDNN 9 libraries that faster-whisper
requires. Without them Speech2Note uses the CPU. If the model fails to start on the GPU, it falls back to the CPU
with a warning.

### Usage

```bash
# Transcribe files and directories into transcripts/ (use -o to change the directory)
speech2note transcribe input/interview.mp3 input/ --language en
speech2note transcribe input/ --workers 4 --model small --overwrite   # other sizes: --model

# Live transcription from the microphone (output defaults to transcripts/live_YYYYMMDD_HHMMSS.md)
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
| `--model` | all | `small` (default), `tiny`, `base`, `medium`, `large-v1/v2/v3`, `turbo`, `*.en` variants, `distil-*`, or a local model directory. Models other than `small` download on first use |
| `--language` | transcribe, live | Whisper language code such as `en` or `pl`, auto-detected when omitted. In `transcribe`, `file:pl` overrides it per file |
| `--device` | all | `auto` (default), `cpu` or `cuda` |
| `--compute-type` | transcribe, live | for example `int8` or `float16`, `auto` by default |
| `-o`, `--output-dir` | transcribe | output directory, `transcripts` by default |
| `--workers N` | transcribe | number of parallel workers, auto-sized when omitted |
| `--multilingual` | transcribe | detect the language of every segment (see Multiple languages) |
| `--languages en,pl` | transcribe | languages that occur in a recording, restricts detection to them and implies `--multilingual` |
| `--speakers` | transcribe | identify speakers (their number is detected automatically) and write a dialogue (needs the `[speakers]` extra) |
| `--overwrite` | transcribe, live | overwrite existing `.md` files instead of adding `_1`, `_2`, ... |
| `-o`, `--output` | live | output file |
| `--max-chunk-seconds` | live | force a cut after this much continuous speech (default 30) |
| `-v`, `--verbose` | all | debug logs and tracebacks |

</details>

### Multiple languages

Give each input its own language by appending `:<code>` to the path. Inputs without one use `--language` or are
auto-detected. A suffix on a directory applies to every file inside it.

```bash
speech2note transcribe lecture.mp3:pl podcast.mp3:en other.wav
speech2note transcribe interviews/:de --language en    # interviews/ is German, anything else English
```

The suffix is only read when the part before the last colon is an existing path and the suffix is a Whisper language
code of two or three letters, so Windows paths such as `C:\audio\talk.mp3` and file names containing colons are left
alone. Language codes are case-insensitive (`talk.mp3:PL`, `--languages EN,pl`). An unknown code on an existing path is
reported before anything starts. If the same file is given twice, the spelling with a language wins. Two different
languages for one file are an error.

For one recording that switches language, use `--multilingual`. If you know which languages occur, add
`--languages`. This is the most reliable setup:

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
   they fit one 30-second window and cutting longer ones into 30-second windows.
2. detects the language of each utterance on its own audio.
3. joins consecutive utterances of the same language into runs and transcribes each run in that language (timestamps
   are shifted to their place in the recording). Whisper always processes whole 30-second windows, so transcribing every
   short utterance on its own would be very slow.

Detection is damped so that accented speech is not mistaken for another language. Accented English, for example, is
often detected as Polish with a probability of only 0.5 to 0.7, while genuine switches score above 0.9. An utterance
therefore leaves the language in effect only when the detection probability reaches `SWITCH_CONFIDENCE` (0.85, in
`multilingual.py`). The first utterance needs `MIN_CONFIDENCE` (0.5), and utterances shorter than one second keep
the language in effect. With `--languages`, languages outside the list are dropped and the best listed one is used with
its raw probability. It is not renormalised, because that would inflate a language that merely beat a weak rival. If no
listed language has any probability, the language in effect is kept. This removes stray tags such as a third
language. The tag is printed only when the language changes.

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
- Without `--multilingual`, Whisper picks one language for the whole recording. Speech in another language may be
  dropped or garbled, and with the VAD filter the timestamps follow the speech Whisper kept.

</details>

### Speaker identification in dialogues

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
still labelled "Speaker 1". The number of speakers is always detected automatically.

<details>
<summary>How it works and limits</summary>

- The file is decoded once. Whisper runs with word timestamps, and a pyannote segmentation 3.0 model plus a WeSpeaker
  CAM++ speaker-embedding model (trained on VoxCeleb) find who speaks when. Each word goes to the speaker whose turn
  overlaps it most, segments are split where the speaker changes, and neighbouring text of the same speaker is merged.
  Turn boundaries are imprecise by a few hundred milliseconds, so a split is moved to the nearest sentence end within
  three words and one second of speech. A sentence end may be followed by a closing quote or bracket, and common
  abbreviations such as "Dr." or "np." do not count as one. Isolated one- or two-word blips between two runs of the same
  speaker are absorbed, but a complete one-word sentence such as "Yes." stays its own turn.
- Models (about 35 MB) download on first use into the user cache: `~/.cache/speech2note/diarization` on Linux
  (`$XDG_CACHE_HOME`), `~/Library/Caches/speech2note` on macOS, `%LOCALAPPDATA%\speech2note` on Windows. Set
  `SPEECH2NOTE_CACHE_DIR` to change it. Downloads are checked against the announced size and pinned SHA-256 checksums,
  and a truncated or empty cached file is fetched again. Intact cached models are never downloaded twice.
- Labels are generic ("Speaker 1", "Speaker 2", numbered by first appearance), not names, and are not comparable
  between files.
- Overlapping speech is assigned to a single speaker, and very short turns may be misattributed.
- Identification takes roughly a tenth of the audio's duration on a 12-core CPU (about 3.5 minutes for a 35-minute
  recording), on top of transcription. Every worker thread holds its own diarizer.
- Live mode does not support it (`speech2note live --speakers` explains this).
- `speech2note info` shows whether the extra is installed and the models are cached.

</details>

### Supported formats

Directories are scanned for these extensions, case-insensitively, skipping hidden files:

- Audio: `mp3 wav flac ogg opus m4a aac wma aiff aif amr webm mka`
- Video: `mp4 mkv mov avi webm m4v` (the audio track is used)

Files named explicitly are accepted whatever their extension and the format is detected from the content. Any channel
count and sample rate is converted to mono 16 kHz. With several audio streams, the first is used. Files that are
empty, corrupt or have no audio stream are reported as errors for that file only.

### Output example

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
transcript are escaped so the text cannot break the transcript's formatting.

<details>
<summary>Troubleshooting</summary>

- **"Live mode requires the sounddevice package and the PortAudio library"**: install the `[live]` extra and the
  PortAudio package for your OS (see Installation).
- **Hugging Face Hub rate-limit or unauthenticated-request warning**: the model download works without a token, but
  you can set the `HF_TOKEN` environment variable to a read token to avoid throttling.
- **Where are models stored?** In the Hugging Face cache, `~/.cache/huggingface/hub` by default. Override it with
  `HF_HOME` or `HF_HUB_CACHE`. Pass a local directory to `--model` to use a model you downloaded yourself, or set
  `SPEECH2NOTE_MODELS_DIR` (see Installation).
- **CUDA errors**: run `speech2note info` to see what was detected, or force the CPU with `--device cpu`.

</details>

## Development and tests

```bash
cd speech2note
pip install -e ".[live,speakers,dev]"
pytest              # fast suite, uses fake transcribers and needs no model
pytest -m slow      # end-to-end tests that download and run the real tiny model
ruff check src tests   # lint and import order
mypy                   # type check of src/
```

The transcriber factory, probe function, audio source and voice activity detector are injected, so the logic is
testable without a model or microphone.

### Code layout

The package is in `speech2note/src/speech2note/`. Each module has one job, and the dependencies point one way: from
the command line down to the data model.

| Layer | Modules | Job |
|---|---|---|
| Command line | `cli`, `planning` | parse arguments, pick device and workers, wire the parts together |
| Workflows | `batch`, `live` | run a batch of files on a thread pool, run a microphone session |
| Speech engine | `engine`, `multilingual`, `whisper_models` | the `Transcriber` protocol, the faster-whisper implementation, mixed-language runs, finding Whisper models |
| Speakers | `diarization`, `diarization_models`, `speakers`, `speaker_snapping` | who speaks when, and assigning words to speakers |
| Input | `inputs`, `audio`, `microphone`, `devices`, `chunking` | find media files, decode audio, read the microphone, cut speech into chunks |
| Output | `rendering`, `output` | Markdown text, then safe file names and writes |
| Shared | `transcript`, `config`, `languages`, `hardware`, `bundled`, `cache`, `exceptions` | data model, settings, language codes, hardware detection, the pre-fetched models folder, downloads, errors |

Where to extend:

- Another speech engine: implement the `Transcriber` protocol from `engine.py` and pass its factory to
  `BatchTranscriber` or `LiveSession`. faster-whisper is used only by `engine`, `multilingual` (its Silero speech
  detector) and `whisper_models` (model downloads), so the rest of the package does not change.
- Another output format: add a renderer next to `render_markdown` in `rendering.py`. `output.py` only writes text.
- Another audio source for live mode: implement `AudioSource` from `microphone.py`.
- A new command: add an `_add_<name>_command` function and a handler in `cli.py`.

The architecture diagram at the top lives in `assets/`: edit `architecture.html` when the flow or the modules change,
then export the `.svg` the README shows with `python3 scripts/export_svg.py <file>` from `skills/diagram-design/`.

The note scripts in `skills/transcript-notes/scripts/` are separate from the package: `md_to_pdf.py` renders a note,
`diagram_math.py` and `check_diagram_text.py` prepare and check diagrams, `check_prose.py` checks punctuation, and
`assets_cache.py`, `mathjax.py` and `fonts.py` hold what they share.
