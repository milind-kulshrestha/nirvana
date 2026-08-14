// Symbol-note helpers for the unified-notes model (#222/#224). A "research
// note" is a view whose `subjects` carry a ticker-shaped string; the symbol is
// derived from `subjects`, never from the slug (slug→symbol is one-way — see
// ResearchViewer). Shared by the /research index and the Watchlists panel so
// the ticker filter is single-sourced.

// Ticker shape: 1–5 uppercase letters, optional class suffix (BRK.B, RDS-A).
// Matches NVDA and BRK.B; rejects theme subjects like "AI infra" or "capex".
const TICKER_RE = /^[A-Z]{1,5}([.-][A-Z]{1,4})?$/;

export function isTickerSubject(subject) {
  return typeof subject === 'string' && TICKER_RE.test(subject);
}

// The symbol a note is about: its first ticker-shaped subject, or null if the
// note is theme-only (not a symbol note).
export function noteSymbol(view) {
  return (view?.subjects ?? []).find(isTickerSubject) ?? null;
}

// The (summary) note whose symbol-subject equals `symbol`, matched on subjects
// so a dotted ticker resolves even though its slug is munged (BRK.B → brk-b).
export function findSymbolNote(views, symbol) {
  return (views ?? []).find((v) => noteSymbol(v) === symbol) ?? null;
}

// ponytail: demo() self-check for the ticker filter — the one bit of real logic
// here. Run: `node src/lib/symbolNotes.js`.
export function demo() {
  console.assert(isTickerSubject('NVDA'), 'NVDA is a ticker');
  console.assert(isTickerSubject('BRK.B'), 'BRK.B is a ticker');
  console.assert(!isTickerSubject('AI infra'), 'theme is not a ticker');
  console.assert(!isTickerSubject('capex'), 'lowercase theme is not a ticker');
  console.assert(noteSymbol({ subjects: ['AI infra', 'NVDA'] }) === 'NVDA', 'picks ticker');
  console.assert(noteSymbol({ subjects: ['rates'] }) === null, 'theme-only → null');
  console.assert(
    findSymbolNote([{ slug: 'brk-b', subjects: ['BRK.B'] }], 'BRK.B')?.slug === 'brk-b',
    'resolves dotted ticker by subject',
  );
  console.log('symbolNotes demo ok');
}

/* eslint-disable no-undef */
if (typeof process !== 'undefined' && import.meta.url === `file://${process.argv?.[1]}`) {
  demo();
}
/* eslint-enable no-undef */
