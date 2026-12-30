"""Citation check of a note (skills/transcript-notes/scripts/check_prose.py)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "transcript-notes" / "scripts" / "check_prose.py"
SPEC = importlib.util.spec_from_file_location("check_prose", SCRIPT)
check_prose = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_prose)

NOTE = """# T

Fakt [1][2]. Wzór $x[7]$ i `a[8]`.

## Źródła

1. [Ustawa](https://example.org): art. 1
2. Nagranie: wykład
"""


def test_matching_citations_pass():
    assert check_prose.check_citations(NOTE) == []


def test_missing_and_unused_sources_are_reported():
    hits = check_prose.check_citations(NOTE.replace("[1][2]", "[1][3]"))

    assert [(name, label) for _, name, label in hits] == [
        ("citation without a source", "[3]"), ("source never cited", "[2]")]


def test_note_without_citations_is_left_alone():
    assert check_prose.check_citations("# T\n\nTekst.\n\n## Podsumowanie\n\n1. Punkt\n") == []


def test_dash_is_allowed_only_in_a_range_of_numbers():
    assert check_prose.check("Zwolnienie za lata 2026–2028.") == []
    for text in ("Rok – dwanaście miesięcy.", "Rok — dwanaście miesięcy.", "Lata 2026 – 2028.", "Lata 2026—2028."):
        assert [name for _, name, _ in check_prose.check(text)] == ["em/en dash"], text
