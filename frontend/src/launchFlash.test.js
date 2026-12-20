import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, it, expect } from 'vitest';

// Launch flash prevention: the native Tauri window and pre-JS document both
// paint the Obsidian Terminal default background (#080a0f) before React mounts.
const APP_BG = '#080a0f';

const read = (p) => readFileSync(fileURLToPath(new URL('../' + p, import.meta.url)), 'utf8');

describe('launch flash prevention (#111)', () => {
  it('native Tauri window declares the Obsidian Terminal background so it never flashes', () => {
    const conf = JSON.parse(read('src-tauri/tauri.conf.json'));
    const win = conf.app.windows[0];
    expect(win.backgroundColor).toBe(APP_BG);
  });

  it('index.html inlines the Obsidian background before the JS bundle loads', () => {
    const html = read('index.html');
    expect(html).toMatch(/<style>[^<]*#root[^<]*background:\s*#080a0f/i);
  });

  it('the inline background aligns with the dark --background design token', () => {
    const css = read('src/index.css');
    expect(css).toMatch(/--background:\s*222 30% 4\.5%/);
  });
});
