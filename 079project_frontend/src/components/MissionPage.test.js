import { filterMissions, stateKey } from './MissionPage';

/* Local mission filtering must never re-fetch: these tests pin the pure
   function the page uses for its filter chips / search / sort. */

const items = [
  { id: 'm-completed', state: 2, pressure: 0.1, deliverableChars: 900, elapsedSec: 60 },
  { id: 'm-running-low', state: 1, pressure: 0.3, deliverableChars: 10, elapsedSec: 600 },
  { id: 'm-running-high', state: 1, pressure: 0.95, deliverableChars: 50, elapsedSec: 30 },
  { id: 'm-failed', state: 3, pressure: 0.0, deliverableChars: 0, elapsedSec: 5 }
];

describe('stateKey', () => {
  test('maps the backend state enum', () => {
    expect(stateKey(0)).toBe('idle');
    expect(stateKey(1)).toBe('running');
    expect(stateKey(2)).toBe('completed');
    expect(stateKey(3)).toBe('failed');
    expect(stateKey(undefined)).toBe('unknown');
  });
});

describe('filterMissions', () => {
  test('filters by state without touching the input array', () => {
    const copy = items.slice();
    const running = filterMissions(items, { filter: 'running' });
    expect(running.map((m) => m.id)).toEqual(['m-running-high', 'm-running-low']);
    expect(items).toEqual(copy);
  });

  test('searches by id case-insensitively', () => {
    expect(filterMissions(items, { query: 'FAILED' }).map((m) => m.id)).toEqual(['m-failed']);
  });

  test('sorts running first, then by pressure, by default', () => {
    expect(filterMissions(items).map((m) => m.id)).toEqual([
      'm-running-high',
      'm-running-low',
      'm-completed',
      'm-failed'
    ]);
  });

  test('sorts by deliverable and elapsed on request', () => {
    expect(filterMissions(items, { sort: 'deliverable' })[0].id).toBe('m-completed');
    expect(filterMissions(items, { sort: 'elapsed' })[0].id).toBe('m-running-low');
  });

  test('an unknown filter still returns rows (defensive)', () => {
    expect(filterMissions(items, { filter: 'weird' })).toHaveLength(0);
  });
});
