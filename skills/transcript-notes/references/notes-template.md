# Notes template

Use this structure, translated into the note's language. Drop any section that would be empty (e.g. no
decisions were made → no "Decisions and next steps"). The example content below is illustrative only.

````markdown
# <Clear title naming the subject, not the file>

> **Source:** lecture.m4a · 2026-11-24 · 47 min · speakers: 2 · languages: pl, en
>
> **In one sentence:** <what this conversation was about and its main takeaway>

## Key takeaways
- 3–7 bullets a reader should remember even if they read nothing else.

## <Topic 1>
Short explanatory paragraphs merging everything said about this topic, enriched with research [1].

> [!NOTE]
> **Concept: Transformer**
>
> *Asked by Speaker 2 at 12:03.*
>
> **In short:** a neural-network architecture that processes a whole sequence at once and uses
> *attention* to decide which words matter for each other.
>
> Longer explanation: the answer given in the conversation, completed and corrected with research [2].
> Add an analogy or example if it helps.

```mermaid
flowchart LR
    A["Input text"] --> B["Tokens"] --> C["Attention layers"] --> D["Next-word prediction"]
```

## <Topic 2>
| Option | Strengths | Weaknesses |
|---|---|---|
| A | … | … |

> ⚠️ **In the conversation:** it was said that X was released in 2019; it was actually 2020 [3].

## Glossary
- **Term** — one-line definition (only terms not already explained above, or a short recap of them).

## Decisions and next steps
- [ ] Action item — owner, if mentioned.

## Open questions
- Things raised but not resolved, or that could not be verified.

## Sources
1. [Title of page](https://example.org/…) — what it was used for
2. …

---
*Notes generated from a transcript; corrected transcription errors: "lama index" → LlamaIndex.*
````

## Concept boxes

- Title the box with the concept ("Concept: Attention"), not the literal question.
- Order inside the box: who asked + timestamp → one-sentence answer → explanation → example or analogy.
- If several people asked about the same thing, make one box and mention both questions.
- If the conversation never answered the question, answer it from research and say so ("not answered in
  the conversation").
- `> [!NOTE]` callouts render as boxes on GitHub and Obsidian and as plain quotes elsewhere, so they
  degrade gracefully. Put `[!NOTE]` alone on the first line.
- Inside any `>` block, separate lines with an empty `>` line: Markdown joins consecutive lines into one
  paragraph, both on GitHub and in the PDF.

## Mermaid tips

- Quote labels that contain spaces, punctuation, parentheses or non-ASCII letters: `A["Zapytanie (prompt)"]`.
- `flowchart LR` for pipelines, `flowchart TD` for hierarchies, `sequenceDiagram` for interactions between
  parties, `timeline` for history. Avoid exotic diagram types that many renderers do not support.
- Keep it small: if a diagram needs more than ~12 nodes, split the idea or use a table.
