#!/usr/bin/env python3
"""Check a note's prose for punctuation the humanizer pass must remove.

Flags, outside code, LaTeX and link targets:
* semicolons (;)
* em and en dashes (— –), and double hyphens or a spaced hyphen used as a dash (" -- ", " - ")

    python check_prose.py notes.md      # prints each hit with its line number; exit code 1 if any

Run it after the humanizer pass (step 4b) and fix every hit by rewriting the sentence: split it, or use a
comma, colon, period or parentheses.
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
    (re.compile(r"[—–]"), "em/en dash"),
    (re.compile(r"\s--\s"), "double hyphen used as a dash"),
    (re.compile(r"(?<=\S) - (?=\S)"), "spaced hyphen used as a dash"),
]


def blank(match: re.Match) -> str:
    """Replace a protected span with spaces, keeping newlines so line numbers stay right."""
    return re.sub(r"[^\n]", " ", match.group(0))


def check(text: str) -> list[tuple[int, str, str]]:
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
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Flag semicolons and dashes in a note's prose.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        hits = check(path.read_text(encoding="utf-8"))
        if not hits:
            print(f"OK {path}")
            continue
        failed = True
        for number, name, context in hits:
            print(f"{path}:{number}: {name}: …{context}…")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
