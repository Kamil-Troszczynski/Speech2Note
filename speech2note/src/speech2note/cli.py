"""Command-line interface: ``transcribe``, ``live`` and ``info``."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence

from speech2note import __version__
from speech2note.batch import BatchReport, BatchTranscriber
from speech2note.config import (
    DEFAULT_MODEL,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_RECORDING_MODEL,
    DEVICES,
    BatchConfig,
    EngineConfig,
    LiveConfig,
)
from speech2note.diarization import DiarizerFactory, SherpaDiarizer, require_speaker_support
from speech2note.engine import TranscriberFactory, WhisperTranscriber
from speech2note.exceptions import ConfigError, InputError, Speech2NoteError
from speech2note.hardware import detect_hardware
from speech2note.inputs import discover_files, parse_input_spec
from speech2note.languages import parse_language_list
from speech2note.live import LiveSession
from speech2note.planning import plan_batch, plan_live, resolve_live_output, summarize_system

EXIT_OK = 0
EXIT_FAILED_FILES = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="speech2note", description="Turn speech into Markdown transcripts (faster-whisper)."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_transcribe_command(commands)
    _add_live_command(commands)
    _add_info_command(commands)
    return parser


def _add_transcribe_command(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = commands.add_parser("transcribe", help="transcribe audio/video files")
    parser.add_argument(
        "paths", nargs="+",
        help="audio/video files or directories (scanned with subfolders); "
             "append :<lang> for a per-file language, e.g. talk.mp3:pl",
    )
    parser.add_argument("-o", "--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
                        help=f"output directory (default: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("--workers", type=int, help="number of parallel workers (default: auto)")
    parser.add_argument("--overwrite", action="store_true", help="overwrite existing .md files")
    parser.add_argument("--multilingual", action="store_true",
                        help="detect the language of every segment (recordings mixing languages)")
    parser.add_argument("--languages", default="",
                        help="comma-separated languages that occur in the recording, e.g. en,pl "
                             "(restricts detection; implies --multilingual)")
    parser.add_argument("--speakers", action="store_true",
                        help="identify speakers and write the transcript as a dialogue")
    parser.add_argument("--json", action="store_true",
                        help="print the result as one JSON object instead of text (for scripts)")
    _add_engine_options(parser)


def _add_live_command(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = commands.add_parser("live", help="transcribe live from the microphone")
    parser.add_argument("-o", "--output", type=Path, help="output .md file")
    parser.add_argument("--max-chunk-seconds", type=float, default=LiveConfig.max_chunk_seconds,
                        help="force a cut after this many seconds of continuous speech")
    parser.add_argument("--overwrite", action="store_true", help="overwrite an existing .md file")
    parser.add_argument("--speakers", action="store_true", help="not supported in live mode")
    _add_engine_options(parser)


def _add_info_command(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = commands.add_parser("info", help="show detected hardware and the settings that would be used")
    _add_model_and_device_options(parser)
    _add_verbose_option(parser)


def _add_engine_options(parser: argparse.ArgumentParser) -> None:
    _add_model_and_device_options(parser)
    parser.add_argument("--language", help="language code, e.g. en (default: auto-detect)")
    parser.add_argument("--compute-type", default="auto", help="e.g. int8, float16 (default: auto)")
    _add_verbose_option(parser)


def _add_model_and_device_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model",
                        help="model size or local model directory "
                             f"(default: {DEFAULT_RECORDING_MODEL} for recordings, {DEFAULT_MODEL} for live "
                             "and mixed languages; downloaded on first use)")
    parser.add_argument("--device", choices=DEVICES, default="auto", help="compute device (default: auto)")


def _add_verbose_option(parser: argparse.ArgumentParser) -> None:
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


def _model(args: argparse.Namespace) -> str:
    """The requested model, else the default for this kind of run."""
    if args.model is not None:
        return str(args.model)
    mixed = getattr(args, "multilingual", False) or getattr(args, "languages", "")
    return DEFAULT_MODEL if args.command == "live" or mixed else DEFAULT_RECORDING_MODEL


def _engine_config(args: argparse.Namespace) -> EngineConfig:
    return EngineConfig(
        model_size=_model(args),
        device=args.device,
        compute_type=args.compute_type,
        language=args.language,
    )


def _factory(config: EngineConfig) -> TranscriberFactory:
    return lambda: WhisperTranscriber(config)


def _diarizer_factory() -> DiarizerFactory:
    require_speaker_support()
    return lambda: SherpaDiarizer()


def run_transcribe(args: argparse.Namespace) -> int:
    """Handle ``speech2note transcribe``."""
    engine = _engine_config(args)
    files = discover_files([parse_input_spec(text) for text in args.paths])
    batch = _batch_config(args, files)
    diarizer_factory = _diarizer_factory() if batch.speakers else None
    plan = plan_batch(engine, batch.workers, len(files), detect_hardware())
    resolved = plan.engine
    if not args.json:
        print(f"Files: {len(files)}, workers: {plan.workers}, device: {resolved.device} "
              f"({resolved.compute_type}), model: {resolved.model_size}")
    runner = BatchTranscriber(_factory(resolved), batch, plan.workers, resolved.model_size,
                              diarizer_factory=diarizer_factory)
    report = runner.run(list(files))
    if args.json:
        _print_json_report(report)
    else:
        _print_summary(report)
    return EXIT_FAILED_FILES if report.failures else EXIT_OK


def _batch_config(args: argparse.Namespace, files: Mapping[Path, Optional[str]]) -> BatchConfig:
    return BatchConfig(
        output_dir=args.output_dir,
        workers=args.workers,
        overwrite=args.overwrite,
        file_languages={path: language for path, language in files.items() if language},
        multilingual=args.multilingual,
        languages=parse_language_list(args.languages),
        speakers=args.speakers,
    )


def _print_summary(report: BatchReport) -> None:
    print("\nSummary:")
    for result in report.results:
        if result.ok:
            print(f"  OK     {result.path.name} -> {result.output_path} ({result.elapsed:.1f} s)")
        else:
            print(f"  FAILED {result.path.name}: {result.error}")
    print(f"Total: {len(report.successes)} OK, {len(report.failures)} failed.")


def _print_json_report(report: BatchReport) -> None:
    files = [
        {
            "input": str(result.path),
            "output": str(result.output_path) if result.output_path else None,
            "error": result.error,
            "seconds": round(result.elapsed, 1),
        }
        for result in report.results
    ]
    print(json.dumps({"files": files}, ensure_ascii=False))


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
        print(f"\nStopped. Transcript saved to: {output}")
        return EXIT_INTERRUPTED
    return EXIT_OK


def run_info(args: argparse.Namespace) -> int:
    """Handle ``speech2note info``."""
    EngineConfig(model_size=_model(args), device=args.device)  # validates the arguments
    summary = summarize_system(detect_hardware(), _model(args), args.device)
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
        return _report_error(exc, args, EXIT_USAGE)
    except Speech2NoteError as exc:
        return _report_error(exc, args, EXIT_FAILED_FILES)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return EXIT_INTERRUPTED


def _report_error(exc: Speech2NoteError, args: argparse.Namespace, code: int) -> int:
    logging.getLogger(__name__).debug("Error details", exc_info=args.verbose)
    if getattr(args, "json", False):
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
    else:
        print(f"Error: {exc}")
    return code
