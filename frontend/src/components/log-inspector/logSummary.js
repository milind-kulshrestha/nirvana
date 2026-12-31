/**
 * Aggregate a conversation's log events into the timeline summary.
 *
 * Cost totals from every `llm_call` — the ground-truth per-call record — so
 * calls in interrupted turns that never reached `turn_end` still count (#233).
 * This mirrors the backend's `list_logged_conversations` rule so the
 * conversation list and the timeline report the same total. Summing `turn_end`
 * cost as well would double-count a completed turn's own calls, so it is not.
 *
 * Tokens and tools stay sourced from `turn_end` summaries (unchanged).
 *
 * @param {Array<Record<string, unknown>>} events
 * @returns {{turns:number, totalTokens:number, totalCost:number, totalTools:number, totalDuration:number}}
 */
export function computeLogSummary(events) {
  const num = (v) => {
    const n = typeof v === 'number' ? v : Number(v);
    return Number.isFinite(n) ? n : 0;
  };
  const summary = {
    turns: 0,
    totalTokens: 0,
    totalCost: 0,
    totalTools: 0,
    totalDuration: 0,
  };
  let turnEndTokens = 0;
  let callTokens = 0;
  let turnEndTools = 0;
  let rawTools = 0;
  for (const e of events) {
    if (e.event === 'llm_call' || e.event === 'memory_extraction') {
      summary.totalCost += num(e.cost);
      callTokens += num(e.in_tok) + num(e.out_tok);
    } else if (e.event === 'turn_start') {
      summary.turns += 1;
    } else if (e.event === 'tool_call') {
      rawTools += 1;
    } else if (e.event === 'turn_end') {
      turnEndTokens += num(e.in_tok) + num(e.out_tok);
      turnEndTools += num(e.tools);
      summary.totalDuration += num(e.dur_ms);
    }
  }
  summary.totalTokens = Math.max(turnEndTokens, callTokens);
  summary.totalTools = Math.max(turnEndTools, rawTools);
  return summary;
}
