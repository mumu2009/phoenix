/* Client-side metrics (v10.3) - the numbers the backend used to be asked for.

   The v10.2 UI displayed whatever the backend summarised and re-rendered the
   raw payload.  This module derives the presentation layer in the browser from
   the *raw polled counters* instead:

     * rates / rates-of-change from successive counter samples (requests/s,
       WAL growth B/min, pressure/min),
     * request-count deltas across the gateway's per-controller counters,
     * client-side p50/p95 of chat latency samples (no /api/monitoring/stats),
     * EWMA smoothing and a bounded ring buffer per series,
     * a dependency-free SVG sparkline generator,
     * a health verdict from facts the UI already has.

   Everything here is pure (except the localStorage helpers at the bottom), so
   it is unit-testable and cheap enough to run on every poll. */

/* ---------- formatting ---------- */

export const fmtNum = (v, digits = 0) => {
  if (v == null || !Number.isFinite(Number(v))) return '—';
  return Number(v).toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
};

export const fmtBytes = (n) => {
  const v = Number(n);
  if (n == null || !Number.isFinite(v) || v < 0) return '—';
  if (v < 1024) return `${v} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(0)} KB`;
  if (v < 1024 * 1024 * 1024) return `${(v / 1024 / 1024).toFixed(1)} MB`;
  return `${(v / 1024 / 1024 / 1024).toFixed(2)} GB`;
};

export const fmtAge = (ms) => {
  const v = Number(ms);
  if (ms == null || !Number.isFinite(v) || v < 0) return '—';
  const s = Math.floor(v / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
};

export const fmtDuration = (ms) => {
  const v = Number(ms);
  if (ms == null || !Number.isFinite(v) || v < 0) return '—';
  const total = Math.floor(v / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
};

export const fmtRate = (perSec, digits = 2) => {
  const v = Number(perSec);
  if (!Number.isFinite(v)) return '—';
  if (v >= 10) return `${v.toFixed(0)}/s`;
  if (v >= 0.1) return `${v.toFixed(digits)}/s`;
  return `${(v * 60).toFixed(1)}/min`;
};

export const fmtPct = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? `${n.toFixed(1)}%` : '—';
};

/* ---------- math ---------- */

/* Value of a monotonically increasing counter sampled at two instants.
   Returns null for resets (counter went backwards) so callers can show "—"
   instead of a negative spike. */
export function rateOfChange(prevValue, nextValue, dtMs) {
  if (prevValue == null || nextValue == null) return null;
  const a = Number(prevValue);
  const b = Number(nextValue);
  const dt = Number(dtMs);
  if (!Number.isFinite(a) || !Number.isFinite(b) || !Number.isFinite(dt) || dt <= 0) return null;
  if (b < a) return null;
  return (b - a) / (dt / 1000);
}

export function ewma(prev, next, alpha = 0.3) {
  const n = Number(next);
  if (!Number.isFinite(n)) return prev;
  if (prev == null || !Number.isFinite(Number(prev))) return n;
  return Number(prev) * (1 - alpha) + n * alpha;
}

export function percentile(values, p) {
  const arr = (values || []).map(Number).filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
  if (!arr.length) return null;
  const rank = Math.min(arr.length - 1, Math.max(0, Math.ceil((p / 100) * arr.length) - 1));
  return arr[rank];
}

export function median(values) {
  const arr = (values || []).map(Number).filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
  if (!arr.length) return null;
  const mid = Math.floor(arr.length / 2);
  return arr.length % 2 ? arr[mid] : (arr[mid - 1] + arr[mid]) / 2;
}

/* ---------- ring buffer ---------- */

export class Ring {
  constructor(capacity = 60) {
    this.capacity = Math.max(2, Number(capacity) || 60);
    this.items = [];
  }

  push(value) {
    this.items.push(value);
    if (this.items.length > this.capacity) this.items.splice(0, this.items.length - this.capacity);
    return this;
  }

  get length() {
    return this.items.length;
  }

  values() {
    return this.items.slice();
  }

  last(fallback = null) {
    return this.items.length ? this.items[this.items.length - 1] : fallback;
  }

  clear() {
    this.items = [];
  }
}

/* ---------- sparkline (SVG path, no chart library) ---------- */

export function sparkline(values, width = 132, height = 34, pad = 3) {
  const nums = (values || []).map(Number).filter((v) => Number.isFinite(v));
  if (nums.length === 0) {
    return { d: '', area: '', min: null, max: null, last: null, points: [] };
  }
  if (nums.length === 1) {
    // One sample: draw a flat line at mid-height so the card reads as "one
    // data point", not as a broken/empty chart.
    const mid = height / 2;
    return {
      d: `M${pad},${mid} L${width - pad},${mid}`,
      area: '',
      min: nums[0],
      max: nums[0],
      last: nums[0],
      points: [{ x: width - pad, y: mid, v: nums[0] }]
    };
  }
  let min = Math.min(...nums);
  let max = Math.max(...nums);
  if (max === min) {
    // Flat series: draw a centred line, not a division by zero.
    min -= 1;
    max += 1;
  }
  const innerW = width - pad * 2;
  const innerH = height - pad * 2;
  const x = (i) => pad + (innerW * i) / (nums.length - 1);
  const y = (v) => pad + innerH - ((v - min) / (max - min)) * innerH;
  const pts = nums.map((v, i) => `${x(i).toFixed(2)},${y(v).toFixed(2)}`);
  const d = `M${pts[0]} L${pts.slice(1).join(' L')}`;
  const area = `${d} L${x(nums.length - 1).toFixed(2)},${(height - pad).toFixed(2)} L${pad.toFixed(2)},${(height - pad).toFixed(2)} Z`;
  return {
    d,
    area,
    min,
    max,
    last: nums[nums.length - 1],
    points: nums.map((v, i) => ({ x: x(i), y: y(v), v }))
  };
}

/* ---------- health verdict ---------- */

/* Facts in, verdict out.  Deliberately transparent: every input is visible in
   the health card, so the verdict cannot disagree with the chips next to it. */
export function healthVerdict({ gatewayHttp, llamaAlive, pollError, s1Verdict, runningMissions, pressure }) {
  let score = 0;
  if (gatewayHttp) score += 40;
  if (llamaAlive) score += 25;
  if (s1Verdict === 'PASS') score += 15;
  else if (!s1Verdict) score += 5;
  else if (s1Verdict === 'FAIL') score -= 10;
  if (pollError) score -= 25;
  if (runningMissions > 0) score += 10;
  if (Number(pressure) >= 0.99) score -= 5; // saturated pressure is not unhealthy, just pinned
  const clamped = Math.max(0, Math.min(100, score));
  let level = 'degraded';
  if (!gatewayHttp && !llamaAlive) level = 'offline';
  else if (clamped >= 80) level = 'healthy';
  else if (clamped >= 50) level = 'degraded';
  else level = 'offline';
  return { score: clamped, level };
}

/* ---------- local sample stores ---------- */

const LATENCY_KEY = 'phoenix.chat.latency.v1';
const SERIES_KEY = 'phoenix.series.v1';

export function recordChatLatency(ms) {
  const n = Number(ms);
  if (!Number.isFinite(n) || n < 0) return;
  try {
    const raw = window.localStorage.getItem(LATENCY_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    arr.push(Math.round(n));
    while (arr.length > 60) arr.shift();
    window.localStorage.setItem(LATENCY_KEY, JSON.stringify(arr));
  } catch (_e) {
    /* ignore */
  }
}

export function chatLatencyStats() {
  try {
    const raw = window.localStorage.getItem(LATENCY_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return {
      samples: arr.length,
      p50: percentile(arr, 50),
      p95: percentile(arr, 95),
      last: arr.length ? arr[arr.length - 1] : null
    };
  } catch (_e) {
    return { samples: 0, p50: null, p95: null, last: null };
  }
}

export function loadSeries() {
  try {
    const raw = window.localStorage.getItem(SERIES_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return null;
    const out = {};
    Object.keys(parsed).forEach((k) => {
      if (Array.isArray(parsed[k])) out[k] = parsed[k].filter((v) => Number.isFinite(Number(v))).slice(-60);
    });
    return out;
  } catch (_e) {
    return null;
  }
}

export function saveSeries(series) {
  try {
    const trimmed = {};
    Object.keys(series || {}).forEach((k) => {
      if (Array.isArray(series[k])) trimmed[k] = series[k].slice(-60);
    });
    window.localStorage.setItem(SERIES_KEY, JSON.stringify(trimmed));
  } catch (_e) {
    /* ignore */
  }
}

/* Sum of every controller's cumulative request counter, i.e. the total work
   the gateway reports it has done.  The UI turns consecutive samples into a
   requests/second rate instead of asking for one. */
export function sumControllerRequests(system) {
  const controllers = Array.isArray(system?.controllers) ? system.controllers : [];
  let total = 0;
  let seen = false;
  controllers.forEach((c) => {
    const n = Number(c?.metrics?.requests);
    if (Number.isFinite(n)) {
      total += n;
      seen = true;
    }
  });
  return seen ? total : null;
}

/* Rows actually sent on the window-5 unit-row channel, with the panel/log
   fallbacks the v10.2 StatusPanel already used. */
export function unitRows(system, panel) {
  const unit = system?.window5?.unitPipeline;
  if (unit && Number.isFinite(Number(unit.rows))) return Number(unit.rows);
  const dispatch = panel?.window5?.lastDispatch;
  if (dispatch && Number.isFinite(Number(dispatch.sent))) return Number(dispatch.sent);
  const soft = panel?.window5?.softPositions;
  return Number.isFinite(Number(soft)) ? Number(soft) : null;
}
