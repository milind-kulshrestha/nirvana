# Automation Panel Persona Editor Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make every workflow-persona field (`agent_slug`, `model`, `skill_slugs`, `custom_instruction_slugs`, `prompt`) and the typed schedule visible and editable in the ViewPage Automation panel, reusing the chat composer's selector components rather than re-implementing them.

**Architecture:** The panel PUTs the whole view (full-replace, already the contract at `ViewPage.jsx:221`), so it only needs to hold a `draftWorkflow` and thread its fields into controlled selectors. The chat composer's `CompositionChips` + `ConfigureToolsModal` are refactored from reading `useChatStore` directly to `value`/`onChange` props; `ComposeBar` becomes the store adapter, the Automation panel passes draft-backed values. Schedule controls are a new `ScheduleEditor` driven entirely by the option set `GET /api/settings/schedule-options` exports (issue #176), so no schedule literal lives in the panel.

**Tech Stack:** React 19, Zustand, Vite, TailwindCSS + shadcn/ui, Vitest + happy-dom.

---

## Context the executor needs

- **Issue:** #174 (epic #86). AC verbatim:
  1. Every persona field visible + editable; PUT round-trips the whole workflow, no field dropped.
  2. Selectors are the refactored composer components, not re-implementations; chat composer still works unchanged.
  3. Schedule controls offer exactly the options #176 exports; no hardcoded schedule literals.
  4. Backend validation errors surface inline in the panel.

- **Typed schedule shape (#176), `backend/app/lib/files/views.py:192-248`:**
  - recurring: `{type:"recurring", freq, time, day_of_week?, day_of_month?, month?}` — `freq ∈ {daily,weekly,monthly,quarterly,annual}`, `time` = `"HH:MM"` 24h ET, `day_of_week ∈ {mon..sun}`, `day_of_month` = 1-28 or `"last"`.
  - event: `{type:"event", on, when}` — `on ∈ {earnings}`, `when ∈ {same_day_evening, next_morning}`.
- **Option set endpoint:** `GET /api/settings/schedule-options` (`backend/app/routes/settings.py:67`) returns `{types, freqs, days_of_week, day_of_month:{min,max,special}, event_types, event_offsets}`, single-sourced from `views.py`.
- **PUT error contract:** `PUT /api/files/views/{slug}` returns `422` with `{detail: "<FrontmatterError message>"}` (`backend/app/routes/files.py:172-173`); the message names the field. Surface `detail` directly.
- **Latent bug this replaces:** `ViewPage.jsx:213` calls `humanizeCron(workflow.schedule)`, but #176 made `schedule` a typed object; `cronHuman.js` guards `typeof expr !== 'string'` and returns `null`, so the schedule line renders blank today. Task 1 replaces it.
- **No existing tests** for `ViewPage`, `CompositionChips`, or `ConfigureToolsModal`. Vitest + happy-dom, `*.test.js` beside source. Run: `npx vitest run <file>` from `frontend/`.

---

### Task 1: `humanizeSchedule` — typed-union schedule → human string

Replaces the stale `humanizeCron(workflow.schedule)` call (object → null). Pure function, no store, no fetch — the cheapest TDD slice, do it first.

**Files:**
- Create: `frontend/src/lib/humanizeSchedule.js`
- Test: `frontend/src/lib/humanizeSchedule.test.js`
- Modify: `frontend/src/pages/ViewPage.jsx:11` (swap import), `:213` (swap call)

**Step 1: Write the failing test**

```js
// frontend/src/lib/humanizeSchedule.test.js
import { describe, it, expect } from 'vitest';
import { humanizeSchedule } from './humanizeSchedule';

describe('humanizeSchedule', () => {
  it('daily recurring with time', () => {
    expect(humanizeSchedule({ type: 'recurring', freq: 'daily', time: '16:15' }))
      .toBe('Daily at 4:15 PM');
  });
  it('weekly recurring names the day', () => {
    expect(humanizeSchedule({ type: 'recurring', freq: 'weekly', day_of_week: 'mon', time: '09:30' }))
      .toBe('Weekly on Mon at 9:30 AM');
  });
  it('monthly recurring with day_of_month "last"', () => {
    expect(humanizeSchedule({ type: 'recurring', freq: 'monthly', day_of_month: 'last', time: '17:00' }))
      .toBe('Monthly on the last day at 5:00 PM');
  });
  it('event schedule reads on + when', () => {
    expect(humanizeSchedule({ type: 'event', on: 'earnings', when: 'next_morning' }))
      .toBe('On earnings, next morning');
  });
  it('null / missing → null', () => {
    expect(humanizeSchedule(null)).toBe(null);
    expect(humanizeSchedule(undefined)).toBe(null);
  });
  it('unknown shape falls back to null (never throws)', () => {
    expect(humanizeSchedule({ foo: 'bar' })).toBe(null);
  });
});
```

**Step 2: Run to verify it fails** — `npx vitest run src/lib/humanizeSchedule.test.js` → FAIL (module not found).

**Step 3: Minimal implementation**

```js
// frontend/src/lib/humanizeSchedule.js
// Typed-union workflow schedule (#176) → short human string for the Automation
// panel. Mirrors the shapes app/lib/files/views.py validates; anything it can't
// read falls back to null so the caller can hide the line rather than lie.
const FREQ_LABEL = {
  daily: 'Daily', weekly: 'Weekly', monthly: 'Monthly',
  quarterly: 'Quarterly', annual: 'Annual',
};
const DOW_LABEL = {
  mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun',
};
const WHEN_LABEL = { same_day_evening: 'same day evening', next_morning: 'next morning' };

function time12(hhmm) {
  if (typeof hhmm !== 'string' || !hhmm.includes(':')) return null;
  const [hh, mm] = hhmm.split(':');
  const h = Number(hh), m = Number(mm);
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  const period = h < 12 ? 'AM' : 'PM';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${String(m).padStart(2, '0')} ${period}`;
}

export function humanizeSchedule(schedule) {
  if (!schedule || typeof schedule !== 'object') return null;
  if (schedule.type === 'recurring') {
    const freq = FREQ_LABEL[schedule.freq];
    const at = time12(schedule.time);
    if (!freq || !at) return null;
    let mid = '';
    if (schedule.freq === 'weekly' && DOW_LABEL[schedule.day_of_week]) {
      mid = ` on ${DOW_LABEL[schedule.day_of_week]}`;
    } else if (schedule.day_of_month === 'last') {
      mid = ' on the last day';
    } else if (typeof schedule.day_of_month === 'number') {
      mid = ` on day ${schedule.day_of_month}`;
    }
    return `${freq}${mid} at ${at}`;
  }
  if (schedule.type === 'event') {
    const when = WHEN_LABEL[schedule.when];
    if (!schedule.on || !when) return null;
    return `On ${schedule.on}, ${when}`;
  }
  return null;
}
```

**Step 4: Run to verify pass** — `npx vitest run src/lib/humanizeSchedule.test.js` → PASS.

**Step 5:** In `ViewPage.jsx` replace the import at `:11` (`import { humanizeCron } from '../lib/cronHuman';` → `import { humanizeSchedule } from '../lib/humanizeSchedule';`) and the call at `:213` (`humanizeCron(workflow.schedule)` → `humanizeSchedule(workflow.schedule)`). Leave `cronHuman.js` in place (other callers? grep first: `grep -rn cronHuman src/`; if none remain, delete it).

**Step 6: Commit** — `feat(views): humanizeSchedule for typed-union schedule (#174)`

---

### Task 2: `ScheduleEditor` — controlled type toggle + per-type pickers

The most user-facing new surface; options come from props (fetched once in the panel), never hardcoded. `value` is the typed-union object, `onChange` gets the next object.

**Files:**
- Create: `frontend/src/components/views/ScheduleEditor.jsx`
- Test: `frontend/src/components/views/ScheduleEditor.test.js`

**Interface:**
```jsx
<ScheduleEditor value={draftWorkflow.schedule} options={scheduleOptions} onChange={(sched) => setField('schedule', sched)} disabled={saving} />
```

**Step 1: Write the failing test** (behavior, not layout):

```js
// frontend/src/components/views/ScheduleEditor.test.js
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ScheduleEditor } from './ScheduleEditor';

const OPTIONS = {
  types: ['recurring', 'event'],
  freqs: ['daily', 'weekly', 'monthly', 'quarterly', 'annual'],
  days_of_week: ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'],
  day_of_month: { min: 1, max: 28, special: ['last'] },
  event_types: ['earnings'],
  event_offsets: ['same_day_evening', 'next_morning'],
};

it('switching type to event emits an event-shaped default', () => {
  const onChange = vi.fn();
  render(<ScheduleEditor value={{ type: 'recurring', freq: 'daily', time: '09:00' }} options={OPTIONS} onChange={onChange} />);
  fireEvent.click(screen.getByRole('button', { name: /on an event/i }));
  expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ type: 'event', on: 'earnings' }));
});

it('changing freq emits merged recurring object', () => {
  const onChange = vi.fn();
  render(<ScheduleEditor value={{ type: 'recurring', freq: 'daily', time: '09:00' }} options={OPTIONS} onChange={onChange} />);
  fireEvent.change(screen.getByLabelText(/frequency/i), { target: { value: 'weekly' } });
  expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ type: 'recurring', freq: 'weekly', time: '09:00' }));
});

it('renders only options from props (no hardcoded freqs)', () => {
  render(<ScheduleEditor value={{ type: 'recurring', freq: 'daily', time: '09:00' }} options={{ ...OPTIONS, freqs: ['daily'] }} onChange={() => {}} />);
  const opts = screen.getByLabelText(/frequency/i).querySelectorAll('option');
  expect([...opts].map((o) => o.value)).toEqual(['daily']);
});
```

**Step 2: Run → FAIL.**

**Step 3: Implement.** Component holds no state — fully controlled off `value`. Type toggle = two buttons ("On a schedule" → recurring, "On an event" → event); switching types emits a sensible default for that type built from the FIRST option in the relevant option list (`{type:'recurring', freq: options.freqs[0], time:'09:00'}` / `{type:'event', on: options.event_types[0], when: options.event_offsets[0]}`). Recurring branch: `<select aria-label="Frequency">` over `options.freqs`; `<input type="time" aria-label="Time">` bound to `value.time`; when `freq==='weekly'` show `<select aria-label="Day of week">` over `options.days_of_week`; when `freq ∈ {monthly,quarterly,annual}` show `<select aria-label="Day of month">` built from `options.day_of_month` (`min..max` + `special`). Event branch: `<select aria-label="Event">` over `options.event_types`, `<select aria-label="When">` over `options.event_offsets`. Every change calls `onChange({ ...value, [field]: next })`. Use shadcn semantic tokens only. Native `<select>`/`<input type="time">` (ponytail: native form controls over a picker lib — rung 4).

**Step 4: Run → PASS.**

**Step 5: Commit** — `feat(views): ScheduleEditor controlled by #176 option set (#174)`

---

### Task 3: Refactor `ConfigureToolsModal` to controlled props

Currently reads `selectedSkills/Instructions` + setters from `useChatStore` (`ConfigureToolsModal.jsx:72-75`). Make it controlled: caller passes current selections + an apply callback. Keep `useFilesStore` reads (the skills/instructions *catalog* — shared reference data both callers want; not per-thread state).

**Files:**
- Modify: `frontend/src/components/composer/ConfigureToolsModal.jsx`
- Test: `frontend/src/components/composer/ConfigureToolsModal.test.js`

**New interface:**
```jsx
<ConfigureToolsModal
  open={toolsOpen}
  onOpenChange={setToolsOpen}
  skills={skills}                 // string[] currently selected
  instructions={instructions}     // string[]
  onApply={(skills, instructions) => {...}}  // commit; modal closes itself
/>
```

**Step 1: Failing test** — render with `open`, `skills={['a']}`, toggle a catalog item, click Apply, assert `onApply` called with the new arrays; assert Cancel calls `onOpenChange(false)` without `onApply`. (Mock `useFilesStore` catalog with 2 skills / 1 instruction.)

**Step 2: Run → FAIL.**

**Step 3: Implement** — In `ConfigureToolsForm`, delete the four `useChatStore` lines (`:72-75`); take `skills`, `instructions`, `onApply` as props; seed drafts from the `skills`/`instructions` props; `apply()` calls `onApply(draftSkills, draftInstructions)` then `onOpenChange(false)`. Thread the three new props through the `ConfigureToolsModal` wrapper into `ConfigureToolsForm`.

**Step 4: Run → PASS.**

**Step 5: Commit** — `refactor(composer): ConfigureToolsModal controlled via props (#174)`

---

### Task 4: Refactor `CompositionChips` to controlled props + `ComposeBar` adapter

The blast-radius task. `CompositionChips` stops reading `useChatStore` (`:19-27`); `ComposeBar` (the chat caller) reads the store and passes values down — so the chat composer behaves identically (AC #2 regression guard). Keep `useFilesStore` + the internal models fetch (shared catalog).

**Files:**
- Modify: `frontend/src/components/composer/CompositionChips.jsx`
- Modify: `frontend/src/components/layout/ComposeBar.jsx:56`
- Test: `frontend/src/components/composer/CompositionChips.test.js`

**New interface:**
```jsx
<CompositionChips
  agent={selectedAgent} onAgentChange={(slug, meta) => ...}
  model={selectedModel} onModelChange={(id) => ...}
  skills={selectedSkills} instructions={selectedInstructions}
  onToolsChange={(skills, instructions) => ...}
  disabled={isStreaming}
/>
```

**Step 1: Failing test** — render `CompositionChips` with explicit props (mock `useFilesStore` agents + intercept `/api/settings/models` fetch), open the agent dropdown, select an agent, assert `onAgentChange` fires with the slug; assert `disabled` disables the chip triggers. This test is the durable proof the component is now controlled.

**Step 2: Run → FAIL** (component still reads the store).

**Step 3: Implement:**
- Delete the `useChatStore()` destructure (`:19-27`). Add the props above. Replace `isStreaming` → `disabled`, `selectedAgent` → `agent`, `setSelectedAgent(slug, a)` → `onAgentChange(slug, a)`, `selectedModel` → `model`, `setSelectedModel(id)` → `onModelChange(id)`, `selectedSkills/Instructions` → `skills`/`instructions`. Pass `skills`, `instructions`, and `onApply={onToolsChange}` down to `<ConfigureToolsModal>`.
- In `ComposeBar.jsx`, read the six fields from `useChatStore` at the call site and pass them: `onAgentChange={setSelectedAgent}`, `onModelChange={setSelectedModel}`, `onToolsChange={(s,i)=>{setSelectedSkills(s);setSelectedInstructions(i);}}`, `disabled={isStreaming}`. Net behavior for chat is unchanged.

**Step 4: Run** the new test AND the full composer/chat suite → PASS: `npx vitest run src/components/composer src/components/layout src/stores/chatStore.test.js`.

**Step 5: Commit** — `refactor(composer): CompositionChips controlled; ComposeBar adapts store (#174)`

---

### Task 5: Wire the Automation panel

Now the panel holds a `draftWorkflow` and renders the refactored selectors + `ScheduleEditor`, PUTs the whole workflow, and surfaces the 422 detail inline.

**Files:**
- Modify: `frontend/src/pages/ViewPage.jsx` (`AutomationPanel`, ~`:205-327`)
- Test: `frontend/src/pages/AutomationPanel.test.js` (export `AutomationPanel` or test via `ViewPage`; simplest: `export function AutomationPanel` and import it)

**Step 1: Failing test** — render `AutomationPanel` with a view whose `workflow` has `agent_slug/model/skill_slugs/custom_instruction_slugs/prompt/schedule`; mock `fetch` for `/api/settings/schedule-options` and the PUT. Assert: (a) entering edit mode shows the composer chips + schedule editor; (b) on Save, the PUT body's `workflow` contains every original field plus edits, none dropped (AC #1); (c) a mocked `422 {detail:"'schedule.freq' must be one of ..."}` renders that detail text in the panel (AC #4).

**Step 2: Run → FAIL.**

**Step 3: Implement:**
- Replace the single `draft` string with `const [draftWorkflow, setDraftWorkflow] = useState(workflow)` and a `setField = (k,v) => setDraftWorkflow(w => ({...w, [k]: v}))`.
- Fetch options once: `useEffect(() => { fetch(\`${API_BASE}/api/settings/schedule-options\`, {credentials:'include'}).then(r=>r.ok?r.json():null).then(setScheduleOptions).catch(()=>{}); }, [])`.
- In edit mode render `<CompositionChips agent={draftWorkflow.agent_slug} onAgentChange={(slug)=>setField('agent_slug',slug)} model={draftWorkflow.model} onModelChange={(id)=>setField('model',id)} skills={draftWorkflow.skill_slugs ?? []} instructions={draftWorkflow.custom_instruction_slugs ?? []} onToolsChange={(s,i)=>setDraftWorkflow(w=>({...w, skill_slugs:s, custom_instruction_slugs:i}))} disabled={saving} />`, the prompt `<Textarea>` bound to `draftWorkflow.prompt`, and `{scheduleOptions && <ScheduleEditor value={draftWorkflow.schedule} options={scheduleOptions} onChange={(s)=>setField('schedule',s)} disabled={saving} />}`.
- `save()`: `nextView = { ...view, workflow: draftWorkflow }`; on `!res.ok` do `const body = await res.json().catch(()=>null); throw new Error(body?.detail || \`HTTP ${res.status}\`)` so the 422 field message surfaces via the existing `saveError` render.
- Cancel resets `setDraftWorkflow(workflow)`.

**Step 4: Run → PASS** (`npx vitest run src/pages/AutomationPanel.test.js`), then full suite `npx vitest run`.

**Step 5: Commit** — `feat(views): Automation panel edits full workflow persona + schedule (#174)`

---

## Out of scope (do not build)

- `workflow.tools` `{allow, deny}` policy editor — separate follow-up (#177).
- Any backend change — the PUT full-replace + typed-schedule validator + options endpoint already exist from #173/#176.

## Done when

All four AC boxes check; `npx vitest run` green; the chat composer still works unchanged (Task 4 test + manual `npx tauri dev` sanity on the compose bar).
