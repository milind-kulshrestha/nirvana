# Nirvana — Vision & Brand

Locked 2026-07-06 via vision interview. This is the reference for all
outward-facing copy: README, UI text, issue/PR language, release notes.
Any session writing copy that describes what Nirvana *is* starts here.

## Identity

**One-liner:** *Nirvana — an agentic harness for market research.*

Nirvana is a local-first agentic harness pointed at markets. Three layers,
told as one stack:

1. **Runs agents.** A purpose-built harness, not a chatbot with plugins:
   tool registry with Allow/Ask/Deny permissions, tiered compaction,
   scratchpad working memory, multi-provider models via LiteLLM,
   markdown-defined agents/skills/instructions, MCP for any external
   capability.
2. **Runs code.** Analysis is computed, not recalled. The agent writes and
   executes code in a sandboxed subprocess against cached market data:
   screens, backtests, bespoke metrics, one-off studies. This is what makes
   it an analyst rather than an assistant.
3. **Keeps state — and learns from it.** User and agent work on the same
   state: watchlists, portfolio, pinned artifacts, views, research notes.
   Today: a living workspace instead of a dead chat transcript. Trajectory
   (stated as trajectory, never as shipped): because markets provide ground
   truth, the shared state is designed to become the agent's experience
   buffer — memory, evaluation of past calls against actual outcomes, an
   agent that gets better at research the longer you use it.

**Category move:** everything else is a terminal (data, no agent), a chatbot
(agent, no tools or state), or a notebook (code, no agent). Nirvana is the
intersection, on your machine.

**Domain claim — capability-led, domain-agnostic.** Equities/ETFs are the
built-in reference implementation, not the ceiling. Any market you can get
data for — crypto, prediction markets, whatever an MCP server or a skill can
reach — is in scope. Backtesting and systematic-strategy research are
examples the harness enables, never shipped-feature promises.

**Order execution boundary:** execution is a capability inference, not a
roadmap item. Wire a broker MCP server and the Ask-permission pipeline gates
it. Not built, not promised, not fenced off.

## Audience

Three external readers, in priority order; the README layers so each can
stop when satisfied:

1. **Technical investors** — engineers/quants who invest; evaluate the
   harness like they'd evaluate Claude Code.
2. **Serious retail researchers** — power users who may not code; care
   about the living workspace and "the agent does the work."
3. **Fellow builders / OSS** — might star, fork, or contribute; the harness
   engineering is part of the pitch.

**README success metric:** the idea lands in 60 seconds. A reader who never
installs can still repeat the pitch. Screenshots/demo over setup detail;
quick start earns its place lower on the page.

## Voice — quiet power

Calm surface, deep machinery. Copy is understated and precise; the
capability list does the flexing. Matches the product design law (amber
accent, nothing moves unless the user moved it, dense flat tables).

Rules:

- **Declarative, present tense, no hype.** Never "supercharge," "unleash,"
  "revolutionize," "10x." No exclamation points. Emoji-free.
- **Precision is the flex.** Name real mechanisms — tiered compaction,
  Allow/Ask/Deny, scratchpad, envelopes — not vague claims like "advanced
  memory." Pair each with a plain-English half-sentence.
- **Claims are capability-shaped, not feature-shaped.** "Any market you can
  get data for" — never "supports crypto." Unshipped work is phrased as
  what the harness makes possible, or as explicit trajectory ("designed to
  become").
- **Comparisons are implicit.** The Claude Code parallel and the Bloomberg
  contrast are left for the reader to draw. Never "Bloomberg killer" or
  "Claude Code for X" in copy.
- **Local-first is stated as fact.** "Runs on your machine; state lives in
  `~/.nirvana`."
- **Words we own:** harness, workspace, artifact, skill, living, grounded.
- **Words we ban:** assistant (undersells), chatbot, copilot, supercharge,
  seamless, blazingly.
- **The name:** Nirvana reads as calm-after-noise. Don't belabor it; the
  aesthetic carries it.

## README architecture

1. **Masthead** — name, tagline, three-sentence stack summary. Carries the
   whole pitch alone.
2. **The stack** — the three verb-led layers, one short paragraph each.
   The self-learning trajectory lives here, marked as trajectory.
3. **Show, don't list** — screenshot/GIF of the canvas mid-research
   (placeholder until captured).
4. **What the harness gives you** — features reorganized under the three
   layers; Watchlists/Portfolio/ETF are "built-in surfaces," not the
   headline.
5. **Beyond equities** — capability-led examples: backtesting, systematic
   strategy research, crypto, prediction markets. "Wire the data, the
   harness does the rest."
6. **Quick start** — unchanged in substance, placed after the vision.
7. **Architecture / project structure / env vars / license** — mostly
   as-is.

Nothing is deleted capability-wise — only re-ordered and re-framed.

## Out of scope (deliberate)

- UI copy audit (renaming in-app text to match owned/banned words) — a
  follow-up if wanted; this doc is the rulebook for it.
- Staging sections ("today / next / vision") — superseded by the
  capability-led framing.
