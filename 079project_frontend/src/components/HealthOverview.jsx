import React, { useState } from 'react';
import { useLive, useHubStats, useNow } from '../lib/LiveData';
import { useI18n } from '../lib/i18n';
import { fmtAge, fmtBytes, fmtDuration, fmtNum, fmtPct, fmtRate } from '../lib/metrics';
import { hub } from '../lib/poll';
import { KEYS } from '../lib/resources';
import { Chip, LastUpdated, Pill, SkeletonRows, Sparkline } from './ui';
import { useToggleTheme } from '../lib/useTheme';

/* The first screen's "what is the system doing now" card.

   Every number below is either (a) a raw field from the two aggregate polls,
   or (b) a value this browser derived from successive samples (rates, p95,
   growth).  Nothing here asks the backend to summarise anything. */

function StatCard({ label, value, sub, series, tone = 'accent', ariaLabel }) {
  return (
    <div className="stat-card">
      <div className="stat-head">
        <span className="stat-label">{label}</span>
        {sub ? <span className="stat-sub">{sub}</span> : null}
      </div>
      <div className="stat-value" aria-label={ariaLabel || label}>{value}</div>
      <Sparkline values={series} tone={tone} label={label} />
    </div>
  );
}

export default function HealthOverview({ onOpenMission }) {
  const live = useLive();
  const { t } = useI18n();
  const now = useNow(5000);
  const stats = useHubStats(5000);
  const [expanded, setExpanded] = useState(false);
  const { theme, toggle } = useToggleTheme();

  const panel = live.panel;
  const loading = !panel && !live.system;

  const levelKey =
    live.health.level === 'healthy' ? 'health.healthy' : live.health.level === 'degraded' ? 'health.degraded' : 'health.offline';
  const levelTone = live.health.level === 'healthy' ? 'ok' : live.health.level === 'degraded' ? 'warn' : 'bad';
  const s1 = live.s1;
  const topMission = live.running
    .slice()
    .sort((a, b) => Number(b.pressure) - Number(a.pressure))[0];
  const walPerMin = live.walRate == null ? null : (live.walRate * 60) / 1024 / 1024;
  const p95 = live.chat?.p95;

  return (
    <section className="health-card" aria-label={t('health.title')}>
      <div className="health-head">
        <div className="health-title-wrap">
          <div className="health-title-row">
            <h2 className="health-title">{t('health.title')}</h2>
            <Pill tone={levelTone}>{t(levelKey)}</Pill>
            {live.panelStale ? <Pill tone="warn">{t('common.cached')}</Pill> : null}
          </div>
          <div className="health-sub">{t('health.subtitle')}</div>
        </div>
        <div className="health-actions">
          <LastUpdated ts={live.panelTs} now={now} prefix={t('common.updated')} />
          <button
            type="button"
            className="btn btn-ghost btn-xs"
            onClick={() => hub.refreshAll({ force: true })}
            title={t('common.refresh')}
          >
            ↻ {t('common.refresh')}
          </button>
          <button type="button" className="btn btn-ghost btn-xs" onClick={toggle} aria-label={t('a11y.theme')} title={t('a11y.theme')}>
            {theme === 'dark' ? '☀' : '☾'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-xs"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {t('health.viewDetails')} {expanded ? '▴' : '▾'}
          </button>
        </div>
      </div>

      {loading ? (
        <div className="health-loading">
          <SkeletonRows rows={3} />
        </div>
      ) : (
        <>
          <div className="health-chips">
            <Chip tone={live.gatewayHttp ? 'ok' : 'bad'} dot>
              {t('health.gateway')} · {live.gatewayHttp ? `HTTP ok · ${fmtDuration(live.uptimeSec * 1000)}` : t('common.offline')}
            </Chip>
            <Chip tone={live.llamaAlive ? 'ok' : 'bad'} dot>
              {t('health.inference')} · {live.llamaAlive ? `:${panel?.llama?.port ?? '—'}` : t('common.offline')}
            </Chip>
            <button
              type="button"
              className="chip chip-btn"
              onClick={() => onOpenMission && onOpenMission()}
              title={t('health.missions')}
            >
              <span className={`dot ${live.running.length ? 'ok' : ''}`} />
              {t('health.missions')} · {live.running.length}
              {live.missions?.total != null ? ` / ${live.missions.total}` : ''}
              {topMission ? ` · ${t('health.pressure')} ${fmtPct(Number(topMission.pressure) * 100)}` : ''}
            </button>
            <Chip tone={live.rows ? 'ok' : ''}>
              {t('health.rows')} · {live.window5?.unitPosition || live.window5?.lastDispatch?.placement || '—'} · rows {live.rows ?? '—'}
            </Chip>
            <Chip tone={s1?.verdict === 'PASS' ? 'ok' : s1?.verdict === 'FAIL' ? 'bad' : ''} dot>
              {t('health.stability')} · {s1?.available ? `${s1.verdict || '?'} ${s1.rung || ''} · ${fmtAge((s1.ageHours || 0) * 3600000)}` : t('health.noEvidence')}
            </Chip>
          </div>

          <div className="stat-grid">
            <StatCard
              label={t('health.cpu')}
              value={fmtPct(live.cpu)}
              series={live.series.cpu}
              tone="accent"
              sub={`${live.controllers.filter((c) => c.online).length}/${live.controllers.length} ${t('health.workers')}`}
            />
            <StatCard label={t('health.rss')} value={`${fmtNum(live.rssMB, 0)} MB`} series={live.series.rss} tone="accent" />
            <StatCard
              label={t('health.reqRate')}
              value={fmtRate(live.reqRate)}
              series={live.series.reqRate}
              tone="ok"
              sub={live.reqTotal != null ? `${fmtNum(live.reqTotal)} total` : ''}
            />
            <StatCard
              label={t('health.chatP95')}
              value={p95 == null ? '—' : `${Math.round(p95)} ms`}
              series={live.chat?.samples ? [live.chat.p50, p95] : []}
              tone="warn"
              sub={live.chat?.samples ? `n=${live.chat.samples}` : 'client-side'}
            />
            <StatCard
              label={t('health.wal')}
              value={walPerMin == null ? '—' : `${walPerMin.toFixed(1)} MB/min`}
              series={live.series.walRate}
              tone="warn"
              sub={live.wal ? fmtBytes(live.wal.walBytes) : ''}
            />
          </div>

          {expanded ? (
            <div className="health-details">
              <div className="kv-grid">
                <div><span>{t('health.uptime')}</span><strong>{fmtDuration(live.uptimeSec * 1000)}</strong></div>
                <div><span>{t('health.rows')}</span><strong>{live.rows ?? '—'}</strong></div>
                <div><span>WAL</span><strong>{fmtBytes(live.wal?.walBytes)}</strong></div>
                <div><span>DB</span><strong>{fmtBytes(live.wal?.dbBytes)}</strong></div>
                <div><span>hint hits/miss</span><strong>{live.hintCache ? `${live.hintCache.hits}/${live.hintCache.misses}` : '—'}</strong></div>
                <div><span>mission total</span><strong>{live.missions?.total ?? '—'}</strong></div>
                <div><span>pressure rate</span><strong>{live.pressureRate == null ? '—' : `${(live.pressureRate * 60).toFixed(3)}/min`}</strong></div>
                <div><span>est. to ceiling</span><strong title={t('mission.etaNote')}>{live.etaSec == null ? '—' : fmtDuration(live.etaSec * 1000)}</strong></div>
              </div>

              <div className="client-load">
                <div className="client-load-title">{t('health.client')}</div>
                <div className="client-load-grid">
                  <div><strong>{stats.totals.requests}</strong><span>{t('health.clientRequests')}</span></div>
                  <div><strong>{fmtBytes(stats.totals.bytes)}</strong><span>{t('health.clientBytesLabel')}</span></div>
                  <div><strong>{stats.totals.savedRenders}</strong><span>{t('health.clientRenders', { n: stats.totals.savedRenders })}</span></div>
                  <div><strong>{stats.totals.skipped}</strong><span>{t('health.clientHidden', { n: stats.totals.skipped })}</span></div>
                </div>
                <EndpointTable per={stats.per} t={t} />
              </div>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}

const RESOURCE_LABEL = {
  [KEYS.PANEL]: '/api/status/panel',
  [KEYS.SYSTEM]: '/api/system/status',
  [KEYS.ESTOP]: '/api/safety/estop/status',
  [KEYS.MISSION_FULL]: '/api/mission/status (manual)'
};

function EndpointTable({ per, t }) {
  const rows = Object.keys(per || {}).filter((k) => per[k].requests > 0);
  if (!rows.length) return <div className="muted small">{t('common.noData')}</div>;
  return (
    <table className="mini-table">
      <caption className="visually-hidden">{t('health.client')}</caption>
      <thead>
        <tr>
          <th scope="col">endpoint</th>
          <th scope="col">req</th>
          <th scope="col">304</th>
          <th scope="col">bytes</th>
          <th scope="col">skipped renders</th>
          <th scope="col">last ms</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((k) => (
          <tr key={k}>
            <td><code>{RESOURCE_LABEL[k] || k}</code></td>
            <td>{per[k].requests}</td>
            <td>{per[k].notModified}</td>
            <td>{fmtBytes(per[k].bytes)}</td>
            <td>{per[k].savedRenders}</td>
            <td>{per[k].lastMs == null ? '—' : Math.round(per[k].lastMs)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
