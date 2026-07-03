import { describe, it, expect, afterEach } from 'vitest';
import { isTauri } from './isTauri';

// Runtime guard so the app can branch desktop-vs-web (#80). The app is served
// both as a Tauri desktop shell and a plain web app; Tauri APIs must never be
// called in web mode.

afterEach(() => {
  delete window.__TAURI_INTERNALS__;
  delete window.__TAURI__;
});

describe('isTauri', () => {
  it('is false in a plain web context (no Tauri globals)', () => {
    expect(isTauri()).toBe(false);
  });

  it('is true when the Tauri v2 internals global is present', () => {
    window.__TAURI_INTERNALS__ = {};
    expect(isTauri()).toBe(true);
  });

  it('is true when the legacy __TAURI__ global is present', () => {
    window.__TAURI__ = {};
    expect(isTauri()).toBe(true);
  });
});
