#!/usr/bin/env python3
"""One entry point for the mechanical steps of the transcript-notes skill, made for Claude to run.

    python3 s2n.py status                                  # recordings, their transcripts, notes
    python3 s2n.py transcribe input/talk.m4a [--speakers] [--languages en,pl] [--language pl]
    python3 s2n.py read transcripts/talk.md                # shorter copy of a transcript, for reading
    python3 s2n.py diagrams output/x-notes-diagrams/*.html # typeset, check, preview PNG, export SVG
    python3 s2n.py note output/x-notes.md                  # check the prose, then render the PDF

Every command prints one JSON object on stdout, always with an "ok" key; progress goes to stderr. Exit
code: 0 ok, 1 something to fix (the JSON says what), 2 the command could not run. Start it with any
Python 3.9+, from any folder: it finds the right environment itself and creates it once if it is
missing. Relative paths are looked up in the current folder, then in the repository root.

It only runs the existing scripts in their documented order (they still work on their own) and shares
work between them: one browser for the diagram steps, independent checks in parallel.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILLS = SCRIPTS.parents[1]
ROOT = SKILLS.parent
ENGINE = ROOT / "speech2note"
DIAGRAM_SCRIPTS = SKILLS / "diagram-design" / "scripts"
NOTES_VENV = Path.home() / ".cache" / "transcript-notes" / "venv"
NOTES_PACKAGES = ["markdown", "playwright"]
REEXEC_FLAG = "S2N_IN_VENV"

# One paragraph of a speech2note transcript: **[00:12:03] Speaker 2:** *(en)* text
SEGMENT = re.compile(r"\*\*\[(\d+):(\d\d):(\d\d)\](?: Speaker ([^:*]+):)?\*\*(?: \*\((\w+)\)\*)?[ \t]*(.*)", re.DOTALL)
PARAGRAPH_CHARS = 700       # a merged paragraph ends at the first sentence end after this many characters
PARAGRAPH_MAX_CHARS = 1400  # ... or here, when the speech recognition left no sentence ends


class SetupError(Exception):
    """The command cannot run at all (missing environment, file or tool)."""


# --- Environments -----------------------------------------------------------------------------------

def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run_logged(command: list) -> None:
    """Run a setup command with its output on stderr, so stdout stays pure JSON."""
    print("+ " + " ".join(map(str, command)), file=sys.stderr)
    result = subprocess.run([str(c) for c in command], stdout=sys.stderr)
    if result.returncode:
        raise SetupError(f"setup command failed ({result.returncode}): {' '.join(map(str, command))}")


def create_venv(venv: Path, packages: list) -> Path:
    python = venv_python(venv)
    if not python.is_file():
        run_logged([sys.executable, "-m", "venv", venv])
    run_logged([python, "-m", "pip", "install", "-q", *packages])
    return python


def in_notes_environment(argv: list[str]) -> int | None:
    """Re-run this script in the notes venv if this Python lacks the packages; None when it has them."""
    if all(importlib.util.find_spec(name) for name in NOTES_PACKAGES):
        return None
    python = venv_python(NOTES_VENV)
    if not python.is_file() or os.environ.get(REEXEC_FLAG):
        python = create_venv(NOTES_VENV, NOTES_PACKAGES)
        if os.environ.get(REEXEC_FLAG):     # already in the venv: the packages are importable now
            importlib.invalidate_caches()
            return None
    return subprocess.run([str(python), __file__, *argv], env={**os.environ, REEXEC_FLAG: "1"}).returncode


def ensure_browser() -> None:
    """Install Playwright's Chromium if it is missing."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        installed = Path(playwright.chromium.executable_path).exists()
    if not installed:
        run_logged([sys.executable, "-m", "playwright", "install", "chromium"])


def engine_python() -> Path:
    python = venv_python(ENGINE / ".venv")
    if python.is_file():
        return python
    if not (ENGINE / "pyproject.toml").is_file():
        raise SetupError(f"the speech2note engine is not at {ENGINE}")
    return create_venv(ENGINE / ".venv", ["-e", f"{ENGINE}[speakers]"])


# --- Helpers ----------------------------------------------------------------------------------------

def resolve(text: str) -> str:
    """Make an input path absolute: from the current folder, else from the repository root.

    A ``:pl`` language suffix is kept. An unknown path is returned as given.
    """
    head, colon, code = text.rpartition(":")
    candidates = [(text, "")]
    if colon and re.fullmatch(r"[A-Za-z]{2,3}", code):
        candidates.append((head, f":{code}"))
    for name, suffix in candidates:
        for base in (Path.cwd(), ROOT):
            if name and (base / name).exists():
                return str((base / name).resolve()) + suffix
    return text


def existing_files(names: list[str]) -> list[Path]:
    paths = [Path(resolve(name)) for name in names]
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise SetupError(f"file not found: {', '.join(missing)}")
    return paths


def transcript_info(path: Path) -> dict:
    """The header of a speech2note transcript, plus its size (to plan how to read it)."""
    text = path.read_text(encoding="utf-8")
    header = text.split("\n## ", 1)[0]
    info = {"path": str(path), "lines": text.count("\n"), "chars": len(text)}
    title = re.search(r"^# Transcript: (.+)$", header, re.MULTILINE)
    if title:
        info["source"] = re.sub(r"\\(.)", r"\1", title.group(1)).strip()
    for key in ("Language", "Duration"):
        match = re.search(rf"^- \*\*{key}:\*\* (.+)$", header, re.MULTILINE)
        if match:
            info[key.lower()] = match.group(1)
    return info


def compact_transcript(text: str) -> str | None:
    """Merge the short segments of a transcript into paragraphs, with one timestamp per paragraph.

    A paragraph never mixes speakers or languages. Every word is kept, in order; None when the text is
    not a speech2note transcript.
    """
    header, separator, body = text.partition("\n## Transcript\n")
    blocks = [block.strip() for block in re.split(r"\n\s*\n", body) if block.strip()]
    if not separator or not blocks or not all(SEGMENT.fullmatch(block) for block in blocks):
        return None
    paragraphs: list[str] = []
    words: list[str] = []
    current = ""
    last_speaker = None
    for block in blocks:
        hours, minutes, seconds, speaker, language, spoken = SEGMENT.fullmatch(block).groups()
        spoken = " ".join(re.sub(r"\\([\\*_#|\[\]<>`+.\-])", r"\1", spoken).split())
        words += spoken.split()
        full = len(current) >= PARAGRAPH_MAX_CHARS or (
            len(current) >= PARAGRAPH_CHARS and current.endswith((".", "?", "!", "…")))
        if not current or full or speaker != last_speaker or language:
            if current:
                paragraphs.append(current)
            stamp = f"{int(hours) * 60 + int(minutes):02d}:{seconds}"
            current = f"[{stamp}{f' S{speaker}' if speaker else ''}{f' {language}' if language else ''}]"
        last_speaker = speaker
        current += f" {spoken}" if spoken else ""
    paragraphs.append(current)
    kept = " ".join(re.sub(r"^\[[^\]]*\]", "", paragraph) for paragraph in paragraphs).split()
    if kept != words:
        raise RuntimeError("the shorter transcript does not match the original; read the original")
    return f"{header.strip()}\n\n" + "\n".join(paragraphs) + "\n"


def reading_copy(path: Path) -> dict:
    """Write the shorter copy to a temporary folder; the transcript itself is never changed."""
    text = path.read_text(encoding="utf-8")
    compact = compact_transcript(text)
    if compact is None:
        return {"path": str(path), "lines": text.count("\n"), "chars": len(text), "compact": False}
    copy = Path(tempfile.mkdtemp(prefix="s2n-read-")) / path.name
    copy.write_text(compact, encoding="utf-8")
    return {"path": str(copy), "lines": compact.count("\n"), "chars": len(compact), "compact": True}


# --- Commands ---------------------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> dict:
    def visible(folder: str) -> list[Path]:
        path = ROOT / folder
        return sorted(p for p in path.rglob("*") if p.is_file() and not p.name.startswith(".")) \
            if path.is_dir() else []

    transcripts = [transcript_info(p) for p in visible("transcripts") if p.suffix == ".md"]
    recordings = [{"path": str(p), "transcripts": [t["path"] for t in transcripts if t.get("source") == p.name]}
                  for p in visible("input")]
    notes = [{"path": str(p), "pdf": p.with_suffix(".pdf").is_file()}
             for p in visible("output") if p.suffix == ".md"]
    return {"ok": True, "recordings": recordings, "transcripts": transcripts, "notes": notes}


def cmd_transcribe(args: argparse.Namespace) -> dict:
    output_dir = Path(args.output_dir).resolve() if args.output_dir else ROOT / "transcripts"
    command = [str(engine_python()), "-m", "speech2note", "transcribe",
               *map(resolve, args.paths), "-o", str(output_dir), "--json"]
    for name in ("language", "languages", "model"):
        value = getattr(args, name)
        if value:
            command += [f"--{name}", value]
    command += [f"--{name}" for name in ("speakers", "multilingual", "overwrite") if getattr(args, name)]
    result = subprocess.run(command, stdout=subprocess.PIPE, encoding="utf-8",
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        report = json.loads(result.stdout)
    except ValueError:
        raise SetupError(result.stdout.strip() or f"speech2note exited with code {result.returncode}") from None
    if "error" in report:
        raise SetupError(report["error"])
    for item in report["files"]:
        if item["output"]:
            transcript = Path(item.pop("output"))
            item["transcript"] = transcript_info(transcript)
            item["read"] = reading_copy(transcript)
    return {"ok": result.returncode == 0, **report}


def cmd_read(args: argparse.Namespace) -> dict:
    return {"ok": True, "files": [{"transcript": transcript_info(path), "read": reading_copy(path)}
                                  for path in existing_files(args.files)]}


def cmd_diagrams(args: argparse.Namespace) -> dict:
    from playwright.sync_api import sync_playwright

    import check_diagram_text
    import diagram_math
    from mathjax import load_mathjax

    files = existing_files(args.files)
    if not DIAGRAM_SCRIPTS.is_dir():
        raise SetupError(f"the diagram-design skill is not at {DIAGRAM_SCRIPTS.parent}")
    ensure_browser()
    preview_dir = Path(args.preview_dir) if args.preview_dir else Path(tempfile.mkdtemp(prefix="s2n-preview-"))
    preview_dir.mkdir(parents=True, exist_ok=True)
    problems: dict[Path, list[str]] = {path: [] for path in files}

    # 1. Typeset formulas first: every later step must see the final geometry.
    # 2. Measure labels in the same browser.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        with_math = [path for path in files if "data-tex=" in path.read_text(encoding="utf-8")]
        if with_math:
            page = browser.new_page()
            page.set_content("<!doctype html><html><body></body></html>")
            load_mathjax(page)
            for path in with_math:
                log = io.StringIO()
                with contextlib.redirect_stdout(sys.stderr), contextlib.redirect_stderr(log):
                    diagram_math.process(path, page)
                problems[path] += log.getvalue().splitlines()
        for path in files:
            problems[path] += check_diagram_text.find_problems(path, browser)
        browser.close()

    # 3. The diagram-design checks and the preview do not depend on each other.
    def diagram_script(name: str, *arguments: object) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(DIAGRAM_SCRIPTS / name), *map(str, arguments)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    previews = {path: preview_dir / f"{index}-{path.stem}.png" for index, path in enumerate(files, 1)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(path, name, pool.submit(diagram_script, name, *arguments)) for path in files
                for name, arguments in (("self_check.py", [path]), ("verify_geometry.py", [path]),
                                        ("export_png.py", [path, previews[path], 1]))]
        warnings: dict[Path, list[str]] = {path: [] for path in files}
        for path, name, job in jobs:
            done = job.result()
            lines = [f"{name}: {line.strip()}" for line in done.stdout.splitlines() if line.strip()]
            if done.returncode:
                problems[path] += lines or [f"{name}: exit code {done.returncode}"]
            elif name == "export_png.py":
                warnings[path] += lines

    # 4. Export only diagrams that passed.
    report = []
    for path in files:
        svg = None
        if not problems[path]:
            done = diagram_script("export_svg.py", path)
            if done.returncode:
                problems[path].append(f"export_svg.py: {done.stdout.strip()}")
            else:
                svg = str(path.with_suffix(".svg"))
        item = {"file": str(path), "ok": not problems[path], "problems": problems[path], "svg": svg,
                "preview": str(previews[path]) if previews[path].is_file() else None}
        if warnings[path]:
            item["warnings"] = warnings[path]
        report.append(item)
    return {"ok": all(item["ok"] for item in report), "diagrams": report}


def cmd_note(args: argparse.Namespace) -> dict:
    import check_prose
    import md_to_pdf

    note = existing_files([args.file])[0]
    text = note.read_text(encoding="utf-8")
    hits = check_prose.check(text) + check_prose.check_citations(text)
    if hits:    # both formats must carry the edited text, so there is no PDF until the prose is clean
        return {"ok": False, "stage": "prose", "pdf": None,
                "problems": [{"line": line, "issue": issue, "text": text} for line, issue, text in hits]}
    ensure_browser()
    pdf = note.with_suffix(".pdf")
    log = io.StringIO()
    with contextlib.redirect_stdout(sys.stderr), contextlib.redirect_stderr(log):
        code = md_to_pdf.main([str(note), "-o", str(pdf)])
    messages = [line for line in log.getvalue().splitlines() if line.strip()]
    # A missing static font only means a fallback font; everything else has to be fixed in the note.
    warnings = [line for line in messages if line.startswith("Warning: could not get the static")]
    problems = [line for line in messages if line not in warnings]
    report = {"ok": code == 0 and not problems, "stage": "pdf", "pdf": str(pdf), "problems": problems}
    if warnings:
        report["warnings"] = warnings
    preview = pdf_preview(pdf)
    if preview:
        report["preview"] = preview
    return report


def pdf_preview(pdf: Path) -> list[str]:
    """One PNG per page to look at, when poppler's pdftoppm is installed; otherwise none."""
    tool = shutil.which("pdftoppm")
    if not tool or not pdf.is_file():
        return []
    folder = Path(tempfile.mkdtemp(prefix="s2n-pages-"))
    subprocess.run([tool, "-r", "80", "-png", str(pdf), str(folder / "page")], stderr=subprocess.DEVNULL)
    return [str(page) for page in sorted(folder.glob("*.png"))]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="s2n.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    status = commands.add_parser("status", help="list recordings, transcripts and notes")
    status.set_defaults(handler=cmd_status, needs_notes_env=False)

    transcribe = commands.add_parser("transcribe", help="transcribe recordings into transcripts/")
    transcribe.add_argument("paths", nargs="+", help="files or folders; file:pl sets a language per file")
    transcribe.add_argument("-o", "--output-dir")
    transcribe.add_argument("--language")
    transcribe.add_argument("--languages")
    transcribe.add_argument("--model")
    for flag in ("--speakers", "--multilingual", "--overwrite"):
        transcribe.add_argument(flag, action="store_true")
    transcribe.set_defaults(handler=cmd_transcribe, needs_notes_env=False)

    read = commands.add_parser("read", help="make a shorter copy of transcripts, for reading")
    read.add_argument("files", nargs="+")
    read.set_defaults(handler=cmd_read, needs_notes_env=False)

    diagrams = commands.add_parser("diagrams", help="typeset, check, preview and export diagrams")
    diagrams.add_argument("files", nargs="+")
    diagrams.add_argument("--preview-dir", help="folder for the PNG previews (default: a new temporary one)")
    diagrams.set_defaults(handler=cmd_diagrams, needs_notes_env=True)

    note = commands.add_parser("note", help="check a note's prose and render its PDF")
    note.add_argument("file")
    note.set_defaults(handler=cmd_note, needs_notes_env=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.needs_notes_env:
            code = in_notes_environment(argv)
            if code is not None:
                return code
        report = args.handler(args)
        code = 0 if report["ok"] else 1
    except (Exception, SystemExit) as exc:   # the caller parses stdout, so failures are JSON as well
        detail = str(exc) if isinstance(exc, (SetupError, SystemExit)) else f"{type(exc).__name__}: {exc}"
        report, code = {"ok": False, "error": detail}, 2
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return code


if __name__ == "__main__":
    sys.exit(main())
