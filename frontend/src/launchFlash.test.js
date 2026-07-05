import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, it, expect } from 'vitest';

// P0 (#111): the app must never show a black frame at launch. The native Tauri
// window and the pre-JS document must both paint #fafafa (the --background
// token, hsl(0 0% 98%)) before the webview/React mounts. These guards fail if
// either anti-flash setup is removed. ponytail: file-content asserts, not a
// browser — the real 60fps check is manual, this stops silent regressions.
const APP_BG = '#fafafa';

// Paths are relative to the frontend root (this file lives in src/).
const read = (p) => readFileSync(fileURLToPath(new URL('../' + p, import.meta.url)), 'utf8');

describe('launch flash prevention (#111)', () => {
  it('native Tauri window declares an #fafafa background so it never opens black', () => {
    const conf = JSON.parse(read('src-tauri/tauri.conf.json'));
    const win = conf.app.windows[0];
    expect(win.backgroundColor).toBe(APP_BG);
  });

  it('index.html inlines the background before the JS bundle loads', () => {
    const html = read('index.html');
    // A <style> in <head> painting html/body/#root, so the bg exists pre-JS.
    expect(html).toMatch(/<style>[^<]*#root[^<]*background:\s*#fafafa/i);
  });

  it('the inline background matches the --background design token', () => {
    // Guard against the inline value drifting from the token it mirrors.
    const css = read('src/index.css');
    expect(css).toMatch(/--background:\s*0 0% 98%/); // hsl -> #fafafa
  });
});
