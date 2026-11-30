import { PollHub, contentHash } from './poll';

/* Unit tests for the client-side poll hub: the behaviours that actually reduce
   backend load (dedupe, diff, conditional GET, backoff, cache) are asserted
   directly, without timers where possible. */

function makeHub() {
  const hub = new PollHub();
  return hub;
}

describe('contentHash', () => {
  test('is stable for equal JSON and differs for changed payloads', () => {
    expect(contentHash({ a: 1, b: [1, 2] })).toBe(contentHash({ a: 1, b: [1, 2] }));
    expect(contentHash({ a: 1 })).not.toBe(contentHash({ a: 2 }));
  });
});

describe('PollHub', () => {
  beforeEach(() => localStorage.clear());

  test('subscribers get cached data synchronously, then the fetch result', async () => {
    const hub = makeHub();
    let calls = 0;
    hub.define('x', async () => {
      calls += 1;
      return { body: { n: calls }, bytes: 7 };
    }, { intervalMs: 60000 });
    const seen = [];
    const un = hub.subscribe('x', (snap) => seen.push(snap.data));
    await hub.refresh('x');
    expect(seen[0]).toBeNull();
    expect(seen[seen.length - 1]).toEqual({ n: 1 });
    expect(calls).toBe(1);
    un();
    hub.stop();
  });

  test('an unchanged payload does not notify again (no useless renders)', async () => {
    const hub = makeHub();
    hub.define('same', async () => ({ body: { value: 1 }, bytes: 9 }), { intervalMs: 60000 });
    let notifications = 0;
    const un = hub.subscribe('same', () => {
      notifications += 1;
    });
    await hub.refresh('same');
    const afterFirst = notifications;
    await hub.refresh('same');
    expect(notifications).toBe(afterFirst);
    expect(hub.stats.same.savedRenders).toBeGreaterThanOrEqual(1);
    un();
    hub.stop();
  });

  test('a changed payload notifies and counts the change', async () => {
    const hub = makeHub();
    let n = 0;
    hub.define('chg', async () => {
      n += 1;
      return { body: { value: n }, bytes: 9 };
    }, { intervalMs: 60000 });
    const seen = [];
    const un = hub.subscribe('chg', (snap) => seen.push(snap.data?.value));
    await hub.refresh('chg');
    await hub.refresh('chg');
    expect(seen).toContain(1);
    expect(seen).toContain(2);
    expect(hub.stats.chg.changed).toBe(2);
    un();
    hub.stop();
  });

  test('sends the cached validator and handles a 304 without a body', async () => {
    const hub = makeHub();
    const calls = [];
    hub.define('cond', async (validators) => {
      calls.push(validators);
      if (validators.etag) return { notModified: true, bytes: 0 };
      return { body: { v: 1 }, bytes: 12, etag: '"abc"' };
    }, { intervalMs: 60000 });
    const un = hub.subscribe('cond', () => {});
    await hub.refresh('cond');
    await hub.refresh('cond');
    expect(calls[0].etag).toBe('');
    expect(calls[1].etag).toBe('"abc"');
    expect(hub.stats.cond.notModified).toBe(1);
    un();
    hub.stop();
  });

  test('backs off after an error instead of hammering the endpoint', async () => {
    const hub = makeHub();
    hub.define('bad', async () => {
      throw new Error('boom');
    }, { intervalMs: 1000 });
    const un = hub.subscribe('bad', () => {});
    await hub.refresh('bad');
    expect(hub.stats.bad.errors).toBe(1);
    const res = hub.resources.get('bad');
    expect(res.failures).toBe(1);
    expect(res.nextDue - Date.now()).toBeGreaterThan(500);
    un();
    hub.stop();
  });

  test('a manual-only resource is never emitted by the scheduler', async () => {
    const hub = makeHub();
    let calls = 0;
    hub.define('manual', async () => {
      calls += 1;
      return { body: { big: true } };
    }, { auto: false });
    const un = hub.subscribe('manual', () => {});
    hub._pump();
    expect(calls).toBe(0);
    await hub.fetchNow('manual');
    expect(calls).toBe(1);
    un();
    hub.stop();
  });

  test('persists the last good payload for an instant first paint', async () => {
    const hub = makeHub();
    hub.define('cached', async () => ({ body: { warmed: true }, bytes: 17 }), { intervalMs: 60000 });
    const un = hub.subscribe('cached', () => {});
    await hub.refresh('cached');
    un();
    hub.stop();

    const hub2 = makeHub();
    hub2.define('cached', async () => ({ body: { warmed: false } }), { intervalMs: 60000 });
    const snap = hub2.get('cached');
    expect(snap.data).toEqual({ warmed: true });
    expect(snap.fromCache).toBe(true);
    hub2.stop();
  });
});
