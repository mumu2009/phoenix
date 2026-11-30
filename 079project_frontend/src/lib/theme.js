/* Theme (v10.3): dark default, light available, persisted, and applied before
   React mounts (index.js calls applyStoredTheme) so the first paint does not
   flash the wrong background. */

const THEME_KEY = 'phoenix.theme';
const SUPPORTED = ['dark', 'light'];

export function getStoredTheme() {
  try {
    const v = window.localStorage.getItem(THEME_KEY);
    if (SUPPORTED.includes(v)) return v;
  } catch (_e) {
    /* ignore */
  }
  try {
    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) return 'light';
  } catch (_e) {
    /* ignore */
  }
  return 'dark';
}

export function applyTheme(theme) {
  const value = SUPPORTED.includes(theme) ? theme : 'dark';
  try {
    document.documentElement.dataset.theme = value;
    document.documentElement.style.colorScheme = value;
  } catch (_e) {
    /* ignore */
  }
  return value;
}

export function storeTheme(theme) {
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch (_e) {
    /* ignore */
  }
}

export function applyStoredTheme() {
  return applyTheme(getStoredTheme());
}
