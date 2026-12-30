---
name: minimal-notes
description: Keep a study note minimal in content and design. Use before writing or rendering a note with transcript-notes, and whenever a note, its PDF or its diagrams feel crowded, long or decorated. Picks the smallest set of sections, boxes and diagrams that still covers the material, and sets the monochrome PDF and diagram style.
license: MIT
metadata:
  version: "1.0.0"
  source: "Adapted from ui-skills-root by ibelick (MIT): its routing protocol, now applied to the parts of a note instead of UI skills."
---

# Minimal notes

The reader should get the material with the fewest elements on the page. Every section, box, table,
diagram and colour has to earn its place. When two elements say the same thing, keep the clearer one.

## Protocol

Run this before writing the note and once more on the finished draft.

1. List what the material needs: the concepts, the confusable pairs, the numbers to remember, the gaps.
2. For each need, pick the smallest element that carries it: a sentence, a list, one table, one box or one
   diagram, in that order of preference.
3. Remove every element that repeats another one. Typical repeats: key takeaways and a cram sheet, a
   comparison table and a diagram of the same decision, a glossary entry and the box that already
   explains the term, a closing paragraph that restates the box above it.
4. Check the budget below. Over budget, cut the weakest element, never the facts the reader needs.

## Content budget

| Element | Budget |
|---|---|
| Summary at the top | the source box with "In one sentence" only, no separate key-takeaways list |
| Gaps in the material | at most 4 one-line bullets, or no section when there are none |
| Whole note | at most 2,500 words without the sources, less for a short recording |
| Topic sections | 4 to 8, each opening with its point |
| Concept boxes | one per real question or hard concept, at most 8 (join related questions), each 4 to 8 lines, with a table or display formula up to 14 |
| Tables | only for comparisons and lists of values, at most one per section, not counting a table inside a box |
| Diagrams | 0 or 1, only where prose and a table both fail (a flow with several sources or a loop). Never a diagram of what a table already shows. |
| Self-test | at most 6 questions across the three depths, answers one line each |
| Cram sheet | at most 12 items, it replaces the key takeaways |
| Sources | at most 20, one source may support several claims |
| Glossary | only terms the note uses but never explains, otherwise no glossary |

Prefer 1 element per need. Use 2 only when the need has two clear angles. Never use 3.

## Design

The PDF and the diagrams are monochrome and quiet. `transcript-notes/scripts/md_to_pdf.py` already
renders this style. Keep these rules when changing it or drawing diagrams.

- **Colour:** near-black text (`#1a1a1a`), grey for secondary text (`#6b6b6b`), light grey lines
  (`#e5e5e5`). No coloured headings, no tinted backgrounds, no accent colours in the note.
- **Type:** one sans-serif family (Geist) in the text, tables and diagrams, body 10.5pt with line height 1.55.
  Tables, the source box and the sources are 9.5pt, captions 9pt, nothing in a diagram under 8pt. Headings
  differ by size and weight only: title 20pt, section 14pt semibold. No underlines or rules under headings.
- **Space:** whitespace separates sections, not lines or boxes. Generous margins (20mm).
- **Boxes:** a concept box is a thin grey rule on the left with no fill and no rounded corners.
- **Tables:** horizontal hairlines only, header in semibold without a fill, no vertical borders.
- **Diagrams:** `transcript-notes/assets/diagram-template.html`: white paper, ink and muted greys, emphasis from
  stroke weight, not colour, drawn 640px wide so it prints 1:1. No card background around the figure.
- **No decoration:** no emoji, icons, badges, drop shadows or gradients.

## Checks

- Does every element carry something no other element carries?
- Is the note inside the content budget?
- Is the PDF free of colour except the grey scale?
