# Diagrams for notes

The part of the diagram-design skill (`skills/diagram-design/`, MIT) that a note needs: a flowchart, a
process or pipeline, a tree, or a cause-and-effect graph. For any other type (sequence, timeline, layer
stack, quadrant, Venn, a chart) also read its `references/type-<name>.md` there, and keep the sizes below.

Copy `assets/diagram-template.html` from this skill, change the slug, title and description, and replace the
example shapes. Its CSS holds the monochrome skin and the type sizes, so do not add fonts, colours or sizes.

## Size and type

- The viewBox is always **640 wide**, the width of the PDF column, so 1px in the drawing is 1px on paper.
  Choose the height freely. Keep 4px free at the edges, so the drawing lines up with the text.
- `node-name` 14px, `sublabel` 12px, `arrow-label` 11px. Nothing smaller. If a label does not fit, shorten it
  or widen the box.
- Approximate widths: 8px per character of a name, 6.5px of a sublabel, 8px of an arrow label. Add 24px of
  padding to a box.

## Layout

- Everything sits on a 4px grid. Boxes of one level share one width and height, and equal gaps: at least 24px
  between boxes, 48px where an arrow has a label beside it.
- A box with a name is 40px high, with one sublabel 56px, with two 72px. Baselines from the top of the box:
  name 24, first sublabel 42, second 58 (name alone 25).
- At most 9 nodes, 12 arrows and one or two `focal` nodes. Prefer 4 to 6 nodes. Over that, use a table.
- Flowchart: runs down or to the right, `rx="20"` for start and end, a diamond for a decision with at most 3
  exits, each labelled. Tree: root at the top or left, siblings on a shared bus, at most 4 levels.

## Arrows

- Draw arrows before boxes. End a line 1px before the box it points at.
- Horizontal and vertical only. A bend is a rounded elbow with radius 8:
  `M x1 y1 H xm-8 Q xm y1 xm y1+8 V y2-8 Q xm y2 xm+8 y2 H x2`.
- Several arrows on one side of a box get their own points at least 12px apart. No shared or crossing strokes,
  none behind a box they do not touch.
- An arrow label is at most 14 characters, all caps, on a `mask` rectangle, 8px beside a vertical line or 8px
  above a horizontal one, never on it.
- `flow` is the default, `flow hot` the main path, `flow dashed` optional or feedback.

## Formulas

An ordinary `<text>` with `data-tex`. Its text is the plain fallback, its position and size place the formula:

```html
<text class="sublabel" x="316" y="82" font-size="12" data-tex-color="#6b6b6b"
      data-tex="r_i = y_i - F_{m-1}(x_i)">r = y - F(x)</text>
```

## Look at the preview

Fix any of these in the PNG: clipped or touching text, a label far from its arrow, a line crossing a box or
ending in empty space, uneven gaps, boxes of one level that differ in size, one side crowded and the other empty.
