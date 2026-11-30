import React, { useCallback, useRef, useState } from 'react';
import { api } from '../api/client';
import { useI18n } from '../lib/i18n';
import { Chip, ErrorBanner, Pill } from './ui';

/* Image attach + visual search panel (v10.3).

   Behaviour changes vs v10.2:
     * the expensive /vision/search result is memoised per file (name+size+
       lastModified) in a module-level cache, so re-selecting the same image or
       re-opening the panel never re-runs the encoder/index build;
     * the last known index facts (count/dim/head) are persisted in
       localStorage so the panel can show them before the first search;
     * results render real thumbnails when the gallery is web-reachable
       (`REACT_APP_VISION_THUMB_BASE`, default `/gallery/`), with a ranked
       placeholder tile fallback and an accessible score bar per match;
     * a 403 (flag off) is a quiet state, not an error. */

/* Thumbnail base.  /vision/search returns absolute gallery paths, which the
   browser cannot read.  A deployment therefore needs the gallery images to be
   reachable over HTTP.  Two supported shapes:
     * a real route (recommended): backend GET /vision/thumb?path=... -> image;
       point this base at it,
     * any existing static mount that serves the gallery by basename,
   and the default `/gallery/` if the operator copies thumbnails under the web
   root and adds that route.  Until then each match renders a deterministic
   colour tile with rank + label + score, and the panel states why. */
const THUMB_BASE =
  (typeof window !== 'undefined' && window.__PHOENIX_VISION_THUMB_BASE__) ||
  process.env.REACT_APP_VISION_THUMB_BASE ||
  '/gallery/';
const RESULT_CACHE = new Map(); // key -> { info, search, at }
const RESULT_CACHE_MAX = 8;
const INDEX_KEY = 'phoenix.vision.index.v1';

/* Stable hue per label so placeholder tiles are distinguishable without
   pretending to be the real image. */
function hueFor(label) {
  const s = String(label || '');
  let h = 0;
  for (let i = 0; i < s.length; i += 1) h = (h * 31 + s.charCodeAt(i)) % 360;
  return h;
}

function loadIndexFacts() {
  try {
    const raw = window.localStorage.getItem(INDEX_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (_e) {
    return null;
  }
}

function saveIndexFacts(facts) {
  try {
    window.localStorage.setItem(INDEX_KEY, JSON.stringify(facts));
  } catch (_e) {
    /* ignore */
  }
}

const basename = (p) => String(p || '').split(/[\\/]/).pop();

function rememberFile(key, value) {
  if (!key) return;
  RESULT_CACHE.set(key, { ...value, at: Date.now() });
  while (RESULT_CACHE.size > RESULT_CACHE_MAX) {
    const oldest = [...RESULT_CACHE.entries()].sort((a, b) => a[1].at - b[1].at)[0];
    RESULT_CACHE.delete(oldest[0]);
  }
}

function MatchTile({ match, rank }) {
  const [broken, setBroken] = useState(false);
  const { t } = useI18n();
  const score = Math.max(0, Math.min(1, Number(match.score) || 0));
  const thumb = broken || !match.path ? '' : `${THUMB_BASE}${encodeURIComponent(basename(match.path))}`;
  return (
    <li className="match-tile">
      <div className={`match-thumb ${thumb ? '' : 'match-thumb-empty'}`}>
        {thumb ? (
          <img src={thumb} alt={match.label || basename(match.path)} loading="lazy" onError={() => setBroken(true)} />
        ) : (
          <span
            className="match-thumb-mark"
            aria-hidden="true"
            style={{ background: `linear-gradient(135deg, hsl(${hueFor(match.label)} 70% 42%), hsl(${(hueFor(match.label) + 40) % 360} 65% 28%))` }}
          >
            {rank}
          </span>
        )}
        <span className="match-rank">{rank}</span>
      </div>
      <div className="match-meta">
        {/* The backend sets id=file stem and label=parent folder; the folder
            name ("gallery") is the same for every hit, so show the id first. */}
        <div className="match-label" title={match.path || match.id}>{match.id || match.label || '—'}</div>
        <div className="score-bar" role="img" aria-label={`${t('chat.visionScore')} ${score.toFixed(3)}`}>
          <span style={{ width: `${Math.round(score * 100)}%` }} />
        </div>
        <div className="match-score">{score.toFixed(3)}</div>
      </div>
    </li>
  );
}

export default function ImagePanel({ onAttach, onError }) {
  const { t } = useI18n();
  const fileRef = useRef(null);
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState(null);
  const [search, setSearch] = useState(null);
  const [cachedHit, setCachedHit] = useState(false);
  const [failure, setFailure] = useState('');
  const [indexFacts, setIndexFacts] = useState(() => loadIndexFacts());

  const clear = useCallback(() => {
    setPreview('');
    setInfo(null);
    setSearch(null);
    setFailure('');
    setCachedHit(false);
    onAttach(null);
    if (fileRef.current) fileRef.current.value = '';
  }, [onAttach]);

  const onFile = useCallback(
    async (file) => {
      if (!file) return;
      setBusy(true);
      setFailure('');
      setCachedHit(false);
      const cacheKey = `${file.name}:${file.size}:${file.lastModified}`;
      try {
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(new Error('read image failed'));
          reader.readAsDataURL(file);
        });
        setPreview(String(dataUrl));

        const cached = RESULT_CACHE.get(cacheKey);
        if (cached) {
          setInfo(cached.info || null);
          setSearch(cached.search || null);
          setCachedHit(true);
          onAttach(
            cached.info?.ok
              ? {
                  image: {
                    embedding: cached.info.embedding || [],
                    graphContext: cached.info.graphContext || '',
                    details: cached.info.details || [],
                    detections: cached.info.detections || []
                  }
                }
              : null
          );
          return;
        }

        const analyzed = await api.visionAnalyze(String(dataUrl));
        setInfo(analyzed);
        onAttach(
          analyzed?.ok
            ? {
                image: {
                  embedding: analyzed.embedding || [],
                  graphContext: analyzed.graphContext || '',
                  details: analyzed.details || [],
                  detections: analyzed.detections || []
                }
              }
            : null
        );

        let found = null;
        try {
          found = await api.visionSearch(String(dataUrl), { topK: 6 });
          setSearch(found);
          if (found?.index) {
            const facts = {
              count: found.index.count,
              dim: found.index.dim,
              files: found.index.files,
              head: !!found.imageHeadActive,
              buildMs: found.index.buildMs,
              at: Date.now()
            };
            setIndexFacts(facts);
            saveIndexFacts(facts);
          }
        } catch (searchErr) {
          const status = Number(searchErr?.status);
          const msg = String(searchErr?.message || 'vision search unavailable');
          // 403 = flag off; 400 = no gallery / bad query image.  Both are
          // configuration states a user can act on, so show the quiet hint
          // (with the server text in the tooltip) instead of a red banner.
          const quiet = status === 403 || status === 400;
          found = { ok: false, disabled: quiet, status, error: msg };
          setSearch(found);
          if (!quiet) setFailure(msg);
        }
        rememberFile(cacheKey, { info: analyzed, search: found });
      } catch (err) {
        setFailure(err.message || 'image analyze failed');
        setInfo(null);
        setSearch(null);
        onAttach(null);
        onError?.(err.message);
      } finally {
        setBusy(false);
      }
    },
    [onAttach, onError]
  );

  const results = Array.isArray(search?.results) ? search.results.slice(0, 6) : [];

  return (
    <div className="image-panel">
      <div className="image-panel-tools">
        <button type="button" className="btn btn-ghost btn-xs" onClick={() => fileRef.current?.click()} disabled={busy}>
          {busy ? t('chat.analyzing') : t('chat.addImage')}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          className="visually-hidden"
          aria-label={t('chat.addImage')}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onFile(f);
            e.target.value = '';
          }}
        />
        {preview ? (
          <button type="button" className="btn btn-ghost btn-xs" onClick={clear}>
            {t('chat.removeImage')}
          </button>
        ) : null}
        {indexFacts ? (
          <span className="muted small" title="vision.search index">
            {t('chat.visionIndex', { n: indexFacts.count ?? 0, d: indexFacts.dim ?? 0 })}
            {indexFacts.head ? ' · head ON' : ' · head OFF'}
          </span>
        ) : null}
        {cachedHit ? <Pill tone="ok">{t('common.cached')}</Pill> : null}
      </div>

      <ErrorBanner>{failure}</ErrorBanner>

      {preview ? (
        <div className="image-attach-row">
          <img src={preview} alt={t('chat.imageAttached')} className="image-preview" />
          <div className="image-meta">
            <div className="image-title">
              {t('chat.imageAttached')}
              {info ? (
                <span className={`head-badge ${info.imageHeadActive ? 'on' : ''}`}>
                  {info.imageHeadActive ? t('chat.headOn') : t('chat.headOff')} · {info.embeddingDim ?? 0}d
                </span>
              ) : null}
            </div>
            <div className="image-sub">
              {info?.graphContext || (info?.ok ? t('chat.attachNote') : t('common.loading'))}
            </div>

            <div className="vision-search">
              <div className="vision-search-title">{t('chat.visionTitle')}</div>
              {search?.ok && results.length ? (
                <ul className="match-list">
                  {results.map((r, i) => (
                    <MatchTile key={r.id || r.path || i} match={r} rank={i + 1} />
                  ))}
                </ul>
              ) : (
                <div className="vision-search-sub" title={search?.error || undefined}>
                  {search?.disabled
                    ? (search?.status === 403 ? t('chat.visionDisabled') : t('chat.visionUnavailable'))
                    : busy ? t('chat.analyzing') : t('chat.visionNoMatch')}
                </div>
              )}
              {search?.ok && results.length ? (
                <div className="vision-search-sub">
                  {t('chat.visionIndex', { n: search.index?.count ?? 0, d: search.index?.dim ?? 0 })} ·{' '}
                  {search.imageHeadActive ? t('chat.headOn') : t('chat.headOff')}
                  {search.queryMs != null ? ` · ${search.queryMs}ms` : ''}
                </div>
              ) : null}
              {!results.length && search?.ok === false && !search?.disabled ? (
                <div className="vision-search-sub">{t('chat.visionThumbFallback')}</div>
              ) : null}
            </div>
          </div>
          <div className="image-panel-actions">
            <Chip tone={info?.ok ? 'ok' : ''}>{info?.ok ? 'vision ok' : t('common.loading')}</Chip>
          </div>
        </div>
      ) : (
        <div className="image-panel-empty muted small">{t('chat.attachNote')}</div>
      )}
    </div>
  );
}
