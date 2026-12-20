import { create } from 'zustand';

/**
 * Local theme + density preferences. Backed by localStorage; the `dark`
 * class on <html> is what Tailwind's `darkMode: ["class"]` keys off.
 *
 * Modes: 'light' | 'dark' | 'system'. When 'system', we listen to the
 * user's OS preference and re-apply on change.
 *
 * Density: 'comfortable' | 'compact'. Currently surfaced via the
 * `data-density` attribute on <html> — CSS hooks are a follow-up.
 */
const THEME_KEY = 'nirvana_theme';
const DENSITY_KEY = 'nirvana_density';

const systemDark = () =>
  typeof window !== 'undefined' &&
  window.matchMedia?.('(prefers-color-scheme: dark)').matches;

const resolveDark = (mode) =>
  mode === 'dark' || (mode === 'system' && systemDark());

const applyTheme = (mode) => {
  if (typeof document === 'undefined') return;
  document.documentElement.classList.toggle('dark', resolveDark(mode));
};

const applyDensity = (density) => {
  if (typeof document === 'undefined') return;
  document.documentElement.dataset.density = density;
};

const safeGet = (key, fallback) => {
  try {
    if (typeof localStorage === 'undefined' || typeof localStorage.getItem !== 'function') {
      return fallback;
    }
    return localStorage.getItem(key) || fallback;
  } catch {
    return fallback;
  }
};

const safeSet = (key, value) => {
  try {
    if (typeof localStorage !== 'undefined' && typeof localStorage.setItem === 'function') {
      localStorage.setItem(key, value);
    }
  } catch {
    /* ignore storage errors in restricted environments */
  }
};

const initialMode = safeGet(THEME_KEY, 'dark');
const initialDensity = safeGet(DENSITY_KEY, 'comfortable');

const useThemeStore = create((set, get) => ({
  mode: initialMode,
  density: initialDensity,

  setMode: (mode) => {
    safeSet(THEME_KEY, mode);
    applyTheme(mode);
    set({ mode });
  },

  setDensity: (density) => {
    safeSet(DENSITY_KEY, density);
    applyDensity(density);
    set({ density });
  },

  /** Call once at app boot — applies stored prefs + subscribes to system changes. */
  init: () => {
    applyTheme(get().mode);
    applyDensity(get().density);

    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => {
      if (get().mode === 'system') applyTheme('system');
    };
    mql.addEventListener?.('change', onChange);
  },
}));

export default useThemeStore;
