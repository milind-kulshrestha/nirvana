import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, it, expect } from 'vitest';

// P2 (#113): the accent is Bloomberg Amber (#f59e0b), not Apple Blue. Guard the
// token values and that no source hard-codes the retired blue hexes.
const root = (p) => fileURLToPath(new URL('../' + p, import.meta.url));
const read = (p) => readFileSync(root(p), 'utf8');

describe('amber accent (#113)', () => {
  it('index.css ships amber for --primary/--ring/--chart-1 (light + dark)', () => {
    const css = read('src/index.css');
    // Light: hsl(38 92% 50%) = #f59e0b; dark lifts to 55%.
    expect(css).toMatch(/--primary:\s*38 92% 50%/);
    expect(css).toMatch(/--primary:\s*38 92% 55%/);
    expect(css).toMatch(/--ring:\s*38 92% 50%/);
    expect(css).toMatch(/--chart-1:\s*38 92% 50%/);
    // Retired Apple-blue token values are gone.
    expect(css).not.toContain('211 100% 45%');
    expect(css).not.toContain('214 100% 52%');
  });

  it('no source file hard-codes the retired blue hexes', () => {
    const offenders = [];
    const walk = (dir) => {
      for (const ent of readdirSync(root(dir), { withFileTypes: true })) {
        const rel = `${dir}/${ent.name}`;
        if (ent.isDirectory()) walk(rel);
        // Skip test files — they name the retired hexes as assertions.
        else if (/\.(jsx?|css)$/.test(ent.name) && !/\.test\.jsx?$/.test(ent.name)) {
          if (/0071e3|0b84ff/i.test(read(rel))) offenders.push(rel);
        }
      }
    };
    walk('src');
    expect(offenders).toEqual([]);
  });
});
