# Notes template

Use this structure, translated into the note's language. Drop any section that would be empty (e.g. no
decisions were made → no "Decisions"). Never add a to-do section ("What to prepare next", "Next steps",
"Action items") or a checklist: the note records the conversation, it is not a plan. The example content below is illustrative only.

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
> **Transformer**
>
> A transformer is a neural-network architecture that processes a whole sequence at once and uses
> *attention* to decide which words matter for each other.
>
> Longer explanation: the answer given in the conversation, completed and corrected with research [2].
> Add an analogy or example if it helps. Formulas are LaTeX, inline like $d_k$ or on their own line:
>
> $$\text{Attention}(Q, K, V) = \operatorname{softmax}\!\left(\frac{QK^\top}{\sqrt{d_k}}\right) V$$
>
> More explanation after the formula.

![How a language model turns text into the next word](<note-name>-diagrams/llm-pipeline.svg)

## <Topic 2>
| Option | Strengths | Weaknesses |
|---|---|---|
| A | … | … |

## Glossary
- **Term:** one-line definition (only terms not already explained above, or a short recap of them).

## Decisions
- What was decided, stated as a fact (who decided, if mentioned).

## Open questions
- Things raised but not resolved, or that could not be verified.

## Sources
1. [Title of page](https://example.org/…): what it was used for
2. Recording: <name of the course, lecture, interview or meeting>, explanation of <question topic>
3. …
````

The note ends with the sources. List only the most reliable source per claim (see SKILL.md, "Sources"),
and the recording by event and topic, never with a timestamp. Do not add a footer about how the note was
made or which transcription errors were corrected. Those go in the report to the user.

## Concept boxes

- Title the box with the concept in bold ("**Attention**"), not the literal question.
- Inside the box: only the bold heading, then a one-sentence answer, the explanation (prose or bullets)
  and an example if it helps. No "asked by … at …" line, no timestamp, no "In short:" label.
- A box must fit on one PDF page, and should take at most about 40% of one (10–14 lines, one table or
  one display formula). Condense instead of splitting it; diagrams go after the box.
- If several questions were about the same thing, make one box that answers all of them.
- If the conversation never answered the question, answer it from research and say so ("not answered in
  the conversation").
- `> [!NOTE]` callouts render as boxes on GitHub and Obsidian and as plain quotes elsewhere, so they
  degrade gracefully. Put `[!NOTE]` alone on the first line.
- Inside any `>` block, separate lines with an empty `>` line: Markdown joins consecutive lines into one
  paragraph, both on GitHub and in the PDF.

## Mermaid fallback

Diagrams are normally drawn with the diagram-design skill and embedded as SVG (see SKILL.md, step 4a).
Use a Mermaid code block only when that skill or its dependencies are unavailable:

````
```mermaid
flowchart LR
    A["Input text"] --> B["Tokens"] --> C["Attention layers"] --> D["Next-word prediction"]
```
````

- Quote labels that contain spaces, punctuation, parentheses or non-ASCII letters: `A["Zapytanie (prompt)"]`.
- `flowchart LR` for pipelines, `flowchart TD` for hierarchies, `sequenceDiagram` for interactions between
  parties, `timeline` for history. Avoid exotic diagram types that many renderers do not support.
- Keep it small: if a diagram needs more than ~12 nodes, split the idea or use a table.
