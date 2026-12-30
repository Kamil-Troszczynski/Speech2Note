---
name: transcript-notes
description: Turn recordings and speech transcripts into verified study notes in Markdown and PDF. Transcribes audio or video from input/ with the speech2note CLI, organises the transcript by concept, verifies every explanation against web sources, writes in the transcript's language with LaTeX formulas, builds the study parts (plain-then-formal explanations, confusable pairs, self-test questions, cram sheet, gaps) with the study-notes-synthesizer skill, keeps the note minimal in content and design with the minimal-notes skill, draws diagrams with the diagram-design skill and edits the prose with the humanizer skill. Use whenever the user hands over a recording or a transcript ("transkrypcja") and wants notes, a summary, "notatki", a study sheet or lecture notes, or a cleaned-up version of a conversation, podcast, interview, lecture or meeting, even without saying "notes" (e.g. "zrób z tego coś czytelnego", "make sense of this recording").
---

# Transcript → clean notes

A transcript is linear, repetitive and full of filler, and speech-to-text mishears exactly the words that
matter most (names, jargon, acronyms). The goal is a note someone can study from a week later without the
recording: organised by topic, checked against reliable sources, with the questions people asked turned
into clear explanations.

## The script

`s2n.py` runs every mechanical step:

```bash
python3 <this-skill>/scripts/s2n.py status                     # recordings, transcripts, notes
python3 <this-skill>/scripts/s2n.py transcribe input/<file>    # step 0
python3 <this-skill>/scripts/s2n.py read transcripts/<file>    # step 1
python3 <this-skill>/scripts/s2n.py diagrams <folder>/*.html   # step 4b
python3 <this-skill>/scripts/s2n.py note output/<note>.md      # steps 4c and 5
```

It prints one JSON object with an `ok` key; read that, not the log on stderr. Exit code 0 is ok, 1 means
the `problems` (or a file's `error`) need fixing, 2 means it could not run (`error`). It works from any
folder and creates its own environment, so do not install packages or look for a virtual environment.
Start with `status` when the user gives no exact path, and to see whether a recording already has a transcript.

| Folder | Holds |
|---|---|
| `input/` | recordings and videos; never write here |
| `transcripts/` | transcripts; only `transcribe` writes here |
| `output/` | the note's `.md` and `.pdf`, and its `<note-name>-diagrams/` folder |

Outside this project (no such folders), save the note next to the transcript.

## Workflow

### 0. Transcribe (when given audio or video)

Run `transcribe` before anything else. Add `--speakers` for conversations, interviews and meetings, and
`--languages en,pl` when the user says the recording mixes languages; otherwise the language is detected.
Run it in the background and wait for it to finish rather than polling. Tell the user the transcript's path,
then read the `read` file from the same JSON (step 1).

The model is `small`, which needs roughly a tenth of the recording's length on a 6-core CPU. Add
`--model turbo` **only when the user asks for it** ("użyj turbo", "dokładniejszy model"), never on your own:
it mishears fewer words but takes twice as long, and four times as long with `--languages`. Misheard words
are otherwise fixed from context and research (steps 2 and 3).

### 1. Read the transcript(s)

Run `read` on every transcript the user passed (`transcribe` has already done it) and read each `read.path`
completely. It is a shorter copy with the same words: short segments are joined into paragraphs, each
starting with `[minutes:seconds]`, then the speaker (`S2`) and, where it changes, the language (`en`). Use
the original only to find an exact time. Other text formats come back unchanged (`"compact": false`); read a
PDF or DOCX transcript directly, without this command. A transcript named without a path is in `transcripts/`.

Several files: one combined note if they are parts of one event or topic, otherwise one note per file. Say
which you chose.

### 2. Map the conversation before writing

Build a private outline (do not output it):

- **Topics:** the 3–8 main subjects, in a logical order.
- **Key terms:** concepts, names, tools, acronyms, numbers, dates.
- **Questions:** every genuine question a speaker asked, also indirect ones ("I never understood how X
  works"). Skip rhetorical and conversational ones ("okay?", "can you repeat that?").
- **Claims:** statements of fact to verify.
- **Decisions and open issues:** only if there are any, as facts ("the team chose X"), never as tasks.
- **Likely transcription errors:** words that look misheard ("lama index" → LlamaIndex) or make no sense in
  context. Context plus research usually reveals the intended term.

### 3. Research and verify every explanation

The conversation is the starting point, not the limit. No explanation enters the note until it has been
checked against sources: every concept box and every other factual claim.

1. **Draft first, without sources:** what the conversation said and what you would answer, as a list of
   separate, checkable claims (a definition, a mechanism, a formula, a number, a date). Add the suspected
   transcription errors, and the one or two pieces of context that make a topic click (what problem it
   solves, how it compares).
2. **Search and read.** Read the page itself, since search snippets are often wrong or outdated. Prefer
   primary and authoritative sources: official documentation, standards, papers, university pages,
   reputable encyclopaedias. A 30–60 minute conversation needs roughly 5–15 searches, spent on the concepts
   that carry the note.
   - **Two independent sources** where an error would change the note: numbers, dates, formulas and worked
     examples, claims that contradict a speaker, facts about companies, products, people or prices, and
     anything the first source states ambiguously.
   - **One authoritative source** for a standard textbook definition or mechanism that it states plainly.
   - A further source whenever two disagree.
3. **Compare claim by claim** in a table: claim, what the conversation said, source A, source B, verdict.
   Verdicts: **confirmed**; **corrected** (sources agree with each other, not with the draft or the
   speaker); **disputed** (sources disagree); **unverified** (no reliable source).
4. **Analyse.** If a correction is only a difference of convention (e.g. confusion-matrix orientation), the
   note states both conventions as facts. For a disputed claim read a third or the primary source; if the
   disagreement stays, write "sources differ: …". Cut unverified claims, or keep an essential one marked as
   not verified. Recompute worked examples.
5. **Write from the table:** only confirmed and corrected claims, each cited `[n]` to the most reliable
   source that confirmed it. A speaker's explanation that the sources confirm may cite the recording as well,
   but the recording alone never counts as verification.

When research contradicts a speaker, the note carries only the verified fact: no "⚠️ In the conversation: …"
and no "it was said that…, but actually…", anywhere. Corrections go in the final report (step 6).

**Keep the reading cheap**, since it is most of a note's token cost. Delegate steps 2 and 3 to **one**
research subagent on a smaller model (Sonnet); use two only for roughly 40+ claims when time matters more
than cost. Give it the claim list and the source rules above, tell it to ask WebFetch one narrow question
per page, and ask for the table only, with one short line per source (title, URL, what it says). Do steps 4
and 5 yourself. Keep the table in the working context: never write it to a file.

Without web access, write from the transcript and your own knowledge, and state at the top of the note that
it was not verified online.

### 4. Write the notes

Read `references/notes-template.md` and follow its structure. Read the **minimal-notes** skill
(`skills/minimal-notes/`) and run its protocol: the smallest set of sections, boxes, tables and diagrams
that covers the material. Its content budget wins over any other count here. Do not pad.

- **A record, not a plan.** No "Next steps", "What to prepare", "Action items", "Recommendations" or "To do"
  sections, no checklists (`- [ ]`) and no advice to the reader ("prepare…", "make sure you…") anywhere,
  including the cram sheet. Self-test questions with answers are study material and are allowed.
- **The language of the transcript**, for everything the reader sees: title, translated section headings,
  boxes, table headers, diagram labels, captions, alt text. For a mixed transcript use the language of most
  of the conversation. Only established technical terms stay in English where practitioners say them that
  way ("overfitting" in a Polish note), and source titles keep their original language. Another language
  only if the user asks.
- **By topic, not by time.** Merge everything said about a topic, wherever it came up.
- **Questions become concept boxes** titled with the concept, not the question: a one-sentence answer, then
  the explanation, combining the conversation with research. A box holds only its bold heading and the
  explanation: no "asked by … at 12:03", no who-asked, no timestamp.
- **A box never crosses a page break** in the PDF, so a long one leaves a gap. Keep it to about 40% of an A4
  page: at most 10–14 lines (minimal-notes aims for fewer) with one table *or* one display formula. Get there by cutting, not by moving content
  out. Prefer inline formulas; diagrams go after the box, never inside.
- **Clean language.** No filler, no "Speaker 1 said that…", no timestamps in the body, no repetition. Short
  paragraphs, bullets for real lists, tables for comparisons. Bold only the few terms a reader must
  remember, at first appearance; never every list item. Replace misheard terms silently.
- **Math in LaTeX:** every formula, symbol and calculation, `$…$` inline or `$$…$$` on its own line (in a
  box: `> $$…$$` with an empty `>` line before and after), `\text{…}` for words. No plain-text formulas
  with `·`, `/` and `≈`.
- **Diagrams sparingly:** zero or one per note, only where structure is hard to convey in prose (a process,
  hierarchy, architecture, cause-and-effect chain, timeline), never for what a table already shows. Embed it
  as `![<one-line caption>](<note-name>-diagrams/<slug>.svg)` on its own line right after what it
  illustrates; the alt text becomes the caption.
- **Sources** at the end, numbered, cited inline as [1], [2]: only the most reliable source for each claim
  the note uses, each cited at least once. Leave out sources that were read but not relied on.
- **The recording is a source too** wherever the note uses a speaker's explanation. Name it by event and
  topic, never with a timestamp: `Recording: <name of the course, lecture, interview or meeting>,
  explanation of <topic>`. One entry per topic, or one entry naming the topics.

### 4a. Study parts (study-notes-synthesizer)

Read the **study-notes-synthesizer** skill (`skills/study-notes-synthesizer/`) and apply it with these
settings, without stopping to ask:

- **Inputs:** the transcript is the material. Do not ask for the course, exam format or weak spots; use what
  the user or the recording says. If the user named weak spots, the note starts with them.
- **Order:** by concept dependency (what a concept builds on comes first).
- **Plain first, then formal:** each box opens in plain language, then gives the cited formal definition in a
  paragraph starting with the translated word "Formally:" ("Formalnie:"). No labels like "Plainly:" or
  "Builds on:"; say what a concept builds on in a sentence when it helps.
- **Confusable pairs:** one box or table that contrasts them point by point.
- **Gaps** ("Luki w materiale"): right after the source box, at most 4 one-line bullets: topics the recording
  announced, started or postponed but did not cover enough to study from, and passages the transcript lost.
  Facts about the recording, never advice or invented material. A gap that research filled is not a gap. An
  empty list must be earned.
- **Self-test:** at most 6 questions, before the glossary, at three depths: recall, application (a short
  case), "why X, not Y". All answerable from the note. Short answers in a separate section after them, each
  with the section or `[n]` it rests on.
- **Cram sheet:** after the answers, at most 12 telegraphic, high-yield items (numbers, thresholds,
  deadlines, who is responsible for what). It replaces "Key takeaways".
- **Form:** no emoji, no checklists.

### 4b. Diagrams (diagram-design)

Invoke the **diagram-design** skill (or read its `SKILL.md`, in `skills/diagram-design/` or
wherever the user's skills live) and follow its workflow with
these settings, without stopping to ask:

- **Style:** the monochrome skin from minimal-notes (white paper, ink `#1a1a1a`, greys `#6b6b6b`, accent set
  to the ink colour, emphasis by stroke weight), unless the user asked for a brand. No caption inside the
  diagram.
- **Type:** pick from its visual-type guide (§3) and load that type's reference before drawing. A causal
  graph is a Flowchart with orthogonal elbows.
- **Size:** `fit` with a viewBox **720px wide**, height as needed on the 4px grid (it prints near 1:1).
  `node-name` 13px, `sublabel` 10px.
- **Labels** in the note's language; arrow labels all caps, at most 14 characters.
- **Budget:** at most 9 nodes, 12 arrows, accent on 2 elements. Above it, split the idea or use a table.
- **Formulas** are LaTeX: an ordinary `<text>` with `data-tex`, whose text is the plain fallback and whose
  position and size place the formula. Use font-size 12 for formula sublabels:

  ```html
  <text class="sublabel" x="316" y="82" font-size="12" data-tex-color="#6b6b6b"
        data-tex="r_i = y_i - F_{m-1}(x_i)">r = y - F(x)</text>
  ```

Then, for the note's diagrams:

1. Write each as self-contained HTML from diagram-design's `assets/template.html`:
   `<note-name>-diagrams/<slug>.html` in the folder of the note, normally `output/` (short kebab-case slug, also used in the `<title>`/`<desc>` ids).
   Keep it afterwards: it is the editable original.
2. Run `s2n.py diagrams` on all of them. It typesets formulas, checks labels and geometry, renders a preview
   and exports the `.svg` only when there are no problems. It can be re-run after edits.
3. Fix `problems` and re-run until `ok` is true. A label must stay 6px from the sides of its node, 3px from
   its top and bottom, and inside its diamond, label mask and the viewBox. Widen the box or shorten the
   label, never shrink the font. Pills (rx ≥ 16) lose rx/2 of width at each end, a formula is usually wider
   than its fallback, and a type tag needs 16px of height for 8px text.
4. Open the `preview` PNG and fix any defect from diagram-design's §10 (clipped text, labels away from their
   connector, crossings, uneven gaps). At most two rounds, each followed by step 2.

If diagram-design or its dependencies are unavailable, use a Mermaid block (see the template, "Mermaid
fallback") and say so in the report.

### 4c. Edit the prose (humanizer, mandatory)

Run the **humanizer** skill on the finished Markdown every time; writing "in its style" while drafting does
not replace it. Invoke it (or read `skills/humanizer/SKILL.md`) in **file mode**, and write only its final
text back to the file. Settings:

- **Voice:** neutral and plain, no added opinions or reactions.
- **Plain language first:** apply its section G (§27 to §31) to every paragraph, box and table cell. The
  answer first, a verb instead of a noun phrase ("sprawdza", not "dokonuje weryfikacji"), common words
  instead of urzędowy styl ("że", not "iż"), one idea per sentence, no sentence over 30 words. Facts are
  stated, not framed: no "warto zauważyć", "należy podkreślić", "wykładowczyni zwraca uwagę, że". Name the
  speaker only for their own practice or opinion. Legal and technical terms stay; explain a hard one once.
- **Facts are frozen:** every fact, name, number, formula, date, citation and link survives. Check the edited
  text against the original before writing it.
- **Structure stays:** headings, source box, `> [!NOTE]` boxes with their bold title, tables, the glossary's
  bold terms, sources, image lines. Code, LaTeX, paths, link targets and diagram files are unchanged.
- **Punctuation:** no semicolons and no em, en, double or spaced hyphens as dashes. Split the sentence, or
  use a comma, colon, period or parentheses.
- **Language:** the patterns apply to any language; edit Polish notes for the Polish equivalents.

### 5. Save as Markdown and PDF

Save the note as `output/<transcript-name>-notes.md`, unless the user asked for another place. Never
overwrite an existing note silently: use `-notes-2.md` or ask. Both formats are always delivered, and the PDF
is always rendered from that file, never written separately.

1. Run `s2n.py note` on it. With `"stage": "prose"` it lists semicolons, dashes and sentences over 30 words
   by line, and makes no PDF until they are fixed. Split a long sentence or turn its conditions into a short
   list, without dropping any. After that it renders the PDF.
2. Fix `problems` and re-run until `ok` is true. A box that "takes N% of a page" is over the 40% budget and
   one that "will be cut" is taller than a page: condense both. A "LaTeX error" is a broken formula,
   and a missing image is a wrong path or a diagram that was not exported.
3. Look at the PDF: diagrams and formulas rendered and readable, monochrome, no large gaps.

If the PDF cannot be produced, deliver the Markdown, say why, and give the command to make it later.

### 6. Report

Briefly tell the user: where the two files and the diagrams folder are, the diagram types, the main topics,
how many questions became concept boxes, the verification result (claims confirmed, corrected, disputed or
cut, and from how many sources), where research corrected a speaker, the transcription errors you fixed, and
what you could not verify. None of this goes in the note.

## Before you finish

The script checks punctuation, sentence length (not in tables), box size and diagram labels. Check the rest
yourself:

- Every genuine question is answered in a concept box, and someone who missed the conversation would
  understand every section.
- The whole note is in the transcript's language, and nothing in it repeats another element.
- Every claim was verified (step 3) and cited, and every listed source is used.
- The study parts are all there (step 4a), and there is no to-do content, timestamp, speaker narration or
  correction remark.
- Humanizer ran on the finished file and no fact, number or citation was lost.
