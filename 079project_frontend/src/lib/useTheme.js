import { useCallback, useEffect, useState } from 'react';
import { applyTheme, getStoredTheme, storeTheme } from './theme';

/* Theme hook: state + DOM attribute + localStorage in one place.  The initial
   value comes from the already-applied attribute (index.js applies the stored
   theme before React mounts), so hydration does not flash. */
export function useToggleTheme() {
  const [theme, setThemeState] = useState(() => {
    try {
      const current = document.documentElement.dataset.theme;
      return current === 'light' || current === 'dark' ? current : getStoredTheme();
    } catch (_e) {
      return getStoredTheme();
    }
  });

  const setTheme = useCallback((next) => {
    const applied = applyTheme(next);
    storeTheme(applied);
    setThemeState(applied);
  }, []);

  const toggle = useCallback(() => {
    setTheme(theme === 'dark' ? 'light' : 'dark');
  }, [theme, setTheme]);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  return { theme, setTheme, toggle };
}
