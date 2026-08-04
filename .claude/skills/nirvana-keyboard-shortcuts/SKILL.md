---
name: nirvana-keyboard-shortcuts
description: Use when adding or changing a keyboard shortcut in the Nirvana app — app actions (command palette, navigation), or browser-native behaviours like zoom. Covers the useKeyboardShortcuts hook, when to use the native Tauri window config instead, and the two gotchas (core: permission prefix, rebuild) that silently break desktop mode.
---

# Nirvana Keyboard Shortcuts

Nirvana runs in a browser (Vite `:5173`, cloud) **and** in a Tauri v2 webview
(desktop). Pick the layer by what the shortcut does — app logic goes in JS, a
browser-native behaviour goes in Tauri config. Getting this wrong ships a
shortcut that works in `npm run dev` and dies in the packaged app.

## Decide the layer

| Shortcut does… | Use | Why |
|---|---|---|
| An app action (open palette, navigate, toggle a store) | JS hook | Same code, both modes |
| A browser-native behaviour the webview already knows (zoom, print, find) | Tauri window config | Native, zero JS, `<input>`-free; the browser already does it in web mode |

Don't reimplement in JS what the webview does natively — that's the first rung.

## App actions — `useKeyboardShortcuts`

Reuse `frontend/src/hooks/useKeyboardShortcuts.js`. Don't add a new `keydown`
listener.

```jsx
useKeyboardShortcuts({
  'mod+k': () => openPalette(),      // mod = Cmd on Mac, Ctrl elsewhere
  'shift+mod+a': () => addNote(),
  'escape': () => close(),
});
```

Register it in a component that is **always mounted** in the authenticated
shell (e.g. `CommandPalette`, rendered by `pages/Workspace.jsx`) so the binding
is live app-wide — not inside a page that unmounts on navigation.

Hook constraints (read the source before assuming): mod/shift must match
**exactly** (`mod+k` won't fire when Shift is held); one non-modifier key per
combo, matched via `e.key.toLowerCase()` (`'='`, `'-'`, `'0'`, letters);
`e.preventDefault()` fires on match. It does **not** ignore typing in inputs —
if a new plain-key combo could collide with text entry, guard the target.

## Browser-native behaviours — Tauri window config

For zoom / print / find-in-page, flip the native flag instead of writing JS.
Zoom (Cmd/Ctrl + `-`/`=`, 20% steps, 20%–1000%) is:

`frontend/src-tauri/tauri.conf.json` → `app.windows[0]`:
```json
"zoomHotkeysEnabled": true
```

`frontend/src-tauri/capabilities/default.json` → `permissions`:
```json
"core:webview:allow-set-webview-zoom"
```

### Two gotchas that cost a build cycle

1. **`core:` prefix on core permissions.** The capability is
   `core:webview:allow-set-webview-zoom`, **not** `webview:allow-set-webview-zoom`.
   Dropping `core:` fails the Rust build with *"Permission … not found, expected
   one of …"* — the error dumps every valid name; grep it for the right one.
2. **Config changes need a Tauri rebuild.** `tauri.conf.json` / `capabilities/`
   are compiled in, not hot-reloaded like the frontend. Restart `npx tauri dev`
   (or rebuild) to see the change; web mode (`npm run dev`) ignores these files
   entirely and zooms via the real browser.

Native zoom covers in/out only — there's no reset. Want Cmd+0 → 100%? Add a JS
handler calling `getCurrentWebview().setZoom(1)` (the same `core:` permission
already allows it).
