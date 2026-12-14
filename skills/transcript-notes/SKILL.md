---
name: transcript-notes
description: Turn recordings and speech transcripts into verified study notes in Markdown and PDF. Transcribes audio or video from input/ with the speech2note CLI, organises the transcript by concept, verifies every explanation against web sources, writes in the transcript's language with LaTeX formulas, builds the study parts (plain-then-formal explanations, confusable pairs, self-test questions, cram sheet, gaps) with the study-notes-synthesizer skill, keeps the note minimal in content and design with the minimal-notes skill, draws diagrams with the diagram-design skill and edits the prose with the humanizer skill. Use whenever the user hands over a recording or a transcript ("transkrypcja") and wants notes, a summary, "notatki", a study sheet or lecture notes, or a cleaned-up version of a conversation, podcast, interview, lecture or meeting, even without saying "notes" (e.g. "zrób z tego coś czytelnego", "make sense of this recording").
---

# Transcript → clean notes

A transcript is a poor thing to learn from: it is linear, repetitive, full of filler, and speech-to-text
mishears exactly the words that matter most (names, jargon, acronyms). The goal of this skill is a note
someone can study from a week later without the recording: organised by topic rather than by time,
factually checked against reliable sources, with the questions people asked turned into clear explanations.

## Workflow

### 0. Transcribe a recording first (when given audio or video)

Speech2Note has no desktop app: this skill is the entry point. When the user gives a recording instead of a
transcript (a file in `input/`, or any audio/video file), transcribe it with the project's CLI before
anything else, from the repository root:

```bash
speech2note transcribe input/<file> -o transcripts                       # one language, auto-detected
speech2note transcribe input/<file> -o transcripts --languages en,pl     # recording mixes languages
speech2note transcribe input/<file> -o transcripts --speakers            # dialogue with speaker labels
```

- Use `--speakers` for conversations, interviews and meetings (needs the `[speakers]` extra), and
  `--languages` when the user says which languages occur; otherwise let Whisper detect the language.
- If `speech2note` is not on the PATH, use `speech2note/.venv/bin/python -m speech2note …`, or install it
  once with `pip install -e "./speech2note[speakers]"`.
- The command writes `transcripts/<file-stem>.md` (it adds `_1`, `_2` instead of overwriting). Tell the user
  the transcript's path, then continue with step 1 on that file.
- Transcription runs locally and takes minutes for a long recording; run it in the background and wait for
  it to finish rather than polling.

### 1. Read the transcript(s)

Read every file the user passed, completely. Speech2Note transcripts look like this:

```
# Transcript: lecture.m4a
- **Language:** mixed (en, pl)
**[00:12:03] Speaker 2:** *(en)* So what exactly is a transformer?
```

The header gives the source file, date, model, language(s) and duration; each paragraph has a timestamp,
optionally a speaker label and a language tag. Other transcript formats work the same way — adapt.

With several files: if they are parts of one event or one topic, write one combined note; if they are
unrelated, write one note per file. Say which you chose.

### 2. Map the conversation before writing

Build a private outline (do not output it):

- **Topics** — the 3–8 main subjects, in a logical order (not necessarily the order they came up).
- **Key terms** — concepts, names, tools, acronyms, numbers, dates.
- **Questions** — every genuine question a speaker asked ("what is…", "how does…", "why…", "czym jest…", also
  indirect ones like "I never understood how X works"). Skip rhetorical questions and conversational ones
  ("okay?", "right?", "can you repeat that?").
- **Claims** — statements of fact you will want to verify.
- **Decisions and open issues** — only if the conversation has them, recorded as facts ("the team chose
  X"), never turned into tasks.
- **Likely transcription errors** — words that look misheard ("lama index" → LlamaIndex, "kubernetis" →
  Kubernetes, a Polish word that makes no sense in context). Context plus research usually reveals the
  intended term.

### 3. Research the domain

The conversation is the starting point, not the limit. Use web search and page fetching to:

- confirm and sharpen definitions of the key terms and the subjects of the questions;
- fact-check claims (speakers misremember numbers, dates, and how things work);
- resolve suspected transcription errors (search the garbled term together with the topic);
- add the one or two pieces of context that make a topic click (what problem it solves, how it compares).

Prefer primary and authoritative sources: official documentation, standards, papers, university pages,
reputable encyclopaedias. Fetch and read a page before relying on it — search snippets are often wrong or
outdated. A typical 30–60 minute conversation needs roughly 5–15 searches; spend them on the concepts that
carry the note, not on trivia. Keep a list of the sources you actually used.

When research contradicts what a speaker said, write only the verified fact. The note carries the
information itself, not a review of the conversation: no "⚠️ In the conversation/interview: …" remarks,
no "it was said that…, but actually…" asides, in boxes or anywhere else. List those corrections for the
user in the final report (step 6) instead. Do not invent certainty: if sources disagree or you could not
verify something, say so in the note as information ("sources differ on…").

If web access is unavailable, still write the notes from the transcript and your own knowledge, and state
at the top that the content was not verified online.

### 3a. Verify every explanation before it goes into the note

No explanation enters the note until it has been checked against sources and compared. Do this for every
concept box (every question a speaker asked) and for every other factual claim the note will make.

1. **Draft the answer first, without sources.** Write down what the conversation said and what you
   would answer, as a list of separate, checkable claims (a definition, a mechanism, a formula, a number,
   a date, a "who uses it for what").
2. **Search and read, as much as the claim needs.** Read the page itself, not the search snippet, and
   prefer authoritative sources (official documentation, the original paper, a standard, a university
   course, a reputable encyclopaedia).
   - **Two independent sources** for claims where an error would change the note: numbers, dates,
     formulas and worked examples, claims that contradict what a speaker said, facts about companies,
     products, people or prices, and anything the first source states ambiguously.
   - **One authoritative source** is enough for a standard textbook definition or mechanism that it
     states plainly (e.g. scikit-learn or Google ML Crash Course for what L1 regularization does).
   - Read a further source whenever two sources disagree.
3. **Compare claim by claim.** Build a verification table:

   | Claim | Conversation said | Source A | Source B | Verdict |
   |---|---|---|---|---|
   | Validation set tunes hyperparameters | "sets the parameters" | Google MLCC: hyperparameters | scikit-learn guide: model selection | corrected |
   | L1 sets some weights exactly to zero | — | scikit-learn linear models | (textbook definition, one source) | confirmed |

   Verdicts: **confirmed** (sources agree with the draft), **corrected** (sources agree with each other
   and not with the draft or the speaker), **disputed** (sources disagree with each other), **unverified**
   (no reliable source found).
4. **Analyse before writing.** For each corrected claim, check that the correction is not a difference of
   convention or definition (e.g. confusion-matrix orientation); if it is, the note states both
   conventions as facts. For disputed claims, read a third source or the primary one; if the
   disagreement stays, the note says "sources differ: …". Unverified claims are cut, or kept only if
   essential and then marked as not verified. Check every formula and number against a source too
   (recompute worked examples).
5. **Write from the table.** The note's explanation is built from the confirmed and corrected claims
   only, each cited `[n]` to the most reliable source that confirmed it. Nothing that failed verification
   is presented as knowledge. What a speaker explained and the sources confirmed may cite both the
   recording and the source; the recording alone never counts as verification.

**Keep the reading cheap.** Reading sources is most of the token cost of a note; the analysis is not.

- Delegate steps 2 and 3 (search, read, fill the table) to **one** research subagent on a smaller model
  (Sonnet), not one agent per topic: every agent pays its own start-up context. Split into two agents only
  when the claim list is long (roughly 40+ claims) and time matters more than cost.
- Give the agent the claim list from step 1, the one-or-two-sources rule above, and ask for the table only,
  with one short line per source (title, URL, what it says): no page dumps, no prose.
- Ask WebFetch a narrow question per page ("what does this page say about X"), so it returns the relevant
  passage, not the whole page.
- Do steps 4 and 5 (analysis and writing) yourself, in the main session, on the full model: deciding
  whether a difference is an error or a convention is the part that needs judgement.

Keep the verification table in the working context only: do not write it to a file (no
`*-verification.md` or similar next to the note or anywhere else). Its content (what the speakers got
wrong, which claims were corrected) does not appear in the note; summarise it in the report (step 6).

### 4. Write the notes

The note is a record of what the transcript covers, explained and checked. It is not a plan: no "What to
prepare next", "Next steps", "Action items", "Recommendations" or "To do" sections, no checklists
(`- [ ]`), and no advice to the reader ("prepare…", "practise…", "make sure you…") in any section,
including the cram sheet. If the user wants a study plan or a to-do list, they will ask for it
separately. Self-test questions with their answers (step 4c) are study material, not tasks, and are allowed.

**The note is written in the language of the transcript.** A Polish transcript gives a Polish note, an
English one an English note. For a mixed-language transcript, use the language most of the conversation is
in (count the paragraphs per language tag). Everything the reader sees is in that language: the title,
the section headings from the template ("Gaps in the material", "Cram sheet", "Sources" and the rest, translated),
concept-box titles, the source box, table headers, diagram labels, captions and image alt text. Only
established technical terms stay in English where practitioners say them that way (e.g. "gradient
boosting", "overfitting" in a Polish note), and source titles keep their original language. The user can
ask for another language explicitly; otherwise this rule always applies.

Follow the structure in `references/notes-template.md` (read it before writing). Read the
**minimal-notes** skill (`skills/minimal-notes/`) first and run its protocol: pick the smallest set of
sections, boxes, tables and diagrams that covers the material, cut every element that repeats another, and
stay inside its content budget. Its budget wins over any other count in this skill. The essentials:

- **Organise by topic, not by time.** Merge everything said about a topic, wherever it came up.
- **Questions become concept explanations.** Each genuine question turns into a concept box titled with
  the concept, not the raw question. Give a one-sentence answer first, then the explanation, combining the
  answer given in the conversation with what research confirmed. A box holds only its bold heading and
  the explanation (prose or bullets): no "asked by … at 12:03" line, no who-asked, no timestamp.
- **Clean language.** No filler, no "Speaker 1 said that…" narration, no repetition. Short paragraphs,
  bullets for real lists, tables for comparisons. Bold only the few terms a reader must remember, at their
  first appearance; never bold every list item. Step 4b removes what slips through.
- **Diagrams sparingly, drawn with diagram-design.** Add a diagram only where structure is hard to convey
  in prose: a process or pipeline, a hierarchy, an architecture, a cause-and-effect chain, a timeline.
  Zero or one per note (minimal-notes budget), and never a diagram of what a table already shows.
  Draw every diagram with the **diagram-design** skill — see step 4a. Embed it in the note as an image,
  `![<one-line caption>](<note-name>-diagrams/<slug>.svg)`, on its own line right after the paragraph or
  concept box it illustrates; the alt text becomes the caption in the PDF.
- **A box never crosses a page break.** Every concept box (and any other `>` block) must start and end
  on the same PDF page; the PDF script keeps boxes whole, so a long box jumps to the next page and leaves
  a gap. Keep each box condensed to what the question needs: at most about 40% of an A4 page, roughly
  10–14 lines of text with one table *or* one display formula. Get there by cutting, not by moving
  content out: one-sentence answer, the mechanism in a short list, one example, the correction flag.
  Put inline formulas (`$…$`) in a sentence instead of a display line where they read as well; put
  diagrams after the box, never inside it.
- **Math in LaTeX.** Write every formula, symbol and calculation as LaTeX: `$…$` inline and `$$…$$` on
  its own line for display (inside a concept box: `> $$…$$`, with an empty `>` line before and after).
  This renders on GitHub and Obsidian, and the PDF script typesets it with MathJax. Use it for
  definitions ($F_m = F_{m-1} + \eta\, h_m$), worked numbers, and metric formulas; do not write
  formulas as plain text with `·`, `/` and `≈`. Use `\text{…}` for words inside formulas.
- **No timestamps in the body.** The note is organised by topic; timestamps and "who asked" lines are
  transcript noise, in concept boxes too. The source box at the top identifies the recording.
- **Sources** at the end, as a numbered list; cite them inline as [1], [2]. The list holds only what the
  verification (step 3a) judged the most reliable source for each claim the note uses: the primary or
  official source where one exists (the paper, the official documentation, the standard, the company's
  own site), otherwise the most authoritative secondary one. A source that was read but not relied on,
  or that lost to a better one, is left out. Every listed source is cited at least once in the text.
- **The recording is a source too.** Where the note uses an explanation that a speaker gave in the
  conversation (e.g. the recruiter describing the role, a lecturer's definition), list the recording as a
  source and cite it like any other. Name it by the event and the topic only, never with a timestamp:
  `Recording: <name of the course, lecture, interview or meeting>, explanation of <question topic>`.
  If several topics come from the same recording, use one entry per topic, or one entry naming the
  topics.

Do not pad. A 10-minute chat about one idea may deserve a single page, and a 2-hour lecture may need many
sections. Every sentence should help someone understand or remember the material.

### 4c. Build the study parts with the study-notes-synthesizer skill

Every note is also a study guide. Read the **study-notes-synthesizer** skill (installed next to this one, in
`skills/study-notes-synthesizer/`) and apply its framework to the note, with these settings fixed by this
skill, so do not stop to ask about them:

- **Inputs:** the transcript is the material. Do not ask for the course, exam format or weak spots. Use what
  the user said or what the recording says (a lecturer often names the exam format or the hard topics). If
  the user named weak spots, the note starts with them.
- **Synthesize, never sequence:** order the sections by concept dependency (what a concept builds on comes
  first), not by when it came up.
- **Plain first, then formal:** every concept box opens with a plain-language explanation, then gives the
  formal definition (the statute's or the textbook's wording, cited), starting that paragraph with the
  translated word "Formally:" ("Formalnie:"). No bold labels like "Plainly:" or "Builds on:" (humanizer
  §19): say what a concept builds on in a plain sentence when it helps.
- **Confusable pairs side by side:** concepts a student could mix up (e.g. aktualizacja and zmiana
  polityki) get one box or one table that contrasts them point by point.
- **Gaps:** right after the source box, a short section of at most 4 one-line bullets ("Luki w materiale" in Polish) lists topics the
  recording announced, started or left for later but did not cover enough to study from, and passages the
  transcript lost. State them as facts about the recording, never as advice, and never fill a gap with
  invented material. A gap that research filled and verified is not a gap. An empty list must be earned.
- **Self-test questions:** at most 6 (minimal-notes budget), before the glossary, a section with questions at three depths for the main
  concepts: recall, application (a short case), and "why X, not Y". Every question is answerable from the
  note. Answers come in a separate section after the questions, short, with the section or `[n]` they rest on.
- **Cram sheet:** after the self-test answers, at most 12 short, high-yield items (numbers, thresholds,
  deadlines, who is responsible for what). Telegraphic, no padding. It replaces the key-takeaways list
  (minimal-notes), so the note has no separate "Key takeaways" section.
- **Form:** no emoji (its template's ⚠ is replaced by the plain section heading), no checklists. Humanizer
  edits these sections like the rest.

### 4a. Draw the diagrams with the diagram-design skill

This skill delegates diagrams to the **diagram-design** skill (installed next to it, in
`skills/diagram-design/` of this repository, or wherever the user's skills live). Invoke it (or, if it
cannot be invoked as a skill, read its `SKILL.md`) and follow its workflow for each diagram, with these
settings fixed by this skill — they are standing instructions, so do not stop to ask about them:

- **Style guide gate:** use the minimal monochrome skin from the minimal-notes skill (white paper, ink
  `#1a1a1a`, greys `#6b6b6b`, accent set to the ink colour, emphasis by stroke weight), unless the user
  asked for a brand. Do not pause to onboard a brand for study notes. No caption text inside the diagram:
  the Markdown image line carries the caption.
- **Confirm before drawing:** proceed without asking; mention the chosen types in the final report.
- **Type:** pick from its visual-type guide (§3) and load that type's reference before drawing. Typical
  fits for notes: Flowchart (algorithm with a loop or decision), Tree (one thing split into parts),
  Steps / Process (ordered pipeline), Sequence (who talks to whom), Timeline, Layer stack, Quadrant,
  Venn. A causal graph (cause → effects, confounders) is drawn as a Flowchart with orthogonal elbows.
- **Size:** `fit` with a viewBox **720px wide** (height as needed, on the 4px grid). The PDF column is
  about 643px, so a 720 canvas prints near 1:1 and its 13px names stay readable; the 960–1280 presets
  would shrink all text by a third. Use `node-name` 13px and `sublabel` 10px.
- **Language:** labels in the note's language (the transcript's language, see step 4); arrow labels
  short, all caps (≤14 characters).
- **Formulas in diagrams are LaTeX too.** Write a formula label as an ordinary `<text>` with a `data-tex`
  attribute; its text is the plain fallback, and its `x`, `y`, `font-size`, `text-anchor` place the
  formula (`data-tex-color` sets the colour, e.g. the `soft` hex for sublabels). Use font-size 12 for
  formula sublabels, since math glyphs read smaller than Geist Mono:

  ```html
  <text class="sublabel" x="316" y="82" font-size="12" data-tex-color="#5a6580"
        data-tex="r_i = y_i - F_{m-1}(x_i)">r = y - F(x)</text>
  ```
- **Budget:** its complexity budget applies (≤9 nodes, ≤12 arrows, accent on ≤2 elements). Above it, split the
  idea or use a table.

For each diagram:

1. Write the self-contained HTML from `assets/template.html` into a folder next to the note (in `output/`):
   `<note-name>-diagrams/<slug>.html` (slug = short kebab-case name, also used in `<title>`/`<desc>` ids).
2. If the diagram has `data-tex` labels, typeset them: `python <this-skill>/scripts/diagram_math.py <file>`.
   It replaces each label in place with MathJax SVG paths (no fonts, no scripts), keeps the LaTeX in
   `data-*` attributes and can be re-run after edits. Do this before the checks and the export, so they
   see the final geometry.
3. Check that every label fits, with real font metrics:
   `python <this-skill>/scripts/check_diagram_text.py <file>`. It renders the diagram twice (web fonts and
   fallback fonts), measures every label and formula, and fails if one comes within 6px of the side of
   its node, within 3px of its top or bottom, out of a diamond, out of its arrow-label mask, or past the
   viewBox (where it would be cut off). diagram-design's own checks only estimate text width, which is
   how clipped labels slip through. Fix a failure by widening the box or shortening the label, never by
   shrinking the font below the type ramp. Size boxes from the measured text: pills (rx ≥ 16) lose rx/2
   of usable width at each end, a formula is usually wider than its plain-text fallback, and a type tag
   needs at least 16px of height for 8px text. It must pass.
4. From the diagram-design skill directory run `python3 scripts/self_check.py <file>` and
   `python3 scripts/verify_geometry.py <file>`; both must pass.
5. Render-and-look: `python3 scripts/export_png.py <file> <scratch-dir>/preview.png 1` into a temporary
   folder, open the PNG and fix any defect its §10 lists (clipped text, labels away from their connector,
   crossings, uneven gaps). At most two fix rounds.
6. Export the diagram for the note: `python3 scripts/export_svg.py <file>` writes `<slug>.svg` next to the
   HTML, with CSS carried over and ids namespaced, so several diagrams can share one page.
7. Reference the `.svg` from the Markdown (see above). Keep the `.html` sources in the diagrams folder —
   they are the editable originals.

If the diagram-design skill or its Python/Playwright dependencies are unavailable, fall back to a Mermaid
code block (see `references/notes-template.md`, "Mermaid fallback") and say so in the report.

### 4b. Edit the prose with the humanizer skill (mandatory)

This step is never skipped and never replaced by "writing in its style" while drafting: run the
humanizer skill on the finished Markdown every time.

Notes written by a model pick up the habits of model prose: "not X but Y" contrasts, dashes everywhere,
bold labels on every bullet, inflated words, closers that repeat the paragraph. The **humanizer** skill
(installed next to this one, in `skills/humanizer/`) removes them without changing what the text says.

Once the Markdown is complete, invoke humanizer (or read its `SKILL.md` if it cannot be invoked) in
**file mode** on the note, and write only its final text back to the file. Settings fixed by this skill:

- **Voice:** reference and technical text, so neutral and plain; no added opinions or reactions.
- **Plain language first:** apply humanizer's section G (§27 to §31) to every paragraph, box and table cell.
  The note says each thing directly: the answer first, a verb instead of a noun phrase ("sprawdza", not
  "dokonuje weryfikacji"), common words instead of urzędowy styl ("że", not "iż", "mieć", not "posiadać"),
  one idea per sentence and no sentence over 30 words. Facts are stated, not framed: no "warto zauważyć",
  "należy podkreślić", "wykładowczyni zwraca uwagę, że". Name the speaker only for their own practice
  or opinion, since the `[n]` citation already credits the recording. Legal and technical terms stay
  as they are; a hard one is explained once in plain words.
- **Facts are frozen:** every fact, name, number, formula, date, citation `[n]` and link must survive.
  Check the draft against the original for this before writing it.
- **Structure is not a tell here:** keep the template's skeleton (headings, the source box, `> [!NOTE]`
  concept boxes with their bold concept title, tables, the glossary's bold terms, the numbered sources, image
  lines for diagrams). Humanizer edits the prose inside it. Code, inline code, LaTeX (`$…$`, `$$…$$`), paths,
  link targets and diagram files stay unchanged.
- **Punctuation:** no semicolons, no em or en dashes, no double hyphens or spaced hyphens used as dashes
  in the final prose (humanizer §8 for dashes; semicolons are banned by this skill). Rewrite the sentence
  instead: split it in two, or use a comma, colon, period or parentheses. List items end without a
  semicolon. Code, LaTeX and link targets are exempt.
- **Language:** the patterns are written for English but apply to any language; edit Polish notes for the
  equivalent constructions, in Polish.

Then run `python <this-skill>/scripts/check_prose.py <note>.md`. It flags every semicolon and dash left
in the prose and every sentence over 30 words, with its line. Fix each hit (split a long sentence or turn
its conditions into a short list) and run it again until it prints `OK`. Do this before rendering
the PDF, so both formats carry the edited text.

### 5. Save as Markdown and PDF

**Project folders.** In the Speech2Note project each kind of file has its own folder at the repository
root:

| Folder | Holds | This skill |
|---|---|---|
| `input/` | recordings and videos (`.m4a`, `.mp3`, `.wav`, `.mp4`, …) | never writes here |
| `transcripts/` | transcripts made from them (`.md`) | reads its input here, never writes here |
| `output/` | finished notes | writes the `.md`, the `.pdf` and the `<note-name>-diagrams/` folder here |

When the user names a transcript without a path, look for it in `transcripts/`. Outside this project
(no such folders), save the note next to the transcript.

Every note is delivered in two formats with the same content: `.md` (editable, renders on GitHub/Obsidian)
and `.pdf` (for reading, printing, sharing).

1. Save the Markdown in the project's `output/` folder (see "Project folders" above), named
   `<transcript-name>-notes.md`, unless the user asked for another place. If that file already exists, do
   not overwrite it silently: use `-notes-2.md` or ask.
2. Render the PDF from that exact file with the bundled script — do not write a second version by hand,
   so the two never drift apart:

   ```bash
   python <skill-dir>/scripts/md_to_pdf.py <transcript-name>-notes.md   # → <transcript-name>-notes.pdf
   ```

   It typesets LaTeX with MathJax, inlines the diagram-design SVGs (so they stay vector) with static copies of
   their fonts (Google serves variable fonts, which Chromium writes as Type 3 fonts that several PDF viewers
   draw clipped or smeared; the static files embed as normal TrueType), embeds other local images, draws
   Mermaid fallback diagrams locally in headless Chromium (nothing is sent to an online renderer) and handles
   tables, callouts, checkboxes and Polish/other non-ASCII text. Image paths are resolved relative to the
   Markdown file, so keep the `<note-name>-diagrams/` folder next to it. If it reports missing dependencies,
   install them once, preferably in a virtual environment: `pip install markdown playwright && python -m
   playwright install chromium`. The first run with math downloads MathJax (and with a Mermaid block, Mermaid)
   into `~/.cache/transcript-notes/`; after that everything renders offline.
3. Read the script's output: `Note: box '…' takes N% of a page` means a box is over the 40% budget, and
   `Error: box '…' … will be cut` (exit code 1) means it is taller than a page. Condense every box it
   names and re-render until it prints neither.
4. Open or read the PDF to check that the diagrams rendered and are readable (a missing SVG prints a warning,
   a broken formula prints a "LaTeX error" warning and shows red source; a Mermaid block with a syntax error
   shows an error box). Fix and re-render if needed.

If the PDF genuinely cannot be produced (no way to install the dependencies), deliver the Markdown, say
clearly that the PDF is missing and why, and give the command to generate it later.

### 6. Report

Tell the user, briefly: where the two files and the diagrams folder are, which
diagram types were drawn, the main topics covered, how many questions were turned into concept
explanations, the verification result (how many claims were confirmed, corrected, disputed or cut, and
from how many sources), where research corrected what a speaker said, the transcription errors you
corrected, and anything you could not verify. These go in the report only, never in the note.

## Quality check before saving

- Is the whole note (headings, boxes, tables, diagram labels, captions) in the transcript's language?
- Would someone who missed the conversation understand every section?
- Is every genuine question answered somewhere, as a concept box?
- Does the note follow study-notes-synthesizer (step 4c): concept order, plain before formal in every box,
  confusable pairs contrasted, a gaps section, self-test questions at three depths with answers, and a cram
  sheet of at most 12 items?
- Is the note minimal (minimal-notes): no element repeating another, inside the content budget, at most
  one diagram, and a monochrome PDF?
- Are facts from research cited, and does the note state only correct information, with no "⚠️ In the
  conversation" remarks and no list of corrected transcription errors?
- Is the note free of to-do content: no "what to prepare / next steps / action items" section, no
  checklists, no advice to the reader?
- Does every box hold only a heading and the explanation, with no "asked at" or timestamp line?
- Does every box start and end on one page, with no box warnings from the PDF script?
- Is every formula LaTeX, in the note and in the diagrams, with no "LaTeX error" warnings?
- Did the humanizer skill actually run on the finished file, does `check_prose.py` print `OK` (no semicolons,
  dashes or sentences over 30 words), is there no decorative bold, "not X but Y", framing or urzędowy styl
  left, and was no fact, number or citation lost?
- Does the sources list hold only the most reliable source per claim, each cited in the text, plus the
  recording (by event and topic, no timestamp) wherever a speaker's explanation is used?
- Was every explanation verified (step 3a): two sources for numbers, formulas, corrections and company
  facts, one authoritative source for textbook definitions, no verification file written, and only
  confirmed or corrected claims in the note?
- Were the diagrams drawn with diagram-design, did `check_diagram_text.py`, `self_check.py` and
  `verify_geometry.py` pass, are they readable in the PDF, and does each one actually add something?
- Are misheard terms silently replaced by the right ones, and the note free of transcript noise (fillers,
  timestamps on every line, speaker narration)?
