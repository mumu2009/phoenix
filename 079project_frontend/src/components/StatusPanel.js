import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';

/* v10.2 status panel: one compact, always-visible read of the facts that
   matter when the system is "not unattended" - gateway/llama liveness, the
   window-5 unit-row channel, SQLite WAL size, the newest S1 stability
   verdict, the hint-cache counters, and a compact "what the model is doing"
   view (mission state, pressure, deliverable size, rows used).

   It polls TWO small endpoints every 20 s, only while the tab is visible:
     /api/status/panel   (frontend: files, WAL, S1, hint cache, missions)
     /api/system/status  (gateway: uptime + window5 counters)
   The previous MissionPanel poll (4 endpoints / 8 s, including the multi-MB
   /api/mission/status) is untouched for the Mission page; this sidebar never
   requests that payload.  No new dependency, no context provider. */

const STATE_LABEL = {
  0: { text: 'idle', tone: '' },
  1: { text: 'running', tone: 'ok' },
  2: { text: 'completed', tone: 'ok' },
  3: { text: 'failed', tone: 'bad' }
};

export const fmtBytes = (n) => {
  if (n == null || n < 0) return '—';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
};

export const fmtAge = (ms) => {
  if (ms == null || ms < 0) return '—';
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
};

export default function StatusPanel({ onError }) {
  const [panel, setPanel] = useState(null);
  const [gateway, setGateway] = useState(null);
  const errRef = useRef(onError);
  errRef.current = onError;
  const gwFailRef = useRef(0);
  const gwTimerRef = useRef(null);
  const panelTimerRef = useRef(null);

  /* The local panel (/api/status/panel: WAL, S1, rows, missions, hint cache)
     is cheap and always refreshed every 20 s.  The gateway's own
     /api/system/status is the one that degrades under load; it backs off to
     60 s after two consecutive failures instead of being hammered. */
  const refreshPanel = useCallback(async () => {
    if (typeof document !== 'undefined' && document.hidden) return;
    try {
      setPanel(await api.statusPanel());
    } catch (e) {
      errRef.current?.(e?.message || 'status panel unavailable');
    }
    panelTimerRef.current = setTimeout(refreshPanel, 20000);
  }, []);

  const refreshGateway = useCallback(async () => {
    if (typeof document !== 'undefined' && document.hidden) return;
    try {
      setGateway(await api.systemStatus());
      gwFailRef.current = 0;
    } catch (_e) {
      gwFailRef.current += 1;
    }
    gwTimerRef.current = setTimeout(refreshGateway, gwFailRef.current >= 2 ? 60000 : 20000);
  }, []);

  useEffect(() => {
    refreshPanel();
    refreshGateway();
    const onVis = () => {
      if (!document.hidden) {
        if (panelTimerRef.current) clearTimeout(panelTimerRef.current);
        if (gwTimerRef.current) clearTimeout(gwTimerRef.current);
        refreshPanel();
        refreshGateway();
      }
    };
    document.addEventListener('visibilitychange', onVis);
    return () => {
      if (panelTimerRef.current) clearTimeout(panelTimerRef.current);
      if (gwTimerRef.current) clearTimeout(gwTimerRef.current);
      document.removeEventListener('visibilitychange', onVis);
    };
  }, [refreshPanel, refreshGateway]);

  const unit = gateway?.window5?.unitPipeline || null;
  const dispatch = panel?.window5?.lastDispatch || null;
  const sent = unit ? unit.softPositions : dispatch ? dispatch.sent : null;
  const rows = unit ? unit.rows : null;
  const droppedRaw = unit ? unit.widthDropped : dispatch ? dispatch.widthDropped : null;
  /* -1 means "field not present in the parsed log line", not a count. */
  const dropped = droppedRaw != null && droppedRaw >= 0 ? droppedRaw : '—';
  const placement = panel?.window5?.unitPosition || gateway?.window5?.unitPosition || '—';
  const wal = panel?.wal?.main || null;
  const s1 = panel?.s1 || null;
  const hint = panel?.hintCache || null;
  const gwUp = panel?.gateway?.alive || gateway?.ok;
  const gwHttp = gateway?.ok === true;
  const missionBlock = panel?.missions || null;
  const allMissions = Array.isArray(missionBlock?.items) ? missionBlock.items : [];
  const running = allMissions.filter((m) => m.state === 1);
  const shown = (running.length ? running : allMissions).slice(0, 3);

  return (
    <div className="status-panel">
      <div className="section-title">系统状态</div>
      <div className="status-row">
        <span className={`dot ${gwUp ? 'ok' : 'bad'}`} />
        <span className="muted">
          网关 :{panel?.gateway?.port ?? '—'} {gwUp ? '在线' : '不可达'} ·{' '}
          {gwHttp ? `HTTP ok · up ${fmtAge((gateway?.uptime || 0) * 1000)}` : 'HTTP 无响应'}
        </span>
      </div>
      <div className="status-row">
        <span className={`dot ${panel?.llama?.alive ? 'ok' : 'bad'}`} />
        <span className="muted">推理 :{panel?.llama?.port ?? '—'} {panel?.llama?.alive ? '存活' : '未连通'}</span>
      </div>
      <div className="status-row">
        <span className="muted">
          窗口5 行通道 {placement} · rows {sent ?? '—'} · dropped {dropped ?? '—'}
        </span>
      </div>
      <div className="status-row">
        <span className="muted">WAL {fmtBytes(wal?.walBytes)} · 主库 {fmtBytes(wal?.dbBytes)}</span>
      </div>
      <div className="status-row">
        <span className={`dot ${s1?.verdict === 'PASS' ? 'ok' : s1?.verdict === 'FAIL' ? 'bad' : ''}`} />
        <span className="muted">
          S1 {s1?.available ? `${s1.verdict || '?'} ${s1.rung || ''}` : '无证据'}
          {s1?.available ? ` · ${fmtAge((s1.ageHours || 0) * 3600000)}前` : ''}
        </span>
      </div>
      <div className="status-row">
        <span className="muted">
          提示缓存 hit {hint?.hits ?? '—'} / miss {hint?.misses ?? '—'} · 模型调用 {hint?.summaryModelCalls ?? '—'}
        </span>
      </div>

      <div className="section-title" style={{ marginTop: 10 }}>
        模型在做什么
      </div>
      {shown.length === 0 ? (
        <div className="status-row">
          <span className="muted">
            {missionBlock?.available ? `无运行任务（共 ${missionBlock.total ?? 0} 个）` : '无任务数据'}
          </span>
        </div>
      ) : (
        shown.map((m) => {
          const st = STATE_LABEL[m.state] || { text: String(m.state), tone: '' };
          return (
            <div className="status-row" key={m.id || st.text}>
              <span className={`dot ${st.tone}`} />
              <span className="muted">
                {st.text} · 压力 {Number(m.pressure || 0).toFixed(2)} · 交付 {m.deliverableChars ?? 0} 字
                {rows != null ? ` · rows ${rows}` : ''}
                {m.children ? ` · 子盒 ${m.children}` : ''}
              </span>
            </div>
          );
        })
      )}
      {dispatch && sent != null ? (
        <div className="status-row">
          <span className="muted">
            最近派发 sent={dispatch.sent} · 尾窗 {dispatch.sentPositiveInTail ?? 0}/{dispatch.dispatchesInTail ?? 0} 次带行
          </span>
        </div>
      ) : null}
    </div>
  );
}
