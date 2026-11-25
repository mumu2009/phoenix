import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

/* v10.2 cached hint strip.

   The one-sentence hint is the frontend's most expensive poll: regenerating
   it calls the summary model (~3.2 s of GPU time), and an external poller
   hammering /context/hint was measured at ~92% of GPU requests.  The server
   therefore caches the hint (frontend.hintCacheMs, default 30 s) and
   /context/hint returns cached=true / cacheAgeMs without a model call when
   the conversation window is unchanged.

   This component is the UI side of that contract:
     - polls /context/hint with refresh:false (NEVER refresh:true on a timer),
     - once per 30 s, aligned with the server TTL,
     - only while the tab is visible,
     - silently degrades (a hint is advisory; no error bar on poll failure). */

const POLL_MS = 30000;

export default function HintBar({ sessionId, text }) {
  const [hint, setHint] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let retryTimer = null;
    const refresh = async () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      if (!sessionId || !text) return;
      try {
        const out = await api.contextHint({ sessionId, text, mode: 'auto', refresh: false });
        if (cancelled) return;
        setHint(out);
        /* A cold hint can come back empty on the very first poll while the
           server builds the one-sentence summary.  One short retry makes the
           strip appear without falling back to refresh:true (which would
           defeat the cache). */
        if (!out?.contextHint && !retryTimer) {
          retryTimer = setTimeout(() => {
            retryTimer = null;
            refresh();
          }, 4000);
        }
      } catch (_e) {
        /* advisory only */
      }
    };
    refresh();
    const timer = setInterval(refresh, POLL_MS);
    const onVis = () => {
      if (!document.hidden) refresh();
    };
    document.addEventListener('visibilitychange', onVis);
    return () => {
      cancelled = true;
      clearInterval(timer);
      if (retryTimer) clearTimeout(retryTimer);
      document.removeEventListener('visibilitychange', onVis);
    };
  }, [sessionId, text]);

  const value = hint?.contextHint || '';
  if (!value) return null;
  const age = Math.max(0, Math.round((Number(hint?.cacheAgeMs) || 0) / 1000));
  return (
    <div className="hint-bar" title="缓存提示（refresh=false）">
      <span className="hint-label">提示</span>
      <span className="hint-text">{value}</span>
      <span className={`pill ${hint?.cached ? 'ok' : ''}`}>
        {hint?.cached ? `cached ${age}s` : 'fresh'}
      </span>
    </div>
  );
}
