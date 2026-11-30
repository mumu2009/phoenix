/* Central poll hub (v10.3) - one scheduler, client-side cache, conditional
   requests and content diffing for every background refresh in the UI.

   Why this exists: the v10.2 UI gave every panel its own `setInterval`.  The
   chat page pulled /api/system/status twice (App 15 s + StatusPanel 20 s), the
   Mission page pulled a 2.35 MB /api/mission/status every 15 s *and* a 270 KB
   autonomy status *and* estop, and each component re-rendered on every payload
   even when nothing had changed.  This module moves that work to the browser:

     * ONE timer loop for the whole app (no per-component intervals),
     * per-resource TTL cache persisted to localStorage, so the first screen
       paints from last-good data while a background refresh runs,
     * conditional GET (If-None-Match / If-Modified-Since) when the backend
       supplies a validator; a 304 costs no body bytes,
     * client-side content hash + shallow diff, so subscribers are notified only
       when the payload actually changed (no useless React renders),
     * visibility-aware: hidden tabs make zero requests; on focus the due
       resources refresh once, staggered,
     * exponential backoff on failure (2s -> 8x) with an offline flag instead of
       hammering a degraded /api/system/status,
     * per-resource counters (requests, 304s, bytes, errors, skipped renders)
       that the UI renders in its "client-side savings" footer.

   The hub is deliberately dependency-free and framework-free: React subscribes
   through `usePoll()` in LiveData.jsx. */

const STORAGE_PREFIX = 'phoenix.poll.v1.';
const TICK_MS = 1000;

const wallNow = () => Date.now();

function safeStringify(value) {
  try {
    return JSON.stringify(value);
  } catch (_e) {
    return String(value);
  }
}

/* FNV-1a over the JSON text: cheap, synchronous, and collision risk is
   irrelevant here (a false "unchanged" would only delay one render by one TTL,
   and the payload is polled again anyway). */
export function contentHash(value) {
  const text = safeStringify(value);
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16);
}

const jitter = (ms) => Math.round(ms * (0.9 + Math.random() * 0.2));

function readStore(key) {
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + key);
    return raw ? JSON.parse(raw) : null;
  } catch (_e) {
    return null;
  }
}

function writeStore(key, value) {
  try {
    window.localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(value));
  } catch (_e) {
    /* quota / private mode - cache is an optimisation, never a requirement */
  }
}

function removeStore(key) {
  try {
    window.localStorage.removeItem(STORAGE_PREFIX + key);
  } catch (_e) {
    /* ignore */
  }
}

export class PollHub {
  constructor() {
    this.resources = new Map();
    this.started = false;
    this.timer = null;
    this.visibilityBound = false;
    this.onlineBound = false;
  }

  /* Define (or redefine) a resource.
     opts:
       intervalMs   normal cadence (default 30 s)
       maxIntervalMs backoff ceiling (default 8x interval)
       timeoutMs    per-request abort (default 15 s)
       auto         false = never fetched by the scheduler (manual only)
       persist      false = do not write to localStorage
       seed         initial value used when no cache exists (keeps the first
                    render stable instead of undefined) */
  define(key, fn, opts = {}) {
    const intervalMs = Math.max(1000, Number(opts.intervalMs) || 30000);
    const res = {
      key,
      fn,
      intervalMs,
      maxIntervalMs: Math.max(intervalMs, Number(opts.maxIntervalMs) || intervalMs * 8),
      timeoutMs: Number(opts.timeoutMs) || 15000,
      auto: opts.auto !== false,
      persist: opts.persist !== false,
      subscribers: new Set(),
      data: opts.seed !== undefined ? opts.seed : null,
      hash: opts.seed !== undefined ? contentHash(opts.seed) : null,
      ts: 0,
      checkedAt: 0,
      etag: '',
      lastModified: '',
      failures: 0,
      error: null,
      loading: false,
      inflight: null,
      nextDue: 0,
      fromCache: false
    };
    if (res.persist) {
      const stored = readStore(key);
      if (stored && stored.data !== undefined) {
        res.data = stored.data;
        res.hash = stored.hash || contentHash(stored.data);
        res.ts = Number(stored.ts) || 0;
        res.etag = stored.etag || '';
        res.lastModified = stored.lastModified || '';
        res.fromCache = true;
      }
    }
    this.resources.set(key, res);
    this.stats[key] = {
      requests: 0,
      notModified: 0,
      bytes: 0,
      errors: 0,
      changed: 0,
      savedRenders: 0,
      skipped: 0,
      lastMs: null
    };
    return this;
  }

  get stats() {
    if (!this._stats) this._stats = {};
    return this._stats;
  }

  _get(key) {
    const res = this.resources.get(key);
    if (!res) throw new Error(`poll resource not defined: ${key}`);
    return res;
  }

  snapshot(res) {
    return {
      key: res.key,
      data: res.data,
      ts: res.ts,
      checkedAt: res.checkedAt,
      stale: !res.ts,
      fromCache: res.fromCache,
      loading: res.loading,
      error: res.error,
      failures: res.failures,
      etag: res.etag
    };
  }

  get(key) {
    return this.snapshot(this._get(key));
  }

  subscribe(key, cb) {
    const res = this._get(key);
    res.subscribers.add(cb);
    cb(this.snapshot(res));
    if (res.subscribers.size === 1) {
      // First consumer: fetch once soon (staggered so a page with several
      // resources does not fire them all in the same millisecond).
      res.nextDue = wallNow() + 30 + this.resources.size * 40;
    }
    this.start();
    return () => {
      res.subscribers.delete(cb);
    };
  }

  /* Force a refresh (UI "refresh" button, mutation aftermath, focus).  The
     force flag bypasses the TTL but still dedupes in-flight requests. */
  refresh(key, { force = true } = {}) {
    const res = this._get(key);
    res.nextDue = 0;
    return this._fetch(res, { force });
  }

  refreshAll({ force = true } = {}) {
    return Promise.all(
      [...this.resources.values()]
        .filter((r) => r.auto && r.subscribers.size > 0)
        .map((r) => this.refresh(r.key, { force }))
    );
  }

  /* Manual one-shot resource (no scheduler): used for the 2.35 MB mission
     payload which must only be fetched on explicit user intent. */
  fetchNow(key, { force = true } = {}) {
    return this._fetch(this._get(key), { force });
  }

  _fetch(res, { force = false } = {}) {
    if (res.inflight) return res.inflight;
    if (!force && !res.auto) return Promise.resolve(this.snapshot(res));
    if (!force && res.nextDue && wallNow() < res.nextDue) return Promise.resolve(this.snapshot(res));
    res.loading = true;
    if (res.subscribers.size && !res.ts) this._notify(res);
    const t0 = wallNow();
    const stat = this.stats[res.key];
    stat.requests += 1;
    const validators = { etag: res.etag, lastModified: res.lastModified, timeoutMs: res.timeoutMs };
    res.inflight = Promise.resolve()
      .then(() => res.fn(validators))
      .then((out) => {
        const elapsed = wallNow() - t0;
        stat.lastMs = elapsed;
        res.failures = 0;
        res.error = null;
        res.loading = false;
        res.checkedAt = wallNow();
        if (out && out.notModified) {
          stat.notModified += 1;
          res.nextDue = wallNow() + jitter(res.intervalMs);
          return this.snapshot(res);
        }
        const body = out && Object.prototype.hasOwnProperty.call(out, 'body') ? out.body : out;
        const hash = contentHash(body);
        const changed = hash !== res.hash;
        const firstCheck = !res.checkedOnce;
        res.checkedOnce = true;
        res.data = body;
        res.hash = hash;
        res.ts = wallNow();
        res.fromCache = false;
        if (out && out.etag) res.etag = out.etag;
        if (out && out.lastModified) res.lastModified = out.lastModified;
        if (out && Number.isFinite(out.bytes)) stat.bytes += out.bytes;
        if (changed) stat.changed += 1;
        else stat.savedRenders += 1;
        if (res.persist) {
          writeStore(res.key, { data: res.data, ts: res.ts, hash, etag: res.etag, lastModified: res.lastModified });
        }
        res.nextDue = wallNow() + jitter(res.intervalMs);
        // Only wake the UI when something actually changed (or on the first
        // network check, which flips the "cached" badge to "live").  "Last
        // checked" labels tick locally from hub.get(key).checkedAt, so an
        // unchanged payload costs zero React renders.
        if ((changed || firstCheck) && res.subscribers.size) this._notify(res);
        return this.snapshot(res);
      })
      .catch((err) => {
        res.loading = false;
        res.failures += 1;
        const message = err && err.message ? err.message : 'poll-failed';
        const errChanged = message !== res.error;
        res.error = message;
        stat.errors += 1;
        const backoff = Math.min(res.maxIntervalMs, res.intervalMs * 2 ** Math.min(res.failures, 4));
        res.nextDue = wallNow() + jitter(backoff);
        if (errChanged && res.subscribers.size) this._notify(res);
        return this.snapshot(res);
      })
      .finally(() => {
        res.inflight = null;
      });
    return res.inflight;
  }

  _notify(res) {
    const snap = this.snapshot(res);
    res.subscribers.forEach((cb) => {
      try {
        cb(snap);
      } catch (_e) {
        /* a broken subscriber must not stop the hub */
      }
    });
  }

  start() {
    if (this.started) return;
    this.started = true;
    if (typeof document !== 'undefined' && !this.visibilityBound) {
      this.visibilityBound = true;
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) return;
        let i = 0;
        this.resources.forEach((res) => {
          if (res.subscribers.size > 0 && res.auto) {
            // Stagger the resume burst (~150 ms apart) so a background tab does
            // not turn into a thundering herd when the user comes back.
            res.nextDue = wallNow() + i * 150;
            i += 1;
          }
        });
      });
    }
    if (typeof window !== 'undefined' && !this.onlineBound) {
      this.onlineBound = true;
      window.addEventListener('online', () => this.refreshAll({ force: true }));
    }
    this.timer = setInterval(() => this._pump(), TICK_MS);
  }

  stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    this.started = false;
  }

  _pump() {
    if (typeof document !== 'undefined' && document.hidden) {
      // Count the ticks that were saved by not polling a hidden tab.
      this.resources.forEach((res) => {
        if (res.subscribers.size > 0 && res.auto && !res.inflight) this.stats[res.key].skipped += 1;
      });
      return;
    }
    const t = wallNow();
    this.resources.forEach((res) => {
      if (!res.auto) return;
      if (res.subscribers.size === 0) return;
      if (res.inflight) return;
      if (res.loading) return;
      if (res.nextDue && t < res.nextDue) return;
      this._fetch(res);
    });
  }

  totals() {
    const out = { requests: 0, notModified: 0, bytes: 0, errors: 0, changed: 0, savedRenders: 0, skipped: 0 };
    Object.values(this.stats).forEach((s) => {
      Object.keys(out).forEach((k) => {
        out[k] += Number(s[k] || 0);
      });
    });
    return out;
  }

  resetStats() {
    Object.keys(this.stats).forEach((k) => {
      this.stats[k] = { requests: 0, notModified: 0, bytes: 0, errors: 0, changed: 0, savedRenders: 0, skipped: 0, lastMs: null };
    });
  }

  clearCache(key) {
    if (key) {
      removeStore(key);
      return;
    }
    this.resources.forEach((res) => removeStore(res.key));
  }
}

/* App-wide singleton.  Defined once at module scope so every component shares
   the same scheduler and cache (that is the whole point). */
export const hub = new PollHub();

/* Diagnostics hook used by the measurement probe and by support: the browser
   console can read hub.totals() to prove how many requests the UI generated. */
if (typeof window !== 'undefined') {
  window.__PHOENIX_HUB__ = hub;
}
