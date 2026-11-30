import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api/client';
import { useLive, usePoll, useNow } from '../lib/LiveData';
import { useI18n } from '../lib/i18n';
import { hub } from '../lib/poll';
import { KEYS } from '../lib/resources';
import { fmtBytes, fmtDuration, fmtNum, fmtPct } from '../lib/metrics';
import { Chip, ErrorBanner, EmptyState, Pill, PressureGauge, SkeletonRows } from './ui';

/* Mission page (v10.3) - the biggest load shift of the round.

   v10.2 polled, every 15 s: /api/mission/status (2.35 MB), 
   /api/cognition/autonomy/status (270 KB) and /api/safety/estop/status.
   That is ~10.5 MB/min with 12 poll requests plus the shell's own polls.

   v10.3:
     * the list, filters and counters come from /api/status/panel (14 KB,
       already polled for the first screen - zero extra requests),
     * the full 2.35 MB payload is fetched ONCE per 5 min (cached in
       localStorage) only to fill the goal text; it is never polled,
     * the live deliverable of the selected mission is read from
       POST /api/mission/file (≈30 KB) and only while the detail tab is open,
     * autonomy status is requested on demand from the loop/control actions,
     * estop is polled at 60 s only while the Control tab is mounted. */

const STATE = { 0: 'idle', 1: 'running', 2: 'completed', 3: 'failed' };
const FULL_TTL_MS = 5 * 60 * 1000;

export const stateKey = (state) => STATE[Number(state)] || 'unknown';

export function missionStateLabel(t, state) {
  return t(`mission.state.${stateKey(state)}`);
}

export function filterMissions(items, { filter = 'all', query = '', sort = 'pressure' } = {}) {
  const q = String(query || '').trim().toLowerCase();
  const arr = (items || []).filter((m) => {
    if (filter !== 'all' && stateKey(m.state) !== filter) return false;
    if (!q) return true;
    return String(m.id || '').toLowerCase().includes(q) || String(m.goal || '').toLowerCase().includes(q);
  });
  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  arr.sort((a, b) => {
    if (sort === 'elapsed') return num(b.elapsedSec) - num(a.elapsedSec);
    if (sort === 'deliverable') return num(b.deliverableChars) - num(a.deliverableChars);
    // Running missions first, then highest pressure.
    const ra = Number(a.state) === 1 ? 1 : 0;
    const rb = Number(b.state) === 1 ? 1 : 0;
    if (ra !== rb) return rb - ra;
    return num(b.pressure) - num(a.pressure);
  });
  return arr;
}

const fmtGoal = (goal, max = 96) => {
  const s = String(goal || '');
  return s.length > max ? `${s.slice(0, max)}…` : s;
};

/* Live deliverable reader.  One request on select, then one per 30 s while the
   detail tab stays open; stops on unmount. */
function useDeliverable(missionId, active) {
  const [state, setState] = useState({ content: '', files: [], at: 0, error: null, loading: false });
  const timerRef = useRef(null);
  const load = useCallback(async () => {
    if (!missionId) return;
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const [read, list] = await Promise.all([
        api.missionFile({ action: 'read', path: 'deliverable.md', missionId }),
        api.missionFile({ action: 'list', missionId })
      ]);
      setState({
        content: read?.content || '',
        files: Array.isArray(list?.files) ? list.files : [],
        at: Date.now(),
        error: null,
        loading: false
      });
    } catch (e) {
      setState((s) => ({ ...s, loading: false, error: e.message || 'read failed' }));
    }
  }, [missionId]);

  useEffect(() => {
    setState({ content: '', files: [], at: 0, error: null, loading: false });
    if (!active || !missionId) return undefined;
    load();
    timerRef.current = setInterval(load, 30000);
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      timerRef.current = null;
    };
  }, [missionId, active, load]);

  return { ...state, reload: load };
}

function PressureBar({ value }) {
  const v = Math.max(0, Math.min(1, Number(value) || 0));
  return (
    <span className="pressure-bar" role="img" aria-label={`pressure ${fmtPct(v * 100)}`}>
      <span className={v >= 0.99 ? 'hot' : v >= 0.6 ? 'warm' : ''} style={{ width: `${Math.round(v * 100)}%` }} />
    </span>
  );
}

export default function MissionPage({ onError, onOpenShortcuts }) {
  const { t } = useI18n();
  const live = useLive();
  const now = useNow(10000);
  const [tab, setTab] = useState('overview');
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState('pressure');
  const [selectedId, setSelectedId] = useState(null);
  const [full, setFull] = useState(null);
  const [fullLoading, setFullLoading] = useState(false);
  const fullSnap = usePoll(KEYS.MISSION_FULL);
  const estop = usePoll(KEYS.ESTOP);

  const items = useMemo(
    () => (Array.isArray(live.missions?.items) ? live.missions.items : []),
    [live.missions]
  );

  /* One background fetch of the full payload per 5 minutes (not a poll).  The
     goal text only exists there; everything else comes from the panel.  A
     failed fetch backs off for 60 s instead of retrying on every tick. */
  const fullFailAt = useRef(0);
  useEffect(() => {
    const data = fullSnap?.data;
    const age = data ? now - (fullSnap.ts || 0) : Infinity;
    if (data && age < FULL_TTL_MS) {
      setFull(data);
      return;
    }
    if (fullLoading) return;
    if (Date.now() - fullFailAt.current < 60000) return;
    setFullLoading(true);
    hub
      .fetchNow(KEYS.MISSION_FULL, { force: true })
      .then((snap) => {
        if (snap?.data) setFull(snap.data);
        else fullFailAt.current = Date.now();
      })
      .catch(() => {
        fullFailAt.current = Date.now();
      })
      .finally(() => setFullLoading(false));
  }, [fullSnap, fullLoading, now]);

  const goals = useMemo(() => {
    const out = {};
    const list = Array.isArray(full?.result?.missions) ? full.result.missions : [];
    list.forEach((m) => {
      if (m && m.id) out[m.id] = m.stats?.mission?.goal || m.goal || '';
    });
    return out;
  }, [full]);

  const visible = useMemo(() => filterMissions(items, { filter, query, sort }), [items, filter, query, sort]);
  const selected = items.find((m) => m.id === selectedId) || null;
  const selectedFull = useMemo(() => {
    if (!selectedId) return null;
    const list = Array.isArray(full?.result?.missions) ? full.result.missions : [];
    const hit = list.find((m) => m.id === selectedId) || null;
    if (!hit) return null;
    return {
      ...(hit.stats?.mission || {}),
      children: Array.isArray(hit.stats?.children) ? hit.stats.children : [],
      generations: hit.stats?.generations,
      completions: hit.stats?.completions,
      completionTimeMs: hit.stats?.completionTimeMs,
      maxReplicas: hit.stats?.maxReplicas,
      tokensPerTick: hit.stats?.genome?.tokensPerTick
    };
  }, [full, selectedId]);
  const deliverable = useDeliverable(selectedId, tab === 'detail' && !!selectedId);

  const openMission = (id) => {
    setSelectedId(id);
    setTab('detail');
  };

  const filterChips = [
    { id: 'all', label: t('mission.filter.all') },
    { id: 'running', label: t('mission.filter.running') },
    { id: 'completed', label: t('mission.filter.completed') },
    { id: 'failed', label: t('mission.filter.failed') }
  ];

  return (
    <section className="mission-page cfg-wrap" aria-label={t('mission.title')}>
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('mission.title')}</h1>
          <div className="page-sub">
            {t('mission.subtitle')} · {t('mission.list.count', { shown: items.length, total: live.missions?.total ?? items.length })}
          </div>
        </div>
        <div className="page-actions">
          <Chip tone={live.running.length ? 'ok' : ''}>{t('mission.filter.running')} {live.running.length}</Chip>
          {live.missions?.defaultMissionId ? <Pill title="defaultMissionId">{live.missions.defaultMissionId}</Pill> : null}
          <button type="button" className="btn btn-ghost btn-xs" onClick={() => hub.refreshAll({ force: true })}>
            ↻ {t('common.refresh')}
          </button>
          <button type="button" className="btn btn-ghost btn-xs" onClick={() => onOpenShortcuts?.()}>
            ?
          </button>
        </div>
      </div>

      {live.missions?.available === false ? <ErrorBanner>{t('mission.offline')}</ErrorBanner> : null}

      <div className="subnav" role="tablist" aria-label={t('mission.title')}>
        {[
          { id: 'overview', label: t('mission.tab.overview') },
          { id: 'detail', label: t('mission.tab.detail') },
          { id: 'control', label: t('mission.tab.control') }
        ].map((tItem) => (
          <button
            key={tItem.id}
            type="button"
            role="tab"
            aria-selected={tab === tItem.id}
            className={`subnav-item ${tab === tItem.id ? 'active' : ''}`}
            onClick={() => setTab(tItem.id)}
          >
            {tItem.label}
          </button>
        ))}
      </div>

      {tab === 'overview' ? (
        <div className="mission-overview">
          <div className="mission-toolbar">
            <div className="chip-row" role="group" aria-label={t('mission.filter.all')}>
              {filterChips.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`chip chip-btn ${filter === c.id ? 'active' : ''}`}
                  aria-pressed={filter === c.id}
                  onClick={() => setFilter(c.id)}
                >
                  {c.label}
                  {c.id !== 'all' ? ` ${items.filter((m) => stateKey(m.state) === c.id).length}` : ` ${items.length}`}
                </button>
              ))}
            </div>
            <div className="mission-toolbar-right">
              <label className="visually-hidden" htmlFor="mission-search">{t('mission.search')}</label>
              <input
                id="mission-search"
                className="input input-sm"
                value={query}
                placeholder={t('mission.search')}
                onChange={(e) => setQuery(e.target.value)}
              />
              <label className="visually-hidden" htmlFor="mission-sort">{t('mission.sort')}</label>
              <select id="mission-sort" className="input input-sm" value={sort} onChange={(e) => setSort(e.target.value)}>
                <option value="pressure">{t('mission.sort.pressure')}</option>
                <option value="elapsed">{t('mission.sort.elapsed')}</option>
                <option value="deliverable">{t('mission.sort.deliverable')}</option>
              </select>
            </div>
          </div>
          <div className="muted small">{t('mission.filterHint')}</div>

          {visible.length === 0 ? (
            <EmptyState title={t('mission.empty')} body={t('mission.emptyHint')} />
          ) : (
            <div className="mission-list" role="list">
              {visible.map((m) => {
                const st = stateKey(m.state);
                return (
                  <button
                    type="button"
                    role="listitem"
                    key={m.id}
                    className={`mission-row ${selectedId === m.id ? 'active' : ''}`}
                    onClick={() => openMission(m.id)}
                  >
                    <span className={`dot ${st === 'running' ? 'ok' : st === 'failed' ? 'bad' : ''}`} />
                    <span className="mission-row-id">
                      <strong>{m.id}</strong>
                      <span className="muted small">{goals[m.id] ? fmtGoal(goals[m.id]) : fullLoading ? '…' : '—'}</span>
                    </span>
                    <span className={`state-badge state-${st}`}>{missionStateLabel(t, m.state)}</span>
                    <span className="mission-row-num">
                      <span className="muted small">{t('mission.pressure')}</span>
                      <PressureBar value={m.pressure} />
                      <span className="mono">{fmtPct(Number(m.pressure) * 100)}</span>
                    </span>
                    <span className="mission-row-num mono">{fmtNum(m.deliverableChars)} {t('mission.chars')}</span>
                    <span className="mission-row-num mono">{fmtDuration(Number(m.elapsedSec) * 1000)}</span>
                    <span className="mission-row-num mono">{m.children ? `${t('mission.children')} ${m.children}` : ''}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      {tab === 'detail' ? (
        !selected ? (
          <EmptyState title={t('mission.detail.select')} body={t('mission.filterHint')} />
        ) : (
          <div className="mission-detail-grid">
            <section className="card mission-detail-main">
              <div className="card-title">
                {selected.id}
                <span className={`state-badge state-${stateKey(selected.state)}`}>{missionStateLabel(t, selected.state)}</span>
              </div>
              <div className="kv-grid">
                <div><span>{t('mission.pressure')}</span><strong>{fmtPct(Number(selected.pressure) * 100)}</strong></div>
                <div><span>{t('mission.elapsed')}</span><strong>{fmtDuration(Number(selected.elapsedSec) * 1000)}</strong></div>
                <div><span>{t('mission.deliverable')}</span><strong>{fmtNum(selected.deliverableChars)}</strong></div>
                <div><span>{t('mission.children')}</span><strong>{selected.children ?? 0}</strong></div>
                <div><span>{t('mission.pressureRate')}</span><strong title={t('mission.etaNote')}>{live.pressureRate == null ? '—' : `${(live.pressureRate * 60).toFixed(3)}/min`}</strong></div>
                <div><span>{t('mission.eta')}</span><strong title={t('mission.etaNote')}>{live.etaSec == null ? '—' : fmtDuration(live.etaSec * 1000)}</strong></div>
              </div>
              <div className="gauge-row">
                <PressureGauge value={selected.pressure} label={t('mission.pressure')} />
                <div className="gauge-caption muted small">{t('mission.etaNote')}</div>
              </div>

              <div className="card-subtitle">{t('mission.goal')}</div>
              {selectedFull?.goal || goals[selected.id] ? (
                <p className="mission-goal">{selectedFull?.goal || goals[selected.id]}</p>
              ) : (
                <div className="muted small">{fullLoading ? t('mission.detail.loading') : t('common.noData')}</div>
              )}

              <div className="card-subtitle">
                {t('mission.deliverable')} <span className="muted small">· {t('mission.detail.live')}</span>
              </div>
              {deliverable.loading && !deliverable.content ? (
                <SkeletonRows rows={4} />
              ) : deliverable.content ? (
                <>
                  {deliverable.content.length > 12000 ? <div className="muted small">{t('mission.detail.truncated')}</div> : null}
                  <pre className="deliverable-box deliverable-readable">{deliverable.content.slice(-12000)}</pre>
                </>
              ) : (
                <div className="deliverable-empty">{t('mission.detail.empty')}</div>
              )}
              <ErrorBanner onRetry={deliverable.reload} retryLabel={t('common.retry')}>{deliverable.error}</ErrorBanner>
              <button type="button" className="btn btn-ghost btn-xs" onClick={deliverable.reload}>
                ↻ {t('common.refresh')}
              </button>
            </section>

            <aside className="mission-detail-side">
              <section className="card">
                <div className="card-title">{t('mission.detail.workspace')}</div>
                {deliverable.files.length ? (
                  <ul className="file-list">
                    {deliverable.files.map((f) => (
                      <li key={f.name}>
                        <span className="mono">{f.name}</span>
                        <span className="muted small">{fmtBytes(f.bytes)}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="muted small">{t('common.noData')}</div>
                )}
              </section>
              <section className="card">
                <div className="card-title">{t('mission.children')}</div>
                {Array.isArray(selectedFull?.children) && selectedFull.children.length ? (
                  <ul className="file-list">
                    {selectedFull.children.map((c) => (
                      <li key={c.id || c.bornMs}>
                        <span className="mono">{c.id}</span>
                        <span className="muted small">d{c.depth} · {c.done ? 'done' : 'active'}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="muted small">{t('mission.detail.noChildren')}</div>
                )}
              </section>
              <section className="card">
                <div className="card-title">{t('mission.detail.agiGoals')}</div>
                {selectedFull ? (
                  <div className="kv-grid">
                    <div><span>generations</span><strong>{selectedFull.generations ?? '—'}</strong></div>
                    <div><span>completions</span><strong>{selectedFull.completions ?? '—'}</strong></div>
                    <div><span>completionTimeMs</span><strong>{selectedFull.completionTimeMs >= 0 ? selectedFull.completionTimeMs : '—'}</strong></div>
                    <div><span>maxReplicas</span><strong>{selectedFull.maxReplicas ?? '—'}</strong></div>
                    <div><span>deadlineSec</span><strong>{selectedFull.deadlineSec ?? '—'}</strong></div>
                    <div><span>tokens/tick</span><strong>{selectedFull.tokensPerTick ?? '—'}</strong></div>
                  </div>
                ) : (
                  <div className="muted small">{fullLoading ? t('mission.detail.loading') : t('common.noData')}</div>
                )}
              </section>
            </aside>
          </div>
        )
      ) : null}

      {tab === 'control' ? (
        <MissionControl
          t={t}
          onError={onError}
          estop={estop}
          selectedId={selectedId}
          onChanged={() => {
            hub.refresh(KEYS.PANEL, { force: true });
            hub.fetchNow(KEYS.MISSION_FULL, { force: true }).then((s) => setFull(s?.data || null)).catch(() => {});
          }}
        />
      ) : null}
    </section>
  );
}

/* ---------------------------------------------------------------- control */

function MissionControl({ t, onError, estop, selectedId, onChanged }) {
  const [goal, setGoal] = useState('');
  const [assignBusy, setAssignBusy] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  const [pressureMode, setPressureMode] = useState('asymptotic');
  const [deadlineSec, setDeadlineSec] = useState('300');
  const [pressureTauSec, setPressureTauSec] = useState('');
  const [maxPain, setMaxPain] = useState('1.0');
  const [mutationRate, setMutationRate] = useState('0.05');
  const [maxReplicas, setMaxReplicas] = useState('4');
  const [ctxSize, setCtxSize] = useState('4096');
  const [contextPack, setContextPack] = useState('full_and_summary');
  const [includeGnnSummary, setIncludeGnnSummary] = useState(false);
  const [interjectText, setInterjectText] = useState('');
  const [amendGoal, setAmendGoal] = useState('');
  const [interjectBusy, setInterjectBusy] = useState(false);
  const [reportBusy, setReportBusy] = useState(false);
  const [loop, setLoop] = useState(null);
  const [loopBusy, setLoopBusy] = useState(false);
  const [intervalSec, setIntervalSec] = useState('');
  const [maxSteps, setMaxSteps] = useState('');
  const [maxTokens, setMaxTokens] = useState('');
  const [persistEvery, setPersistEvery] = useState('');
  const [estopReason, setEstopReason] = useState('');
  const [estopBusy, setEstopBusy] = useState(false);
  const [assigned, setAssigned] = useState(null);

  const asNum = (v) => {
    const s = String(v ?? '').trim();
    if (!s) return undefined;
    const n = Number(s);
    return Number.isFinite(n) ? n : undefined;
  };

  const submitAssign = async () => {
    const text = goal.trim();
    if (!text) {
      onError?.(t('mission.needGoal'));
      return;
    }
    setAssignBusy(true);
    try {
      const payload = { goal: text, pressureMode };
      const map = { deadlineSec, pressureTauSec, maxPain, mutationRate, maxReplicas, ctxSize };
      Object.keys(map).forEach((k) => {
        const n = asNum(map[k]);
        if (n !== undefined) payload[k] = n;
      });
      payload.contextPack = contextPack === 'summary' ? 'summary' : 'full_and_summary';
      payload.includeGnnSummary = !!includeGnnSummary;
      const r = await api.missionAssign(payload);
      setAssigned(r?.result?.mission || r?.result || null);
      setGoal('');
      onChanged?.();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setAssignBusy(false);
    }
  };

  const submitReport = async (ok) => {
    setReportBusy(true);
    try {
      await api.missionReport(ok, selectedId);
      onChanged?.();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setReportBusy(false);
    }
  };

  const submitInterject = async () => {
    const text = interjectText.trim();
    if (!text) {
      onError?.(t('mission.needInterject'));
      return;
    }
    setInterjectBusy(true);
    try {
      const payload = { text };
      if (selectedId) payload.missionId = selectedId;
      const amended = amendGoal.trim();
      if (amended) payload.amendGoal = amended;
      await api.autonomyInterject(payload);
      setInterjectText('');
      setAmendGoal('');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setInterjectBusy(false);
    }
  };

  const loopAction = async (action) => {
    setLoopBusy(true);
    try {
      const extra = {};
      const add = (k, v) => {
        const n = asNum(v);
        if (n !== undefined) extra[k] = n;
      };
      if (action === 'configure') {
        add('intervalSec', intervalSec);
        add('maxStepsPerTick', maxSteps);
        add('deliberateMaxTokens', maxTokens);
        add('persistEveryTicks', persistEvery);
      }
      const r = await api.autonomyLoop({ action, ...extra });
      setLoop(r || null);
    } catch (e) {
      onError?.(e.message);
    } finally {
      setLoopBusy(false);
    }
  };

  const pressEstop = async () => {
    if (!window.confirm(`${t('mission.control.estop')}? ${t('mission.control.estopHint')}`)) return;
    setEstopBusy(true);
    try {
      const reason = estopReason.trim();
      await api.estop(reason ? { reason } : {});
      hub.refresh(KEYS.ESTOP, { force: true });
    } catch (e) {
      onError?.(e.message);
    } finally {
      setEstopBusy(false);
    }
  };

  return (
    <div className="mission-control-grid">
      <section className="card">
        <div className="card-title">{t('mission.assign.title')}</div>
        <label className="field">
          <span>{t('mission.assign.goal')}</span>
          <textarea
            className="textarea"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder={t('mission.assign.goalHint')}
            rows={4}
          />
          <small className="muted">{t('mission.assign.goalHint')}</small>
        </label>
        <div className="field-row">
          <label className="field">
            <span>{t('mission.pressureMode')}</span>
            <select className="input" value={pressureMode} onChange={(e) => setPressureMode(e.target.value)}>
              <option value="asymptotic">{t('mission.mode.asymptotic')}</option>
              <option value="logarithmic">{t('mission.mode.logarithmic')}</option>
              <option value="linear">{t('mission.mode.linear')}</option>
              <option value="expression">{t('mission.mode.expression')}</option>
            </select>
          </label>
          <label className="field">
            <span>{t('mission.deadline')}</span>
            <input className="input" value={deadlineSec} onChange={(e) => setDeadlineSec(e.target.value)} />
          </label>
        </div>
        <button type="button" className="btn btn-ghost btn-xs" onClick={() => setAdvanced((v) => !v)} aria-expanded={advanced}>
          {t('mission.advanced')} {advanced ? '▴' : '▾'}
        </button>
        {advanced ? (
          <div className="field-row">
            <label className="field"><span>{t('mission.pressureTau')}</span><input className="input" value={pressureTauSec} onChange={(e) => setPressureTauSec(e.target.value)} placeholder="86400" /></label>
            <label className="field"><span>{t('mission.maxPain')}</span><input className="input" value={maxPain} onChange={(e) => setMaxPain(e.target.value)} /></label>
            <label className="field"><span>{t('mission.mutation')}</span><input className="input" value={mutationRate} onChange={(e) => setMutationRate(e.target.value)} /></label>
            <label className="field"><span>{t('mission.maxReplicas')}</span><input className="input" value={maxReplicas} onChange={(e) => setMaxReplicas(e.target.value)} /></label>
            <label className="field"><span>{t('mission.ctxSize')}</span>
              <select className="input" value={ctxSize} onChange={(e) => setCtxSize(e.target.value)}>
                <option value="4096">4k</option>
                <option value="16384">16k</option>
              </select>
            </label>
            <label className="field"><span>{t('mission.contextPack')}</span>
              <select className="input" value={contextPack} onChange={(e) => setContextPack(e.target.value)}>
                <option value="full_and_summary">full + summary</option>
                <option value="summary">summary</option>
              </select>
            </label>
            <label className="check"><input type="checkbox" checked={includeGnnSummary} onChange={(e) => setIncludeGnnSummary(e.target.checked)} />{t('mission.includeGnn')}</label>
          </div>
        ) : null}
        <button type="button" className="btn" onClick={submitAssign} disabled={assignBusy}>
          {assignBusy ? t('mission.assign.busy') : t('mission.assign.submit')}
        </button>
        {assigned ? (
          <div className="muted small">{t('mission.assign.assigned')}: <span className="mono">{assigned.id}</span></div>
        ) : null}
      </section>

      <section className="card">
        <div className="card-title">{t('mission.control.interject')}</div>
        <label className="field"><span>{t('mission.control.interjectText')}</span>
          <input className="input" value={interjectText} onChange={(e) => setInterjectText(e.target.value)} />
        </label>
        <label className="field"><span>{t('mission.control.amend')}</span>
          <input className="input" value={amendGoal} onChange={(e) => setAmendGoal(e.target.value)} />
        </label>
        <button type="button" className="btn" onClick={submitInterject} disabled={interjectBusy}>
          {t('mission.control.send')}
        </button>
        <div className="card-subtitle">{t('mission.control.verdict')}</div>
        <div className="muted small">{t('mission.control.verdictHint')}</div>
        <div className="btn-row">
          <button type="button" className="btn" onClick={() => submitReport(true)} disabled={reportBusy}>{t('mission.control.complete')}</button>
          <button type="button" className="btn btn-ghost" onClick={() => submitReport(false)} disabled={reportBusy}>{t('mission.control.fail')}</button>
        </div>
      </section>

      <section className="card">
        <div className="card-title">{t('mission.control.loop')}</div>
        <div className="muted small">{t('mission.control.loopHint')}</div>
        <div className="field-row">
          <label className="field"><span>{t('mission.control.interval')}</span><input className="input" value={intervalSec} onChange={(e) => setIntervalSec(e.target.value)} placeholder="10" /></label>
          <label className="field"><span>{t('mission.control.maxSteps')}</span><input className="input" value={maxSteps} onChange={(e) => setMaxSteps(e.target.value)} placeholder="8" /></label>
          <label className="field"><span>{t('mission.control.maxTokens')}</span><input className="input" value={maxTokens} onChange={(e) => setMaxTokens(e.target.value)} placeholder="48" /></label>
          <label className="field"><span>{t('mission.control.persistEvery')}</span><input className="input" value={persistEvery} onChange={(e) => setPersistEvery(e.target.value)} placeholder="5" /></label>
        </div>
        <div className="btn-row">
          <button type="button" className="btn btn-ghost" onClick={() => loopAction('status')} disabled={loopBusy}>status</button>
          <button type="button" className="btn" onClick={() => loopAction('configure')} disabled={loopBusy}>configure</button>
          <button type="button" className="btn" onClick={() => loopAction('start')} disabled={loopBusy}>start</button>
          <button type="button" className="btn btn-ghost" onClick={() => loopAction('stop')} disabled={loopBusy}>stop</button>
        </div>
        {loop ? <pre className="world-pre mono small">{JSON.stringify(loop, null, 2)}</pre> : null}
      </section>

      <section className="card card-danger">
        <div className="card-title">{t('mission.control.estop')}</div>
        <div className="muted small">{t('mission.control.estopHint')}</div>
        <div className="field-row">
          <label className="field"><span>{t('mission.control.estopReason')}</span>
            <input className="input" value={estopReason} onChange={(e) => setEstopReason(e.target.value)} />
          </label>
          <Pill tone={estop?.data?.latched ? 'bad' : 'ok'}>
            {estop?.data?.latched ? t('mission.control.estopLatched') : t('mission.control.estopClear')}
          </Pill>
        </div>
        <button type="button" className="btn btn-danger" onClick={pressEstop} disabled={estopBusy}>
          {t('mission.control.estopPress')}
        </button>
      </section>
    </div>
  );
}
