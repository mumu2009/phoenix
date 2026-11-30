import {
  Ring,
  chatLatencyStats,
  ewma,
  healthVerdict,
  percentile,
  rateOfChange,
  recordChatLatency,
  sparkline,
  sumControllerRequests,
  unitRows
} from './metrics';

describe('rateOfChange', () => {
  test('returns per-second rate for a monotone counter', () => {
    expect(rateOfChange(100, 160, 30000)).toBeCloseTo(2, 6);
  });
  test('returns null on counter reset or bad dt', () => {
    expect(rateOfChange(160, 100, 30000)).toBeNull();
    expect(rateOfChange(1, 2, 0)).toBeNull();
    expect(rateOfChange(null, 2, 1000)).toBeNull();
  });
});

describe('ewma', () => {
  test('seeds from the first sample and smooths later ones', () => {
    expect(ewma(null, 10, 0.5)).toBe(10);
    expect(ewma(10, 20, 0.5)).toBe(15);
  });
  test('ignores non-finite input', () => {
    expect(ewma(7, NaN, 0.5)).toBe(7);
  });
});

describe('percentile', () => {
  test('nearest-rank p50/p95 over 1..100', () => {
    const values = Array.from({ length: 100 }, (_, i) => i + 1);
    expect(percentile(values, 50)).toBe(50);
    expect(percentile(values, 95)).toBe(95);
    expect(percentile([], 95)).toBeNull();
  });
});

describe('Ring', () => {
  test('keeps the newest N values', () => {
    const r = new Ring(3);
    [1, 2, 3, 4, 5].forEach((v) => r.push(v));
    expect(r.values()).toEqual([3, 4, 5]);
    expect(r.last()).toBe(5);
  });
});

describe('sparkline', () => {
  test('produces a path with endpoints inside the viewport', () => {
    const s = sparkline([1, 5, 2, 8], 100, 30, 3);
    expect(s.d.startsWith('M')).toBe(true);
    expect(s.points).toHaveLength(4);
    s.points.forEach((p) => {
      expect(p.x).toBeGreaterThanOrEqual(3);
      expect(p.x).toBeLessThanOrEqual(97);
      expect(p.y).toBeGreaterThanOrEqual(3);
      expect(p.y).toBeLessThanOrEqual(27);
    });
    expect(s.min).toBe(1);
    expect(s.max).toBe(8);
  });
  test('a flat series still renders a centred line', () => {
    const s = sparkline([5, 5, 5], 100, 30);
    expect(s.d).toContain('M');
    expect(Number.isFinite(s.points[0].y)).toBe(true);
  });
  test('a single point draws a flat line, zero points draw nothing', () => {
    const one = sparkline([42], 100, 30);
    expect(one.d).toContain('M');
    expect(one.last).toBe(42);
    expect(sparkline([], 100, 30).d).toBe('');
  });
});

describe('healthVerdict', () => {
  test('healthy when gateway + inference + S1 are all fine', () => {
    const v = healthVerdict({ gatewayHttp: true, llamaAlive: true, s1Verdict: 'PASS', runningMissions: 1, pressure: 0.4 });
    expect(v.level).toBe('healthy');
    expect(v.score).toBeGreaterThanOrEqual(80);
  });
  test('offline when both backend probes fail', () => {
    const v = healthVerdict({ gatewayHttp: false, llamaAlive: false, pollError: 'timeout' });
    expect(v.level).toBe('offline');
  });
  test('degraded when only one dependency is up', () => {
    const v = healthVerdict({ gatewayHttp: true, llamaAlive: false, s1Verdict: 'PASS' });
    expect(v.level).toBe('degraded');
  });
});

describe('raw counter extraction', () => {
  test('sums controller request counters', () => {
    const system = { controllers: [{ metrics: { requests: 10 } }, { metrics: { requests: 5 } }, {}] };
    expect(sumControllerRequests(system)).toBe(15);
    expect(sumControllerRequests({})).toBeNull();
  });
  test('window5 rows fall back to the panel dispatch counters', () => {
    expect(unitRows({ window5: { unitPipeline: { rows: 12 } } }, null)).toBe(12);
    expect(unitRows({}, { window5: { lastDispatch: { sent: 8 } } })).toBe(8);
    expect(unitRows({}, null)).toBeNull();
  });
});

describe('chat latency samples', () => {
  beforeEach(() => localStorage.clear());
  test('records a bounded sample list and derives p50/p95 client-side', () => {
    [100, 200, 300, 400, 500].forEach(recordChatLatency);
    const stats = chatLatencyStats();
    expect(stats.samples).toBe(5);
    expect(stats.p50).toBe(300);
    expect(stats.last).toBe(500);
  });
});
