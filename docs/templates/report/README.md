# Report pipeline v2

One template family, three report kinds, one delivery channel. This is the
instruction set an agent (or subagent) follows to produce and publish a report —
there is **no publisher script and no renderer**. You write the HTML by hand from
`skeleton.html`, then publish per `PUBLISHING.md`. Report content is judgment
(what to build, what's blocked, what shipped), not a data merge, so a placeholder
engine would only get in the way.

## The three kinds

| Kind | When | What it argues | Gate? |
|------|------|----------------|-------|
| **design** | *before* building, once a brief is locked | decisions + recommendations — the reader approves or redirects | yes — this is the gate |
| **status** | mid-drain | burndown: PRs open, blocked stories, red tests | no |
| **ship** | after a drain/merge | what merged, what closed, review cost | no |

All three share `skeleton.html` (dark analyst theme, amber accent,
self-contained). They differ in the `KIND` pill and the section set below, not
in chrome.

## Required sections per kind

Start from `skeleton.html`, set the pill (`p-design` / `p-status` / `p-ship`),
and fill these sections. Ground every claim in a real repo path (`path:line`);
never invent paths.

**design** (the gate)
1. Lead — what you need approved, in one paragraph.
2. The brief — the locked scope (source → transform → surface, or the
   equivalent for non-data work).
3. Decisions & recommendations — each open choice as a numbered block with your
   recommended default. The reader's reply resolves these.
4. Build plan — the concrete files to create/change.
5. Risks & open questions.

**status** (mid-drain burndown)
1. Lead — where the drain stands in one paragraph.
2. Burndown table — each child issue: `done | open | blocked`, with its PR link.
3. Blocked stories — what's stuck and what would unblock it.
4. Test health — red tests (or "all green"), with the failing files.

**ship** (post-merge)
1. Lead — what landed in one paragraph.
2. Merged — table of PRs merged + issues closed.
3. Not merged — what stayed draft/blocked and why.
4. Review cost — rough agent/time spend, if known.

## Empty & error states

- **empty** (nothing to report yet, e.g. no PRs open): keep the section, show
  the `.empty` placeholder row from the skeleton. Don't omit the section — an
  empty burndown is itself the signal.
- **error** (the gh-pages push fails): report the failure to the user and say
  the report is **not published**. Never claim a URL is live before you've
  curled it (`PUBLISHING.md` step 5).

## Delivery & feedback

- Delivery is gh-pages only. Email via `scripts/now_what.py send` is **dead**
  (no local mail relay) — it's a disabled no-op that redirects here.
- Feedback is the user's plain-words reply next session. For a design report,
  that reply is the gate verdict: approve → build; redirect → revise the brief.

See `PUBLISHING.md` for the exact publish flow.
