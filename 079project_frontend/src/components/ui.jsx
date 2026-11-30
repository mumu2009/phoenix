import React, { useEffect, useMemo, useRef, useState } from 'react';
import { sparkline, fmtPct } from '../lib/metrics';

/* Dependency-free UI primitives shared by the v10.3 screens.  Everything here
   is presentational: no fetch, no interval, no global state. */

export function Sparkline({ values, width = 132, height = 34, tone = 'accent', label = 'trend' }) {
  const s = useMemo(() => sparkline(values, width, height), [values, width, height]);
  if (!s.d) return <div className="spark spark-empty" style={{ width, height }} aria-hidden="true" />;
  return (
    <svg
      className={`spark spark-${tone}`}
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      role="img"
      aria-label={`${label}: ${s.last == null ? 'n/a' : Math.round(s.last * 100) / 100}`}
    >
      <path className="spark-area" d={s.area} />
      <path className="spark-line" d={s.d} />
      <circle className="spark-dot" cx={s.points[s.points.length - 1].x} cy={s.points[s.points.length - 1].y} r="2.2" />
    </svg>
  );
}

export function Chip({ tone = '', dot = false, children, title }) {
  return (
    <span className={`chip ${tone}`} title={title}>
      {dot ? <span className={`dot ${tone === 'ok' ? 'ok' : tone === 'bad' ? 'bad' : ''}`} /> : null}
      {children}
    </span>
  );
}

export function Pill({ tone = '', children, title }) {
  return (
    <span className={`pill ${tone}`} title={title}>
      {children}
    </span>
  );
}

/* Semi-circular pressure gauge.  Uses role="meter" so screen readers get the
   numeric value instead of only the colour. */
export function PressureGauge({ value, size = 92, label }) {
  const v = Math.max(0, Math.min(1, Number(value) || 0));
  const r = size / 2 - 7;
  const cx = size / 2;
  const cy = size / 2;
  const circumference = Math.PI * r;
  const filled = circumference * v;
  return (
    <div className="gauge" role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={Math.round(v * 100) / 100} aria-label={label || 'pressure'}>
      <svg width={size} height={size / 2 + 8} viewBox={`0 0 ${size} ${size / 2 + 8}`} aria-hidden="true">
        <path
          className="gauge-track"
          d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
          fill="none"
        />
        <path
          className={`gauge-fill ${v >= 0.99 ? 'hot' : v >= 0.6 ? 'warm' : ''}`}
          d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
          fill="none"
          strokeDasharray={`${filled} ${circumference}`}
        />
      </svg>
      <div className="gauge-value">{fmtPct(v * 100)}</div>
    </div>
  );
}

export function Skeleton({ width = '100%', height = 14, className = '' }) {
  return <div className={`skeleton ${className}`} style={{ width, height }} aria-hidden="true" />;
}

export function SkeletonRows({ rows = 3 }) {
  return (
    <div className="skeleton-stack" aria-hidden="true">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} height={i === 0 ? 18 : 12} width={i % 2 ? '72%' : '92%'} />
      ))}
    </div>
  );
}

export function EmptyState({ title, body, action }) {
  return (
    <div className="empty-state">
      <div className="empty-mark" aria-hidden="true" />
      <div className="empty-title">{title}</div>
      {body ? <div className="empty-body">{body}</div> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({ children, onRetry, retryLabel }) {
  if (!children) return null;
  return (
    <div className="banner banner-error" role="alert">
      <span>{children}</span>
      {onRetry ? (
        <button type="button" className="btn btn-ghost btn-xs" onClick={onRetry}>
          {retryLabel || 'retry'}
        </button>
      ) : null}
    </div>
  );
}

export function OfflineBanner({ online, backendDown, text, backendText }) {
  if (online && !backendDown) return null;
  return (
    <div className={`banner ${online ? 'banner-warn' : 'banner-error'}`} role="status">
      <span className="dot bad" />
      <span>{online ? backendText : text}</span>
    </div>
  );
}

/* "updated Xs ago" that ticks locally (no network).  Kept as a tiny component
   so the rest of the tree does not re-render every second. */
export function LastUpdated({ ts, now, prefix = '' }) {
  if (!ts) return <span className="muted">{prefix} —</span>;
  const secs = Math.max(0, Math.round((now - ts) / 1000));
  const label = secs < 60 ? `${secs}s` : `${Math.floor(secs / 60)}m ${secs % 60}s`;
  return (
    <span className="muted">
      {prefix} {label}
    </span>
  );
}

export function CopyButton({ text, labels }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null);
  useEffect(() => () => timer.current && clearTimeout(timer.current), []);
  const onCopy = async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(text);
      else {
        const ta = document.createElement('textarea');
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      setCopied(true);
      timer.current = setTimeout(() => setCopied(false), 1500);
    } catch (_e) {
      /* clipboard denied: leave the button silent */
    }
  };
  return (
    <button type="button" className="btn btn-ghost btn-xs" onClick={onCopy} aria-live="polite">
      {copied ? labels.copied : labels.copy}
    </button>
  );
}

export function Kbd({ children }) {
  return <kbd className="kbd">{children}</kbd>;
}
