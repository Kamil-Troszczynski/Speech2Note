---
name: transcript-notes
description: Turn recordings and speech transcripts into verified study notes in Markdown and PDF. Transcribes audio or video from input/ with the speech2note CLI, organises the transcript by concept, verifies every explanation against web sources, writes in the transcript's language with LaTeX formulas, builds the study parts (plain-then-formal explanations, confusable pairs, self-test questions, cram sheet, gaps), keeps the note minimal, draws a diagram where one helps and edits the prose to read plainly. Use whenever the user hands over a recording or a transcript ("transkrypcja") and wants notes, a summary, "notatki", a study sheet or lecture notes, or a cleaned-up version of a conversation, podcast, interview, lecture or meeting, even without saying "notes" (e.g. "zrób z tego coś czytelnego", "make sense of this recording").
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

The model is `small`, which needs roughly a tenth of the recording's length on a 6-core CPU, and
clearly more with `--speakers`. Add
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
   primary and authoritative sources: official documentation, the statute or standard, the paper, university
   pages. Use Wikipedia only when none of these states the claim. One good page often covers several claims,
   so look there first before opening another. A 30–60 minute conversation needs roughly 5–15 searches, spent on the concepts
   that carry the note. Send independent searches and page reads together in one turn.
   - **Two independent sources** where an error would change the note: numbers, dates, claims that contradict a speaker, facts about companies, products, people or prices, and
     anything the first source states ambiguously.
   - **One authoritative source** for a standard textbook definition, mechanism or formula that it states
     plainly, and for a rule read in the statute or standard itself.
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

Read `references/notes-template.md` and `references/prose-rules.md` before drafting. Follow the structure of
the first and write by the second. Use the fewest elements that cover the
material: for each need pick the smallest one that carries it (a sentence, a list, a table, a box, a diagram,
in that order), and cut whatever repeats another element. Do not pad.

| Element | Budget |
|---|---|
| Whole note | at most 2,500 words without the sources, less for a short recording. Rules the recording never touched stay out |
| Topic sections | 4 to 8, fewer for a short recording, each opening with its point |
| Concept boxes | at most 8, each 4 to 8 lines. With a table or a display formula up to 14 lines, never over 40% of a page |
| Tables | only comparisons and lists of values, at most one per section, not counting a table inside a box |
| Diagrams | 0 or 1 |
| Gaps | at most 4 one-line bullets |
| Self-test | at most 6 questions, one-line answers |
| Cram sheet | at most 12 items |
| Sources | at most 20, and one source may support several claims. Choose them from the claim table before drafting, so nothing has to be trimmed later |
| Glossary | only terms the note uses and never explains, otherwise none |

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
  explanation: no "asked by … at 12:03", no who-asked, no timestamp. With more than 8 questions, join the
  related ones in one box or table and answer the simple ones in the section's text. None is dropped.
- **A box never crosses a page break** in the PDF, so a long one leaves a gap. Stay in the budget by cutting,
  not by moving content out. Prefer inline formulas; diagrams go after the box, never inside.
- **Clean language.** No filler, no "Speaker 1 said that…", no timestamps in the body, no repetition. Short
  paragraphs, bullets for real lists, tables for comparisons. Bold only the few terms a reader must
  remember, at first appearance; never every list item. Replace misheard terms silently.
- **A formula or a rule with numbers** gets one short worked example, in the box or right after it.
- **An interview or a discussion:** the note explains the subject. What a person did or has experience with
  takes a few lines in one section, without judging the answers.
- **Math in LaTeX:** every formula, symbol and calculation, `$…$` inline or `$$…$$` on its own line (in a
  box: `> $$…$$` with an empty `>` line before and after), `\text{…}` for words. No plain-text formulas
  with `·`, `/` and `≈`.
- **A diagram** only where structure is hard to convey in prose (a process, hierarchy, architecture,
  cause-and-effect chain), never for what a table already shows. Embed it as
  `![<one-line caption>](<note-name>-diagrams/<slug>.svg)` on its own line right after what it illustrates.
- **Sources** at the end, numbered, cited inline as [1], [2]: only the most reliable source for each claim
  the note uses, each cited at least once. Leave out sources that were read but not relied on. The numbers need not follow the
  order of appearance, so never renumber.
- **The recording is a source too** wherever the note uses a speaker's explanation. Name it by event and
  topic, never with a timestamp: `Recording: <name of the course, lecture, interview or meeting>,
  explanation of <topic>`. One entry per topic, or one entry naming the topics.

### 4a. Study parts

The note is also a study guide. These rules hold everything needed from the study-notes-synthesizer skill, so
do not read it, and do not stop to ask:

- **Inputs:** the transcript is the material. Do not ask for the course, exam format or weak spots; use what
  the user or the recording says. If the user named weak spots, the note starts with them.
- **Order:** by concept dependency (what a concept builds on comes first).
- **Plain first, then formal:** each box opens in plain language, then gives the cited formal definition in a
  paragraph starting with the translated word "Formally:" ("Formalnie:"). Leave the formal paragraph out when it
  would only repeat the plain one. No labels like "Plainly:" or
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

### 4b. Diagrams

Skip this step, and its reading, when the note needs no diagram. Otherwise read
`references/diagram-rules.md`, which holds what a note needs from the diagram-design skill.

1. Copy `assets/diagram-template.html` to `<note-name>-diagrams/<slug>.html` in the folder of the note,
   normally `output/` (short kebab-case slug), and draw in it. Labels are in the note's language. Keep the file
   afterwards: it is the editable original.
2. Run `s2n.py diagrams` on it. It typesets formulas, checks labels and geometry, renders a preview and exports
   the `.svg` only when there are no problems. Fix `problems` and re-run until `ok` is true: widen the box or
   shorten the label, never shrink the font.
3. Open the `preview` PNG and fix what the last section of the rules lists. At most two rounds.

If the diagram cannot be drawn, use a Mermaid block (see the template, "Mermaid fallback") and say so in the
report.

### 4c. Edit the prose (mandatory)

With the draft saved, read the whole file from disk once, check it against `references/prose-rules.md` and fix
every hit, in as few edits as possible. Checking from memory does not count: a draft always keeps some of these
habits. In the same reading check that every number and citation matches the claim table. The rules are the part
of the humanizer skill that applies to notes. Read the full `skills/humanizer/SKILL.md` only when the user asks
for it.

### 5. Save as Markdown and PDF

Save the note as `output/<transcript-name>-notes.md`, unless the user asked for another place. Never
overwrite an existing note silently: use `-notes-2.md` or ask. Both formats are always delivered, and the PDF
is always rendered from that file, never written separately.

1. Run `s2n.py note` on it. With `"stage": "prose"` it lists semicolons, dashes, sentences over 30 words and
   citations that do not match the sources list, by line, and makes no PDF until they are fixed. Split a long sentence or turn its conditions into a short
   list, without dropping any. After that it renders the PDF.
2. Fix `problems` and re-run until `ok` is true. A box that "takes N% of a page" is over the 40% budget and
   one that "will be cut" is taller than a page: condense both. A "LaTeX error" is a broken formula,
   and a missing image is a wrong path or a diagram that was not exported.
3. Look at the pages in `preview` (or at the PDF when there is none): diagrams and formulas readable, tables
   even, nothing cut, no large gaps.

If the PDF cannot be produced, deliver the Markdown, say why, and give the command to make it later.

### 6. Report

Briefly tell the user: where the two files and the diagrams folder are, the diagram types, the main topics,
how many questions became concept boxes, the verification result (claims confirmed, corrected, disputed or
cut, and from how many sources), where research corrected a speaker, the transcription errors you fixed, and
what you could not verify. None of this goes in the note.

## Before you finish

The script checks punctuation, sentence length (not in tables), citation numbers, box size and diagram labels. Check the rest
yourself:

- Every genuine question is answered (in a box, a table or the text), and someone who missed the conversation would
  understand every section.
- The whole note is in the transcript's language, and nothing in it repeats another element.
- Every claim was verified (step 3) and cited, and every listed source is used.
- The study parts are all there (step 4a), and there is no to-do content, timestamp, speaker narration or
  correction remark.
- The prose pass (step 4c) was done on the finished file and no fact, number or citation was lost.
