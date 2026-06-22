# <Layer> Standards

> Per-layer guide template. Copy this file, replace `<Layer>`, and fill each
> section. Refine the [charter](./engineering-principles.md) for this layer —
> never contradict it. Ground every claim in `path:line`.

## Scope

What this layer covers and where its code lives (top-level dirs / entry points,
cited as `path`). One or two sentences.

## Inherited principles

Which charter principles bite hardest here, and what they mean concretely for
this layer. Link each to `engineering-principles.md` by number.

## Conventions

The rules specific to this layer — naming, structure, required patterns. Each
rule gets a real example from the codebase (`path:line`), not a generic stub.

## Doing the common thing

The canonical recipe for the most frequent task in this layer (add a route, add
a tool, add a migration, add a component), step by step, with the real entry
point cited.

## Anti-patterns

What not to do here and why, each tied to the principle it would violate.

## Tests

How this layer is tested (runner, fixtures, what a good test looks like) with a
pointer to a representative existing test.
