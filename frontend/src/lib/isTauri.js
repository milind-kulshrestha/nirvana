// Runtime guard for the Tauri desktop shell (#80).
//
// The app ships both as a Tauri desktop app and a plain web app. Tauri v2
// injects `window.__TAURI_INTERNALS__`; older shells exposed `window.__TAURI__`.
// Use this before touching any Tauri plugin API so web mode never calls one.
export function isTauri() {
  if (typeof window === 'undefined') return false;
  return Boolean(window.__TAURI_INTERNALS__ || window.__TAURI__);
}
