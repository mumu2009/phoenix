import { api } from '../api/client';
import { hub } from './poll';

/* The complete background-refresh contract of the UI in one place.

   Design rule (v10.3): a component NEVER calls setInterval/fetch directly for
   periodic data.  It subscribes to a resource below, which is scheduled by the
   single poll hub.  Adding a new poll is therefore a visible, auditable line
   here - and the measurement doc can enumerate every request the UI can make.

   Budget after this change (60 s, visible tab):
     panel        2   (14 KB each, includes gateway/llama/WAL/S1/missions/hint)
     system       2   (5 KB each, includes window5 + controller counters)
     estop        1   (180 B, ONLY while the Mission control tab is mounted)
     hint         0-1 (event-driven: one per assistant turn, cached server-side)
     missionFull  0   (manual only: 2.35 MB, 5 min cache)
     deliverable  0-2 (30 KB, only while the mission detail is open)
   The v10.2 build made 12/min on chat and 22/min on Mission (including four
   2.35 MB mission polls per minute). */

export const KEYS = {
  PANEL: 'panel',
  SYSTEM: 'system',
  ESTOP: 'estop',
  HINT: 'hint',
  MISSION_FULL: 'missionFull',
  DELIVERABLE: 'deliverable'
};

/* Defined once at module load; importing this module wires the hub. */
hub
  .define(
    KEYS.PANEL,
    (v) => api.pollGet('/api/status/panel', { ...v, timeoutMs: 15000 }),
    { intervalMs: 30000, maxIntervalMs: 180000, timeoutMs: 15000, persist: true, seed: null }
  )
  .define(
    KEYS.SYSTEM,
    (v) => api.pollGet('/api/system/status', { ...v, timeoutMs: 12000 }),
    { intervalMs: 30000, maxIntervalMs: 180000, timeoutMs: 12000, persist: true, seed: null }
  )
  .define(KEYS.ESTOP, () => api.pollGet('/api/safety/estop/status', { timeoutMs: 8000 }), {
    intervalMs: 60000,
    maxIntervalMs: 240000,
    timeoutMs: 8000,
    persist: false,
    seed: null
  })
  .define(
    KEYS.MISSION_FULL,
    (v) => api.pollGet('/api/mission/status', { ...v, timeoutMs: 45000 }),
    // auto:false => only fetchNow()/refresh() reaches the full endpoint.
    // persist:false => the payload is 15.9 MB decoded on the 2026-11-30 state
    // (66 missions); localStorage would exceed its quota, so the stringify +
    // failed write bought nothing.  The in-memory 5-min TTL already dedupes
    // repeat visits inside one SPA session.
    { intervalMs: 300000, timeoutMs: 45000, auto: false, persist: false, seed: null }
  );

/* The mission deliverable is fetched per selected mission id through
   api.missionFile (a POST, so it cannot be a plain conditional GET resource);
   MissionDetail owns its small in-component cache.  It is listed in the header
   budget because it is a network request the UI can make. */

export const HINT_TTL_MS = 30000;

/* The hint is event-driven: one request per new assistant turn (plus one short
   retry when the server is still building the cold summary).  `refresh:false`
   is mandatory - a timer with refresh:true would call the summary model once
   per poll, which is the expensive path the server cache exists to avoid. */
export async function fetchHint({ sessionId, text }) {
  if (!sessionId || !text) return null;
  const out = await api.contextHint({ sessionId, text, mode: 'auto', refresh: false });
  return out || null;
}
