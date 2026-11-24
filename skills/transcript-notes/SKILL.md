---
name: transcript-notes
description: Turn speech transcripts (.md files, e.g. from Speech2Note or any meeting/lecture/podcast transcription) into clean, well-structured study notes. Researches the domain topics on the web, merges verified knowledge with what was said, explains every question a speaker asked as a concept, and adds a few diagrams for tricky ideas. Use this skill whenever the user hands over one or more transcript or "transkrypcja" markdown files and wants notes, a summary, "notatki", a study sheet, lecture notes, or a cleaned-up version of a conversation, podcast, interview, lecture or meeting, even if they do not say "notes" explicitly (e.g. "zrób z tego coś czytelnego", "make sense of this recording").
---

# Transcript → clean notes

A transcript is a poor thing to learn from: it is linear, repetitive, full of filler, and speech-to-text
mishears exactly the words that matter most (names, jargon, acronyms). The goal of this skill is a note
someone can study from a week later without the recording: organised by topic rather than by time,
factually checked against reliable sources, with the questions people asked turned into clear explanations.

## Workflow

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
- **Questions** — every genuine question a speaker asked ("what is…", "how does…", "why…", "czym jest…",
  also indirect ones like "I never understood how X works"). Note who asked and the timestamp. Skip
  rhetorical questions and conversational ones ("okay?", "right?", "can you repeat that?").
- **Claims** — statements of fact you will want to verify.
- **Decisions / action items / open issues** — only if the conversation has them.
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

When research contradicts what a speaker said, keep both: state the verified fact and add a short
"⚠️ In the conversation: …" remark. Do not silently overwrite the speakers, and do not invent certainty —
if sources disagree or you could not verify something, say so.

If web access is unavailable, still write the notes from the transcript and your own knowledge, and state
at the top that the content was not verified online.

### 4. Write the notes

Write in the dominant language of the transcript (Polish conversation → Polish notes), unless the user asks
otherwise. Keep established English technical terms where that is how practitioners say them.

Follow the structure in `references/notes-template.md` (read it before writing). The essentials:

- **Organise by topic, not by time.** Merge everything said about a topic, wherever it came up.
- **Questions become concept explanations.** Each genuine question turns into a "concept" box titled with
  the concept, not the raw question. Give a one-sentence answer first, then the explanation, combining the
  answer given in the conversation with what research confirmed. Mention who asked and when, briefly — it
  lets the reader find the moment in the recording.
- **Clean language.** No filler, no "Speaker 1 said that…" narration, no repetition. Short paragraphs,
  bullets for lists, **bold** for the first appearance of a key term, tables for comparisons.
- **Diagrams sparingly.** Add a diagram only where structure is hard to convey in prose: a process or
  pipeline, a hierarchy, an architecture, a cause-and-effect chain, a timeline. Usually 1–3 per note, zero
  is fine for simple material. Use Mermaid code blocks (they render on GitHub, GitLab, Obsidian and VS
  Code); keep each under ~12 nodes with short labels in the note's language. A table often beats a diagram
  for comparisons.
- **Timestamps only where useful** — on concept boxes and key moments, not on every line.
- **Sources** at the end, as a numbered list of links; cite them inline as [1], [2] where a fact came from
  research.

Do not pad. A 10-minute chat about one idea may deserve a single page; a 2-hour lecture may need many
sections. Every sentence should help someone understand or remember the material.

### 5. Save as Markdown and PDF

Every note is delivered in two formats with the same content: `.md` (editable, renders on GitHub/Obsidian)
and `.pdf` (for reading, printing, sharing).

1. Save the Markdown next to the transcript, named `<transcript-name>-notes.md` (or where the user asked).
   If that file already exists, do not overwrite it silently — use `-notes-2.md` or ask.
2. Render the PDF from that exact file with the bundled script — do not write a second version by hand,
   so the two never drift apart:

   ```bash
   python <skill-dir>/scripts/md_to_pdf.py <transcript-name>-notes.md   # → <transcript-name>-notes.pdf
   ```

   It draws Mermaid diagrams locally in headless Chromium (nothing is sent to an online renderer) and
   handles tables, callouts, checkboxes and Polish/other non-ASCII text. If it reports missing
   dependencies, install them once, preferably in a virtual environment:
   `pip install markdown playwright && python -m playwright install chromium`. The first run with diagrams
   also downloads Mermaid's script into `~/.cache/transcript-notes/`.
3. Open or read the PDF to check that the diagrams rendered (a diagram with a syntax error shows an error
   box instead). Fix the Markdown and re-render if needed.

If the PDF genuinely cannot be produced (no way to install the dependencies), deliver the Markdown, say
clearly that the PDF is missing and why, and give the command to generate it later.

### 6. Report

Tell the user, briefly: where the two files are, the main topics covered, how many questions were turned
into concept explanations, any transcription errors you corrected, and anything you could not verify.

## Quality check before saving

- Would someone who missed the conversation understand every section?
- Is every genuine question answered somewhere, as a concept box?
- Are facts from research cited, and disagreements with the speakers flagged rather than hidden?
- Do the diagrams render (valid Mermaid syntax, quoted labels with special characters) and actually add
  something?
- Are misheard terms corrected, and the note free of transcript noise (fillers, timestamps on every line,
  speaker narration)?
