#!/usr/bin/env python3
"""Check a note's prose for punctuation the humanizer pass must remove.

Flags, outside code, LaTeX and link targets:
* semicolons (;)
* em and en dashes (— –), except an en dash in a range of numbers (2026–2028), and double hyphens or a spaced hyphen used as a dash (" -- ", " - ")
* citations [n] without an entry in the sources, and sources that are never cited
* sentences longer than --max-words words (default 30), the clearest sign of a note written the long
  way round (humanizer §28). Headings, tables, image lines and the last section (the sources list) are skipped.

    python check_prose.py notes.md      # prints each hit with its line number; exit code 1 if any

Run it after the humanizer pass (step 4c) and fix every hit by rewriting the sentence: split it, or use a
comma, colon, period or parentheses. Fix a long sentence by splitting it or moving its conditions into
a short list, without dropping any of them.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)
DISPLAY_MATH = re.compile(r"\$\$.+?\$\$", re.DOTALL)
INLINE_MATH = re.compile(r"(?<![\\$\w])\$(?=[^\s$])[^$\n]*?[^\s\\$]\$(?![\d$])")
CODE_SPAN = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
LINK_TARGET = re.compile(r"\]\([^)\s]*\)")
HTML = re.compile(r"<!--.*?-->|<[^>\n]+>", re.DOTALL)
URL = re.compile(r"https?://\S+")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
# Blockquote markers ("> ") and list markers ("- ", "* ", "1. ") at the start of a line are structure,
# not punctuation in the prose.
LINE_PREFIX = re.compile(r"^\s*(?:>\s?)*\s*(?:[-*+]|\d+[.)])?\s*")

PATTERNS = [
    (re.compile(r";"), "semicolon"),
    (re.compile(r"—|(?<!\d)–|–(?!\d)"), "em/en dash"),
    (re.compile(r"\s--\s"), "double hyphen used as a dash"),
    (re.compile(r"(?<=\S) - (?=\S)"), "spaced hyphen used as a dash"),
]


# A sentence ends at . ! ? or … followed by a space and a capital letter (or the end of the line), so
# abbreviations followed by a number ("art. 10", "ust. 1") do not split a sentence.
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[\[(\"„*]*[A-ZĄĆĘŁŃÓŚŹŻ])")
WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")
SKIP_LONG = re.compile(r"^\s*(?:#|\||!\[)")
MAX_WORDS = 30


def blank(match: re.Match) -> str:
    """Replace a protected span with spaces, keeping newlines so line numbers stay right."""
    return re.sub(r"[^\n]", " ", match.group(0))


def check(text: str, max_words: int = MAX_WORDS) -> list[tuple[int, str, str]]:
    original = text.splitlines()
    # The template ends with the sources list, whose entries are titles, not prose.
    last_section = max((i for i, line in enumerate(original, 1) if line.startswith("## ")), default=len(original) + 1)
    for pattern in (FENCE, DISPLAY_MATH, INLINE_MATH, CODE_SPAN, LINK_TARGET, HTML, URL):
        text = pattern.sub(blank, text)
    hits = []
    for number, line in enumerate(text.splitlines(), start=1):
        if TABLE_RULE.match(line):
            continue
        prefix = LINE_PREFIX.match(line).end()
        line = " " * prefix + line[prefix:]
        for pattern, name in PATTERNS:
            for match in pattern.finditer(line):
                start = max(0, match.start() - 30)
                hits.append((number, name, line[start:match.end() + 30].strip()))
        source = original[number - 1] if number <= len(original) else ""
        if max_words and number < last_section and not SKIP_LONG.match(source):
            for sentence in SENTENCE_END.split(line.strip()):
                words = WORD.findall(sentence)
                if len(words) > max_words:
                    hits.append((number, f"long sentence ({len(words)} words)", " ".join(words[:12])))
    return hits


CITATION = re.compile(r"\[(\d+)\](?!\()")
SOURCE = re.compile(r"^(\d+)\. ")


def check_citations(text: str) -> list[tuple[int, str, str]]:
    """Cited numbers missing from the sources (the last section, a numbered list) and sources never cited."""
    for pattern in (FENCE, DISPLAY_MATH, INLINE_MATH, CODE_SPAN):
        text = pattern.sub(blank, text)
    lines = text.splitlines()
    start = max((i for i, line in enumerate(lines, 1) if line.startswith("## ")), default=len(lines))
    sources = {int(m.group(1)): i for i, line in enumerate(lines, 1) if i > start and (m := SOURCE.match(line))}
    cited: dict[int, int] = {}
    for number, line in enumerate(lines[:start], 1):
        for match in CITATION.finditer(line):
            cited.setdefault(int(match.group(1)), number)
    if not cited:
        return []
    hits = [(line, "citation without a source", f"[{n}]") for n, line in cited.items() if n not in sources]
    return hits + [(line, "source never cited", f"[{n}]") for n, line in sources.items() if n not in cited]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Flag semicolons, dashes and overlong sentences in a note's prose.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--max-words", type=int, default=MAX_WORDS,
                        help=f"longest allowed sentence in words, 0 to skip the check (default {MAX_WORDS})")
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        text = path.read_text(encoding="utf-8")
        hits = check(text, args.max_words) + check_citations(text)
        if not hits:
            print(f"OK {path}")
            continue
        failed = True
        for number, name, context in hits:
            print(f"{path}:{number}: {name}: …{context}…")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
