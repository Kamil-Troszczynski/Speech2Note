"""Static copies of the diagram-design fonts, embedded into the PDF page as data URLs.

diagram-design SVGs import Geist, Geist Mono and Instrument Serif from Google Fonts, which serves them as
*variable* fonts. Chromium writes variable fonts into a PDF as Type 3 fonts, and several PDF viewers draw
Type 3 glyphs badly: letters come out clipped, smeared or mis-spaced. Static per-weight files (from
Fontsource, SIL Open Font License) are embedded as ordinary TrueType instead, so labels look the same in
every viewer. The files are downloaded once into ~/.cache/transcript-notes/fonts/.
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

from assets_cache import cached_download

URL = "https://cdn.jsdelivr.net/fontsource/fonts/{slug}@latest/{subset}-{weight}-{style}.woff2"

# (CSS family, Fontsource slug, weights, styles)
FAMILIES = [
    ("Geist", "geist", (400, 500, 600), ("normal",)),
    ("Geist Mono", "geist-mono", (400, 500, 600), ("normal",)),
    ("Instrument Serif", "instrument-serif", (400,), ("normal", "italic")),
]

# Fontsource's unicode ranges; latin-ext covers Polish and other Central European letters.
SUBSETS = {
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,"
             "U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
    "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,"
                 "U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,"
                 "U+A720-A7FF",
}


def _font_file(slug: str, subset: str, weight: int, style: str) -> Path | None:
    """The cached static font file, or None when it is not cached and cannot be downloaded."""
    url = URL.format(slug=slug, subset=subset, weight=weight, style=style)
    try:
        return cached_download(url, f"fonts/{slug}-{subset}-{weight}-{style}.woff2", timeout=60)
    except OSError:
        return None


def font_face_css() -> str | None:
    """@font-face rules for every diagram font, or None if any file is missing and cannot be fetched."""
    rules = []
    for family, slug, weights, styles in FAMILIES:
        for weight in weights:
            for style in styles:
                for subset, unicode_range in SUBSETS.items():
                    path = _font_file(slug, subset, weight, style)
                    if path is None:
                        print(f"Warning: could not get the static {family} font; diagram labels will use "
                              "the variable web font, which some PDF viewers draw badly.", file=sys.stderr)
                        return None
                    data = base64.b64encode(path.read_bytes()).decode("ascii")
                    rules.append(f"@font-face {{ font-family: '{family}'; font-style: {style}; "
                                 f"font-weight: {weight}; font-display: block; "
                                 f"src: url(data:font/woff2;base64,{data}) format('woff2'); "
                                 f"unicode-range: {unicode_range}; }}")
    return "\n".join(rules)
