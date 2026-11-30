import { useEffect, useRef, useState } from 'react';

/* Progressive reveal for an already-complete string.

   The Phoenix backend returns the whole assistant reply in one JSON response
   (no SSE/WebSocket endpoint exists - see the doc's "backend change needed"
   section).  To keep the chat feeling alive without lying about progress, the
   UI shows an honest "thinking" state while the request is in flight and then
   reveals the buffered reply over ~1.4 s, with a Skip control.  A `title`
   explains the buffering on hover.

   Reveal cost is bounded: total duration is independent of reply length, and
   the state machine stops as soon as the text is complete. */

const TOTAL_MS = 1400;
const FRAME_MS = 32;

export function useReveal(text, { enabled = true, resetKey } = {}) {
  const [shown, setShown] = useState(() => (enabled ? '' : text || ''));
  const [done, setDone] = useState(() => !enabled);
  const timerRef = useRef(null);

  useEffect(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    const full = text || '';
    if (!enabled || !full) {
      setShown(full);
      setDone(true);
      return undefined;
    }
    const frames = Math.max(1, Math.round(TOTAL_MS / FRAME_MS));
    const step = Math.max(1, Math.ceil(full.length / frames));
    let i = 0;
    setShown('');
    setDone(false);
    timerRef.current = setInterval(() => {
      i += step;
      if (i >= full.length) {
        setShown(full);
        setDone(true);
        clearInterval(timerRef.current);
        timerRef.current = null;
      } else {
        setShown(full.slice(0, i));
      }
    }, FRAME_MS);
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      timerRef.current = null;
    };
    // resetKey lets the same text re-reveal for a retried message.
  }, [text, enabled, resetKey]);

  const skip = () => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
    setShown(text || '');
    setDone(true);
  };

  return { shown, done, skip };
}
