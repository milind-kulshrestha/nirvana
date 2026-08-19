import { describe, it, expect } from 'vitest';
import { computeLogSummary } from './logSummary';

// Issue #233: the timeline summary must total cost from every llm_call, not
// from turn_end alone, so interrupted turns still count — and matching the
// backend's list_logged_conversations rule so the two displays agree.
describe('computeLogSummary', () => {
  it('sums cost from all llm_call events, including turns without turn_end', () => {
    const events = [
      { event: 'turn_start' },
      { event: 'llm_call', cost: 1.0, in_tok: 10, out_tok: 20 },
      { event: 'llm_call', cost: 0.5, in_tok: 10, out_tok: 20 },
      { event: 'turn_end', cost: 1.5, in_tok: 20, out_tok: 40, tools: 0 },
      // Incomplete turn: a call but no turn_end.
      { event: 'turn_start' },
      { event: 'llm_call', cost: 2.0, in_tok: 10, out_tok: 20 },
    ];
    // 1.0 + 0.5 + 2.0; the completed turn's calls are not double-counted
    // against turn_end's 1.5.
    expect(computeLogSummary(events).totalCost).toBeCloseTo(3.5, 6);
  });

  it('counts turns from turn_start (started turns), not just completed', () => {
    const events = [
      { event: 'turn_start' },
      { event: 'llm_call', cost: 0.1 },
      { event: 'turn_end', cost: 0.1 },
      { event: 'turn_start' },
      { event: 'llm_call', cost: 0.2 },
    ];
    expect(computeLogSummary(events).turns).toBe(2);
  });

  it('degrades safely on missing / non-numeric cost', () => {
    const events = [
      { event: 'llm_call', cost: '<MagicMock>' },
      { event: 'llm_call', cost: null },
      { event: 'llm_call' },
      { event: 'llm_call', cost: 0.4 },
    ];
    expect(computeLogSummary(events).totalCost).toBeCloseTo(0.4, 6);
  });

  it('a completed-turn-only log totals the same as its llm_calls', () => {
    const events = [
      { event: 'turn_start' },
      { event: 'llm_call', cost: 0.25, in_tok: 10, out_tok: 5, tools: 0 },
      { event: 'llm_call', cost: 0.75, in_tok: 10, out_tok: 5 },
      { event: 'turn_end', cost: 1.0, in_tok: 20, out_tok: 10, tools: 3 },
    ];
    const s = computeLogSummary(events);
    expect(s.totalCost).toBeCloseTo(1.0, 6);
    expect(s.totalTools).toBe(3);
    expect(s.totalTokens).toBe(30);
  });
});
