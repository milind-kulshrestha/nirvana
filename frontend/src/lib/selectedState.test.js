import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, it, expect } from 'vitest';
import { selectedClasses } from './selectedState';

// P1 (#112): one canonical selected treatment — tint + accent text, NO border,
// no divergent /15 opacity. Radius/weight come from each component's own shape.
// The class helpers stay local to their components (react-refresh lint), so the
// surfaces are guarded by asserting they reference the shared token and no
// longer carry the retired divergent selection tokens.
// Paths are relative to the frontend root (this file lives in src/lib/).
const read = (p) => readFileSync(fileURLToPath(new URL('../../' + p, import.meta.url)), 'utf8');

// Every surface whose selection state was unified must reference the token.
const TOKEN_USERS = [
  'src/components/layout/GlobalTopNav.jsx',
  'src/pages/ViewsLayout.jsx',
  'src/pages/CalendarDashboard.jsx',
  'src/pages/WatchlistsNew.jsx',
];
// These three have no legitimate non-selection use of the divergent tokens, so
// they can be asserted fully clean. (WatchlistsNew keeps bg-primary/15 on its
// "Add a ticker" CTA button — a call to action, not a selection state.)
const CLEAN_SURFACES = TOKEN_USERS.slice(0, 3);

describe('canonical selected state (#112)', () => {
  it('is the one tint+accent token: bg-primary/10 + text-primary, no border', () => {
    expect(selectedClasses).toContain('bg-primary/10');
    expect(selectedClasses).toContain('text-primary');
    expect(selectedClasses).not.toMatch(/border/);
    expect(selectedClasses).not.toContain('bg-primary/15');
  });

  it.each(TOKEN_USERS)('%s references the shared token', (f) => {
    expect(read(f)).toMatch(/from ['"][^'"]*lib\/selectedState['"]/);
  });

  it.each(CLEAN_SURFACES)('%s carries no retired selection tokens', (f) => {
    const src = read(f);
    expect(src).not.toContain('border-primary/40');
    expect(src).not.toContain('border-primary/30');
    // GlobalTopNav/ViewsLayout/Calendar have no legitimate bg-primary/15 use.
    expect(src).not.toContain('bg-primary/15');
  });
});
