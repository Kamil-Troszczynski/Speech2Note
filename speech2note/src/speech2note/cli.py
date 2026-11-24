"""Command-line interface: ``transcribe``, ``live`` and ``info``."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Callable, Optional, Sequence

from speech2note import __version__
from speech2note.audio import discover_files, parse_input_spec
from speech2note.batch import BatchReport, BatchTranscriber
from speech2note.config import DEVICES, BatchConfig, EngineConfig, LiveConfig, parse_language_list
from speech2note.diarization import DiarizerFactory, SherpaDiarizer, require_speaker_support
from speech2note.engine import TranscriberFactory, WhisperTranscriber
from speech2note.exceptions import ConfigError, InputError, Speech2NoteError
from speech2note.hardware import detect_hardware
from speech2note.planning import (
    DEFAULT_OUTPUT_DIR,
    plan_batch,
    plan_live,
    resolve_live_output,
    summarize_system,
)
from speech2note.live import LiveSession

EXIT_OK = 0
EXIT_FAILED_FILES = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="speech2note", description="Turn speech into Markdown notes (faster-whisper)."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    transcribe = commands.add_parser("transcribe", help="transcribe audio/video files")
    transcribe.add_argument(
        "paths", nargs="+",
        help="audio/video files or directories (scanned with subfolders); append :<lang> for a per-file language, e.g. talk.mp3:pl",
    )
    transcribe.add_argument("-o", "--output-dir", type=Path, default=Path(DEFAULT_OUTPUT_DIR),
                            help="output directory (default: notes)")
    transcribe.add_argument("--workers", type=int, help="number of parallel workers (default: auto)")
    transcribe.add_argument("--overwrite", action="store_true", help="overwrite existing .md files")
    transcribe.add_argument("--multilingual", action="store_true",
                            help="detect the language of every segment (recordings mixing languages)")
    transcribe.add_argument("--languages", default="",
                            help="comma-separated languages that occur in the recording, e.g. en,pl "
                                 "(restricts detection; implies --multilingual)")
    transcribe.add_argument("--speakers", action="store_true",
                            help="identify speakers and write the transcript as a dialogue")
    transcribe.add_argument("--num-speakers", type=int,
                            help="exact number of speakers (implies --speakers; default: auto)")
    _add_engine_options(transcribe)

    live = commands.add_parser("live", help="transcribe live from the microphone")
    live.add_argument("-o", "--output", type=Path, help="output .md file")
    live.add_argument("--max-chunk-seconds", type=float, default=LiveConfig.max_chunk_seconds,
                      help="force a cut after this many seconds of continuous speech")
    live.add_argument("--overwrite", action="store_true", help="overwrite an existing .md file")
    live.add_argument("--speakers", action="store_true", help="not supported in live mode")
    _add_engine_options(live)

    info = commands.add_parser("info", help="show detected hardware and the settings that would be used")
    info.add_argument("--model", default=EngineConfig.model_size)
    info.add_argument("--device", choices=DEVICES, default="auto")
    info.add_argument("-v", "--verbose", action="store_true")
    return parser


def _add_engine_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default=EngineConfig.model_size, help="model size or local model directory (default: small)")
    parser.add_argument("--language", help="language code, e.g. en (default: auto-detect)")
    parser.add_argument("--device", choices=DEVICES, default="auto", help="compute device (default: auto)")
    parser.add_argument("--compute-type", default="auto", help="e.g. int8, float16 (default: auto)")
    parser.add_argument("-v", "--verbose", action="store_true", help="verbose logs and tracebacks")


def configure_logging(verbose: bool) -> None:
    """Set up logging: progress at INFO for this package, everything at DEBUG with -v."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )
    logging.getLogger("speech2note").setLevel(logging.DEBUG if verbose else logging.INFO)


def _engine_config(args: argparse.Namespace) -> EngineConfig:
    return EngineConfig(
        model_size=args.model,
        device=args.device,
        compute_type=args.compute_type,
        language=args.language,
    )


def _factory(config: EngineConfig) -> TranscriberFactory:
    return lambda: WhisperTranscriber(config)


def _diarizer_factory(batch: BatchConfig) -> DiarizerFactory:
    require_speaker_support()
    return lambda: SherpaDiarizer(batch.num_speakers)


def run_transcribe(args: argparse.Namespace) -> int:
    """Handle ``speech2note transcribe``."""
    engine = _engine_config(args)
    specs = [parse_input_spec(text) for text in args.paths]
    files = discover_files(specs)
    batch = BatchConfig(
        inputs=list(files), output_dir=args.output_dir, workers=args.workers,
        overwrite=args.overwrite,
        file_languages={path: lang for path, lang in files.items() if lang},
        multilingual=args.multilingual, languages=parse_language_list(args.languages),
        speakers=args.speakers, num_speakers=args.num_speakers,
    )
    diarizer_factory = _diarizer_factory(batch) if batch.identify_speakers else None
    plan = plan_batch(engine, batch.workers, len(files), detect_hardware())
    resolved = plan.engine
    print(f"Files: {len(files)}, workers: {plan.workers}, device: {resolved.device} "
          f"({resolved.compute_type}), model: {resolved.model_size}")
    runner = BatchTranscriber(_factory(resolved), batch, plan.workers, resolved.model_size,
                              diarizer_factory=diarizer_factory)
    report = runner.run(list(files))
    _print_summary(report)
    return EXIT_FAILED_FILES if report.failures else EXIT_OK


def _print_summary(report: BatchReport) -> None:
    print("\nSummary:")
    for result in report.results:
        if result.ok:
            print(f"  OK     {result.path.name} -> {result.output_path} ({result.elapsed:.1f} s)")
        else:
            print(f"  FAILED {result.path.name}: {result.error}")
    print(f"Total: {len(report.successes)} OK, {len(report.failures)} failed.")


def run_live(args: argparse.Namespace) -> int:
    """Handle ``speech2note live``."""
    if args.speakers:
        raise ConfigError("Speaker identification is not supported in live mode.")
    engine = _engine_config(args)
    output = resolve_live_output(args.output, args.overwrite)
    config = LiveConfig(output=output, max_chunk_seconds=args.max_chunk_seconds)
    resolved = plan_live(engine, detect_hardware())
    session = LiveSession(config, _factory(resolved), resolved.model_size, resolved.language)
    print(f"Loading model {resolved.model_size} ({resolved.device}, {resolved.compute_type})...")
    try:
        session.run()
    except KeyboardInterrupt:
        print(f"\nStopped. Note saved to: {output}")
        return EXIT_INTERRUPTED
    return EXIT_OK


def run_info(args: argparse.Namespace) -> int:
    """Handle ``speech2note info``."""
    EngineConfig(model_size=args.model, device=args.device)  # validates the arguments
    summary = summarize_system(detect_hardware(), args.model, args.device)
    rows = summary.rows()
    width = max(len(label) for label, _ in rows) + 2
    for label, value in rows:
        print(f"{label + ':':<{width}}{value}")
    return EXIT_OK


_HANDLERS = {"transcribe": run_transcribe, "live": run_live, "info": run_info}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI and return the process exit code."""
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exit_request:
        code = exit_request.code
        return code if isinstance(code, int) else (EXIT_OK if code is None else EXIT_USAGE)
    configure_logging(args.verbose)
    handler: Callable[[argparse.Namespace], int] = _HANDLERS[args.command]
    try:
        return handler(args)
    except (ConfigError, InputError) as exc:
        return _report_error(exc, args.verbose, EXIT_USAGE)
    except Speech2NoteError as exc:
        return _report_error(exc, args.verbose, EXIT_FAILED_FILES)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return EXIT_INTERRUPTED


def _report_error(exc: Speech2NoteError, verbose: bool, code: int) -> int:
    logging.getLogger(__name__).debug("Error details", exc_info=verbose)
    print(f"Error: {exc}")
    return code
