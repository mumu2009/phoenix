import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { hub } from './poll';
import { KEYS } from './resources';
import {
  chatLatencyStats,
  ewma,
  healthVerdict,
  loadSeries,
  rateOfChange,
  saveSeries,
  sumControllerRequests,
  unitRows,
  fmtBytes
} from './metrics';

/* LiveData (v10.3) - the single React entry point into the poll hub.

   It subscribes to the two aggregate resources ONCE for the whole app and
   derives everything the first screen needs in the browser:

     series   : bounded ring buffers (CPU, RSS, request rate, WAL growth,
                pressure) persisted to localStorage so a reload paints the
                charts immediately from cache,
     rates    : deltas between consecutive raw counter samples,
     health   : a transparent verdict from the facts on screen,
     savings  : the hub's own request/byte/render counters.

   Components that only need periodic data use `usePoll(key)` and therefore
   also own the subscription (so an unmounted tab stops polling instantly). */

const LiveContext = createContext(null);

const SERIES_CAP = 60;
const MIN_SAMPLE_GAP_MS = 5000; // guard against a double-notify burst

function emptySeries() {
  return { cpu: [], rss: [], reqRate: [], walRate: [], pressure: [] };
}

function normalizeLoadedSeries(raw) {
  const base = emptySeries();
  if (!raw || typeof raw !== 'object') return base;
  Object.keys(base).forEach((k) => {
    if (Array.isArray(raw[k])) base[k] = raw[k].slice(-SERIES_CAP);
  });
  return base;
}

function maxRunningPressure(panel) {
  const items = Array.isArray(panel?.missions?.items) ? panel.missions.items : [];
  let max = null;
  items.forEach((m) => {
    if (Number(m?.state) !== 1) return;
    const p = Number(m?.pressure);
    if (!Number.isFinite(p)) return;
    max = max == null ? p : Math.max(max, p);
  });
  return max;
}

function useDerived(panelSnap, systemSnap) {
  const [series, setSeries] = useState(() => normalizeLoadedSeries(loadSeries()));
  const prevRef = useRef({ t: 0, reqTotal: null, wal: null, pressure: null });
  const ratesRef = useRef({ reqRate: null, walRate: null, pressureRate: null });
  const lastSampleRef = useRef(0);

  const panel = panelSnap?.data || null;
  const system = systemSnap?.data || null;
  const panelTs = panelSnap?.ts || 0;
  const systemTs = systemSnap?.ts || 0;

  useEffect(() => {
    if (!panel && !system) return;
    const now = Date.now();
    if (now - lastSampleRef.current < MIN_SAMPLE_GAP_MS) return;
    lastSampleRef.current = now;

    const reqTotal = sumControllerRequests(system);
    const wal = Number(panel?.wal?.main?.walBytes);
    const pressure = maxRunningPressure(panel);
    const prev = prevRef.current;
    const dt = prev.t ? now - prev.t : 0;

    const reqRate = dt > 0 ? rateOfChange(prev.reqTotal, reqTotal, dt) : null;
    // Slow-moving gauges need a real interval before a delta is meaningful: a
    // 3 s window turned one WAL checkpoint into "640 MB/min" in an early
    // screenshot.  Under 15 s the previous smoothed value is kept.
    const slowEnough = dt >= 15000;
    const walBps = slowEnough ? rateOfChange(prev.wal, wal, dt) : null;
    const pressurePerSec = slowEnough ? rateOfChange(prev.pressure, pressure, dt) : null;

    // Smooth instantaneous rates with an EWMA so one noisy delta does not
    // repaint the whole chart as a spike.
    ratesRef.current = {
      reqRate: reqRate == null ? ratesRef.current.reqRate : ewma(ratesRef.current.reqRate, reqRate, 0.4),
      walRate: walBps == null ? ratesRef.current.walRate : ewma(ratesRef.current.walRate, walBps, 0.4),
      pressureRate: pressurePerSec == null ? ratesRef.current.pressureRate : ewma(ratesRef.current.pressureRate, pressurePerSec, 0.4)
    };

    prevRef.current = { t: now || prev.t, reqTotal, wal, pressure };

    setSeries((oldSeries) => {
      const next = {
        cpu: [...oldSeries.cpu, Number(system?.processCpuPercent)].filter(Number.isFinite).slice(-SERIES_CAP),
        rss: [...oldSeries.rss, Number(system?.memory?.rss) / 1024 / 1024].filter(Number.isFinite).slice(-SERIES_CAP),
        reqRate: [...oldSeries.reqRate, Number(ratesRef.current.reqRate)].filter(Number.isFinite).slice(-SERIES_CAP),
        walRate: [...oldSeries.walRate, Number(ratesRef.current.walRate)].filter(Number.isFinite).slice(-SERIES_CAP),
        pressure: [...oldSeries.pressure, Number(pressure)].filter(Number.isFinite).slice(-SERIES_CAP)
      };
      saveSeries(next);
      return next;
    });
  }, [panelTs, systemTs]); // eslint-disable-line react-hooks/exhaustive-deps

  const running = Array.isArray(panel?.missions?.items)
    ? panel.missions.items.filter((m) => Number(m?.state) === 1)
    : [];
  const pressure = maxRunningPressure(panel);
  const gatewayHttp = !!system && !systemSnap?.error;
  const llamaAlive = !!panel?.llama?.alive;
  const verdict = healthVerdict({
    gatewayHttp,
    llamaAlive,
    pollError: panelSnap?.error || systemSnap?.error,
    s1Verdict: panel?.s1?.verdict,
    runningMissions: running.length,
    pressure
  });

  const pressureRate = ratesRef.current.pressureRate; // per second
  const etaSec =
    pressure != null && pressureRate != null && pressureRate > 1e-7 && pressure < 1
      ? (1 - pressure) / pressureRate
      : null;

  const chat = useMemo(() => chatLatencyStats(), [panelTs, systemTs]); // eslint-disable-line react-hooks/exhaustive-deps

  return {
    panel,
    system,
    panelTs,
    systemTs,
    series,
    running,
    pressure,
    pressureRate,
    etaSec,
    rows: unitRows(system, panel),
    reqTotal: sumControllerRequests(system),
    reqRate: ratesRef.current.reqRate,
    walRate: ratesRef.current.walRate,
    gatewayHttp,
    llamaAlive,
    health: verdict,
    s1: panel?.s1 || null,
    wal: panel?.wal?.main || null,
    hintCache: panel?.hintCache || null,
    window5: panel?.window5 || system?.window5 || null,
    uptimeSec: Number(system?.uptime) || 0,
    cpu: Number(system?.processCpuPercent) || 0,
    rssMB: Number(system?.memory?.rss) / 1024 / 1024 || 0,
    controllers: Array.isArray(system?.controllers) ? system.controllers : [],
    missions: panel?.missions || null,
    panelStale: !!panelSnap?.fromCache,
    panelError: panelSnap?.error || null,
    systemError: systemSnap?.error || null,
    chat,
    fmtBytes
  };
}

export function LiveDataProvider({ children }) {
  const [panelSnap, setPanelSnap] = useState(() => hub.get(KEYS.PANEL));
  const [systemSnap, setSystemSnap] = useState(() => hub.get(KEYS.SYSTEM));

  useEffect(() => {
    const un1 = hub.subscribe(KEYS.PANEL, setPanelSnap);
    const un2 = hub.subscribe(KEYS.SYSTEM, setSystemSnap);
    return () => {
      un1();
      un2();
    };
  }, []);

  const derived = useDerived(panelSnap, systemSnap);
  const value = useMemo(() => ({ ...derived, panelSnap, systemSnap }), [derived, panelSnap, systemSnap]);
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive() {
  const ctx = useContext(LiveContext);
  if (!ctx) throw new Error('useLive must be used inside <LiveDataProvider>');
  return ctx;
}

/* Generic subscription hook: mounts => resource is polled, unmounts => the hub
   stops requesting it as soon as it has no subscribers. */
export function usePoll(key) {
  const [snap, setSnap] = useState(() => hub.get(key));
  useEffect(() => {
    if (!hub.resources.has(key)) return undefined;
    return hub.subscribe(key, setSnap);
  }, [key]);
  return snap;
}

/* Local ticking clock for "updated Xs ago" labels.  This is in-memory only:
   it never causes a network request and is isolated in a tiny component. */
export function useNow(intervalMs = 5000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export function useOnline() {
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine !== false));
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => {
      window.removeEventListener('online', up);
      window.removeEventListener('offline', down);
    };
  }, []);
  return online;
}

/* Hub counters for the "client-side load" footer.  Local timer only. */
export function useHubStats(intervalMs = 5000) {
  const [stats, setStats] = useState(() => ({ totals: hub.totals(), per: hub.stats }));
  useEffect(() => {
    const t = setInterval(() => setStats({ totals: hub.totals(), per: { ...hub.stats } }), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return stats;
}

export { SERIES_CAP };
