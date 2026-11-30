import React from 'react';
import ReactDOM from 'react-dom/client';
import './index.css';
import App from './App';
import reportWebVitals from './reportWebVitals';
import { applyStoredTheme } from './lib/theme';

/* Apply the persisted theme BEFORE the first React paint so a reload never
   flashes the wrong background (dark default, light available). */
applyStoredTheme();

/* Lightweight boot instrumentation, read by the headless measurement probe
   (build/tmp/ui2711/ui_probe2.mjs): marks render start and the first frame in
   which the shell is on screen.  Tiny and inert in production. */
try {
  performance.mark('phoenix:boot');
  window.__PHOENIX_BOOT__ = { start: performance.now() };
} catch (_e) {
  /* ignore */
}

const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

requestAnimationFrame(() => {
  try {
    window.__PHOENIX_REMOVE_SPLASH__?.();
    performance.mark('phoenix:rendered');
    window.__PHOENIX_BOOT__.rendered = performance.now();
    // Second frame: React has committed and the browser has painted.
    requestAnimationFrame(() => {
      performance.mark('phoenix:first-paint');
      window.__PHOENIX_BOOT__.firstPaint = performance.now();
    });
  } catch (_e) {
    /* ignore */
  }
});

reportWebVitals();
