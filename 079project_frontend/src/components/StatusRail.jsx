import React from 'react';
import { useLive, useHubStats, useNow } from '../lib/LiveData';
import { useI18n } from '../lib/i18n';
import { fmtBytes, fmtDuration, fmtPct } from '../lib/metrics';
import { LastUpdated, Skeleton } from './ui';

/* Compact always-visible health rail in the sidebar.

   This component makes ZERO requests of its own: it reads the same poll-hub
   snapshots the first-screen health card uses.  In v10.2 the equivalent
   sidebar panel had its own /api/status/panel timer *and* a second
   /api/system/status timer, duplicating the app's own poll. */
export default function StatusRail({ onOpenMission }) {
  const live = useLive();
  const { t } = useI18n();
  const now = useNow(5000);
  const stats = useHubStats(8000);
  const loading = !live.panel && !live.system;

  return (
    <section className="status-rail" aria-label={t('a11y.status')}>
      <div className="section-title">{t('health.title')}</div>
      {loading ? (
        <div className="status-rail-loading">
          <Skeleton height={10} width="88%" />
          <Skeleton height={10} width="72%" />
          <Skeleton height={10} width="64%" />
        </div>
      ) : (
        <ul className="rail-list">
          <li>
            <span className={`dot ${live.gatewayHttp ? 'ok' : 'bad'}`} />
            <span className="rail-label">{t('health.gateway')}</span>
            <span className="rail-value">{live.gatewayHttp ? fmtDuration(live.uptimeSec * 1000) : t('common.offline')}</span>
          </li>
          <li>
            <span className={`dot ${live.llamaAlive ? 'ok' : 'bad'}`} />
            <span className="rail-label">{t('health.inference')}</span>
            <span className="rail-value">:{live.panel?.llama?.port ?? '—'}</span>
          </li>
          <li>
            <button type="button" className="rail-link" onClick={() => onOpenMission?.()}>
              <span className={`dot ${live.running.length ? 'ok' : ''}`} />
              <span className="rail-label">{t('health.missions')}</span>
              <span className="rail-value">
                {live.running.length}
                {live.pressure != null ? ` · ${fmtPct(live.pressure * 100)}` : ''}
              </span>
            </button>
          </li>
          <li>
            <span className={`dot ${live.rows ? 'ok' : ''}`} />
            <span className="rail-label">{t('health.rows')}</span>
            <span className="rail-value">{live.rows ?? '—'} · {live.window5?.unitPosition || '—'}</span>
          </li>
          <li>
            <span className="dot" />
            <span className="rail-label">WAL</span>
            <span className="rail-value">{fmtBytes(live.wal?.walBytes)}</span>
          </li>
          <li>
            <span className={`dot ${live.s1?.verdict === 'PASS' ? 'ok' : live.s1?.verdict === 'FAIL' ? 'bad' : ''}`} />
            <span className="rail-label">S1</span>
            <span className="rail-value">
              {live.s1?.available ? `${live.s1.verdict} ${live.s1.rung || ''}` : t('health.noEvidence')}
            </span>
          </li>
        </ul>
      )}
      <div className="rail-foot">
        <span className="muted small">
          {t('health.client')}: {stats.totals.requests} req · {fmtBytes(stats.totals.bytes)} ·{' '}
          {stats.totals.savedRenders} {t('common.cached')}
        </span>
        <LastUpdated ts={live.panelTs} now={now} prefix={t('common.updated')} />
      </div>
    </section>
  );
}
