# Color Palette & Brand Style

**This is the single source of truth for all colors and brand-specific styles.** To customize diagrams for your own brand, edit this file — everything else in the skill is universal.

---

## Design Character

This palette follows a **warm architectural** aesthetic — inspired by technical illustrations and hand-drawn blueprint drafts rather than corporate slide decks. Key properties:

- **Muted warmth**: Beige and sepia tones instead of saturated primaries. Colors feel aged, considered, not fresh-out-of-Figma.
- **Hierarchy through weight, not rules**: Visual separation comes from stroke weight and fill warmth, not from interior header lines or dividers inside shapes.
- **Organic over rigid**: Prefer curved connectors and rx=6+ corners. Avoid right-angle L-bends and near-square corners that make diagrams feel like spreadsheets.
- **Warm dark for code**: Evidence artifact backgrounds use a warm near-black (`#2a2620`) rather than cold slate. Keeps the palette coherent.

---

## Canvas

| Property | Value |
|----------|-------|
| Canvas background | `#faf8f5` (warm paper, not sterile white) |

---

## Shape Colors (Semantic)

Each semantic purpose has a fill/stroke pair. All fills are muted — no saturated primaries.

| Semantic Purpose | Fill | Stroke | Stroke Width |
|------------------|------|--------|--------------|
| Standard node | `#ece7dd` | `#b8ac98` | 1px |
| Elevated / important node | `#e6dfd3` | `#8a7a62` | 1.5px |
| Hero / output node | `#f0ebe0` | `#8a7a62` | 1.25px |
| AI / LLM node | `#e6dfd3` | `#8a7a62` | 1.5px |
| Supporting layer (dashed) | transparent | `#c5b99a` | 0.75px, dashed |
| Decision | `#ede8dc` | `#8a7a62` | 1.25px |
| Start / trigger | `#ede8dc` | `#b8ac98` | 1px |
| End / success | `#dde8dc` | `#7a9870` | 1px |
| Warning / reset | `#ede0d8` | `#b87a62` | 1px |
| Error | `#e8d8d8` | `#a85a5a` | 1px |
| Inactive / disabled | `#e8e4de` | `#c5b99a` (dashed) | 0.75px |

**Rule**: Pair a darker, more saturated stroke with a lighter fill. Never use the same hex for both.

**Elevation rule**: Use the standard node for most shapes. Promote to "elevated" only when the node is architecturally significant (LLM, main processing step). Use "hero" only once per diagram for the primary output.

---

## Shape Corner Radius

| Context | rx value |
|---------|----------|
| Default nodes | 6 |
| Hero / output block | 8 |
| Supporting / dashed containers | 4 |
| Code / evidence artifacts | 4 |
| Tight inline labels | 2 |

**Avoid rx < 4** unless you intentionally want the form-like rigidity of a near-square corner.

---

## Text Colors (Hierarchy)

| Level | Color | Use For |
|-------|-------|---------|
| Title / primary label | `#2a2620` | Node titles, section headings |
| Secondary label | `#5c5044` | Supporting labels, important annotations |
| Detail / metadata | `#6b6257` | Descriptions inside nodes |
| Muted / tertiary | `#9a8f82` | Sub-details, small print, de-emphasized text |
| Section header (free-floating) | `#a09880` | Diagram-level title, spaced uppercase labels |

**On dark fills** (code blocks): use `#f0ebe8` for general text.

---

## Evidence Artifact Colors

Used for code snippets, SQL, and data examples embedded in technical diagrams.

| Artifact | Background | Primary text | Secondary text |
|----------|-----------|--------------|----------------|
| Code / SQL block | `#2a2620` (warm near-black) | `#7ac98a` (green, for keywords/functions) | `#a0c4f0` (blue, for values/identifiers) |
| JSON / data example | `#2a2620` | `#7ac98a` | `#e0c97a` (amber, for string values) |

---

## Connector Colors

| Context | Color | Width |
|---------|-------|-------|
| Standard flow arrow | `#b8ac98` | 1px |
| Flow into / from an elevated node | `#8a7a62` | 1px |
| Dashed annotation leader | `#c5b99a` | 0.6px, dashed `3 4` |
| Structural divider line | `#c8c0b4` | 0.5px |

**Connector style**: prefer gently curved paths (`Q` quadratic Bézier) over straight L-bends. Curves read as organic; hard angles read as rigid.

---

## Free-Floating Title Style

Diagram-level titles should feel like a technical drawing's title block — uppercase, spaced, muted:

```
font-size: 12
letter-spacing: 0.1em
fill: #a09880
text: "ESG RATINGS AGENT"  ← all caps, no container
```

No box around it. No underline rule. The title floats.

---

## What NOT to Do

- **No interior header rules** (lines bisecting a node into a "title bar" + "body"). Let fill and stroke carry the boundary.
- **No saturated primaries** (`#3b82f6`, `#60a5fa`, etc.). Every color should look like it could appear in a pencil-and-wash technical drawing.
- **No cold dark backgrounds** (`#1e293b`, `#0f172a`). Use `#2a2620` for code blocks so they stay in the warm family.
- **No uniform card grids** — vary node size and stroke weight to signal importance.
- **No opacity tricks** — use color and weight for hierarchy, not transparency.
