import React, { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import './App.css';
import AuthGate from './components/AuthGate';
import { api } from './api/client';
import Sidebar from './components/Sidebar';
import HealthOverview from './components/HealthOverview';
import ChatView from './components/ChatView';
import ShortcutsDialog from './components/ShortcutsDialog';
import { I18nProvider, useI18n } from './lib/i18n';
import { LiveDataProvider, useLive, useOnline } from './lib/LiveData';
import { hub } from './lib/poll';
import { KEYS } from './lib/resources';
import { recordChatLatency } from './lib/metrics';
import { useToggleTheme } from './lib/useTheme';
import { useToggleLang } from './lib/i18n';
import { SkeletonRows } from './components/ui';

/* Secondary pages are code-split: the first screen (chat) stays in the main
   bundle, while Config/World/Ops/Mission ship as separate chunks fetched only
   when the operator opens them.  This keeps the initial JS smaller than the
   v10.2 build even though the app now does far more in the browser. */
const ConfigPanel = lazy(() => import('./components/ConfigPanel'));
const WorldPanel = lazy(() => import('./components/WorldPanel'));
const OpsPanel = lazy(() => import('./components/OpsPanel'));
const MissionPage = lazy(() => import('./components/MissionPage'));

function PageSkeleton({ label }) {
  return (
    <div className="page-wrap">
      <div className="page-head">
        <div>
          <div className="skeleton" style={{ width: 180, height: 22 }} />
          <div className="skeleton" style={{ width: 280, height: 12, marginTop: 8 }} />
        </div>
      </div>
      <div className="card" aria-busy="true" aria-label={label}>
        <SkeletonRows rows={5} />
      </div>
    </div>
  );
}

const loadJson = (key, fallback) => {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw);
  } catch (_e) {
    return fallback;
  }
};

const saveJson = (key, value) => {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (_e) {
    /* quota - sessions are a convenience, never correctness-critical */
  }
};

const newSessionId = () => `s_${Date.now().toString(36)}_${Math.random().toString(16).slice(2)}`;
const MAX_SESSIONS = 50;

/* Global connectivity banner.  Own component so only it re-renders when the
   poll state changes on a 30 s cadence (the shell itself does not subscribe). */
function GlobalBanner() {
  const online = useOnline();
  const live = useLive();
  const { t } = useI18n();
  if (!online) {
    return (
      <div className="banner banner-error global-banner" role="status">
        <span className="dot bad" /> {t('net.offlineBanner')}
      </div>
    );
  }
  if (live.panelError && live.systemError) {
    return (
      <div className="banner banner-warn global-banner" role="status">
        <span className="dot bad" /> {t('net.backendDown')}
      </div>
    );
  }
  return null;
}

function AppShell() {
  const { t } = useI18n();
  const { toggle: toggleTheme } = useToggleTheme();
  const toggleLang = useToggleLang();
  const [account, setAccount] = useState(() => loadJson('phoenix.account', { id: 'local', name: 'User', role: 'user' }));
  const [sessions, setSessions] = useState(() => loadJson('phoenix.sessions', []));
  const [activeSessionId, setActiveSessionId] = useState(() => loadJson('phoenix.activeSessionId', null));
  const [activePage, setActivePage] = useState(() => loadJson('phoenix.activePage', 'chat'));
  const [busy, setBusy] = useState(false);
  const [pendingSince, setPendingSince] = useState(0);
  const [error, setError] = useState(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [providerStats, setProviderStats] = useState(() => loadJson('phoenix.providerStats', { core: { count: 0, totalLatency: 0 } }));
  const inputRef = useRef(null);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) || null,
    [sessions, activeSessionId]
  );

  useEffect(() => saveJson('phoenix.account', account), [account]);
  useEffect(() => saveJson('phoenix.sessions', sessions), [sessions]);
  useEffect(() => saveJson('phoenix.activeSessionId', activeSessionId), [activeSessionId]);
  useEffect(() => saveJson('phoenix.activePage', activePage), [activePage]);
  useEffect(() => saveJson('phoenix.providerStats', providerStats), [providerStats]);

  /* Identity: one /auth/me on mount, no polling. */
  useEffect(() => {
    let cancelled = false;
    api
      .authMe()
      .then((out) => {
        if (cancelled || !out?.user) return;
        setAccount({
          id: out.user.username,
          name: out.user.username,
          role: out.user.role || 'user',
          email: out.user.email || ''
        });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const ensureSession = useCallback(() => {
    if (activeSession) return activeSession;
    const session = { id: newSessionId(), title: 'New chat', createdAt: Date.now(), messages: [] };
    setSessions((prev) => [session, ...prev].slice(0, MAX_SESSIONS));
    setActiveSessionId(session.id);
    return session;
  }, [activeSession]);

  const appendMessage = useCallback((sessionId, msg) => {
    setSessions((prev) =>
      prev.map((s) =>
        s.id === sessionId
          ? {
              ...s,
              messages: [...s.messages, msg],
              title:
                s.title === 'New chat' && msg.role === 'user'
                  ? msg.text.slice(0, 28) || t('nav.chat')
                  : s.title
            }
          : s
      )
    );
  }, [t]);

  const send = useCallback(
    async (text, imagePayload) => {
      const trimmed = String(text || '').trim();
      if (!trimmed || busy) return;
      setError(null);
      setBusy(true);
      setPendingSince(Date.now());
      const session = ensureSession();
      const sid = session.id;
      const image = imagePayload?.image || null;
      appendMessage(sid, {
        id: `m_${Date.now()}_u`,
        role: 'user',
        text: trimmed,
        ts: Date.now(),
        meta: imagePayload?.preview ? { image: { preview: imagePayload.preview, graphContext: imagePayload.image?.graphContext || '' } } : null
      });
      try {
        const r = await api.chat(trimmed, sid, image ? { image } : {});
        const disconnected = r?.connected === false || r?.error === 'disconnected' || r?.result?.error === 'disconnected';
        if (disconnected) {
          setError(t('chat.errDisconnected'));
          appendMessage(sid, {
            id: `m_${Date.now()}_e`,
            role: 'system',
            text: `${t('common.error')}: ${t('chat.errDisconnected')}`,
            ts: Date.now(),
            meta: { retryText: trimmed }
          });
          return;
        }
        if (r?.error === 'chat-busy') {
          setError(t('chat.errBusy'));
          appendMessage(sid, {
            id: `m_${Date.now()}_b`,
            role: 'system',
            text: t('chat.errBusy'),
            ts: Date.now(),
            meta: { retryText: trimmed }
          });
          return;
        }
        const reply = r?.result?.reply ?? '';
        if (!reply) return;
        appendMessage(sid, {
          id: `m_${Date.now()}_a`,
          role: 'assistant',
          text: reply,
          ts: Date.now(),
          meta: {
            provider: r?.provider || 'core',
            latency: r?.result?.latency,
            seeds: r?.result?.seeds,
            memes: r?.result?.memes,
            addon: r?.result?.addon,
            imageContext: r?.result?.imageContext,
            reveal: true
          }
        });
        recordChatLatency(r?.result?.latency);
        const latency = Number(r?.result?.latency);
        setProviderStats((prev) => {
          const cur = prev?.core || { count: 0, totalLatency: 0 };
          return {
            ...(prev || {}),
            core: { count: cur.count + 1, totalLatency: cur.totalLatency + (Number.isFinite(latency) ? latency : 0) }
          };
        });
      } catch (e) {
        setError(e.message);
        appendMessage(sid, {
          id: `m_${Date.now()}_x`,
          role: 'system',
          text: `${t('common.error')}: ${e.message}`,
          ts: Date.now(),
          meta: { retryText: trimmed }
        });
      } finally {
        setBusy(false);
        setPendingSince(0);
        setTimeout(() => inputRef.current?.focus(), 0);
      }
    },
    [busy, ensureSession, appendMessage, t]
  );

  const retryLast = useCallback(() => {
    if (busy) return;
    const msgs = activeSession?.messages || [];
    const lastUser = [...msgs].reverse().find((m) => m.role === 'user');
    if (lastUser) send(lastUser.text, null);
  }, [activeSession, busy, send]);

  const onRevealed = useCallback((messageId) => {
    setSessions((prev) =>
      prev.map((s) => ({
        ...s,
        messages: s.messages.map((m) =>
          m.id === messageId && m.meta?.reveal ? { ...m, meta: { ...m.meta, reveal: false } } : m
        )
      }))
    );
  }, []);

  const newSession = useCallback(() => {
    const session = { id: newSessionId(), title: 'New chat', createdAt: Date.now(), messages: [] };
    setSessions((prev) => [session, ...prev].slice(0, MAX_SESSIONS));
    setActiveSessionId(session.id);
    setActivePage('chat');
    setError(null);
    setTimeout(() => inputRef.current?.focus(), 0);
  }, []);

  const deleteSession = useCallback((id) => {
    setSessions((prev) => prev.filter((s) => s.id !== id));
    setActiveSessionId((prev) => (prev === id ? null : prev));
  }, []);

  const navigate = useCallback((page) => {
    setActivePage(page);
    setError(null);
    if (page === 'chat') setTimeout(() => inputRef.current?.focus(), 0);
  }, []);

  const logout = useCallback(() => {
    api.authLogout().finally(() => window.location.reload());
  }, []);

  /* Global keyboard shortcuts.  Digits/letters are ignored while typing, so the
     composer stays a normal textarea. */
  useEffect(() => {
    const onKey = (e) => {
      const el = e.target;
      const typing = el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable);
      const mod = e.ctrlKey || e.metaKey;
      if (e.key === 'Escape') {
        if (shortcutsOpen) setShortcutsOpen(false);
        return;
      }
      if (mod && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (activePage !== 'chat') navigate('chat');
        setTimeout(() => inputRef.current?.focus(), 0);
        return;
      }
      if (mod && e.key.toLowerCase() === 'j') {
        e.preventDefault();
        toggleTheme();
        return;
      }
      if (mod && e.key.toLowerCase() === 'l') {
        e.preventDefault();
        toggleLang();
        return;
      }
      if (mod && e.key.toLowerCase() === 'r') {
        e.preventDefault();
        hub.refreshAll({ force: true });
        return;
      }
      if (mod && (e.key === '/' || e.key === '?')) {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        return;
      }
      if (typing) return;
      if (e.key === '?') {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
        return;
      }
      if (/^[1-5]$/.test(e.key)) {
        e.preventDefault();
        navigate(['chat', 'mission', 'config', 'world', 'ops'][Number(e.key) - 1]);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [shortcutsOpen, activePage, navigate, toggleTheme, toggleLang]);

  const scrollToComposer = useCallback(() => {
    if (activePage !== 'chat') navigate('chat');
    setTimeout(() => inputRef.current?.focus(), 0);
  }, [activePage, navigate]);

  return (
    <div className="phoenix-root">
      <a className="skip-link" href="#main-content">
        {t('a11y.skip')}
      </a>
      <Sidebar
        account={account}
        sessions={sessions}
        activeSessionId={activeSessionId}
        activePage={activePage}
        onSelectSession={(id) => {
          setActiveSessionId(id);
          navigate('chat');
        }}
        onDeleteSession={deleteSession}
        onNewSession={newSession}
        onNavigate={navigate}
        onLogout={logout}
        onOpenShortcuts={() => setShortcutsOpen(true)}
      />

      <main className="main" id="main-content" tabIndex={-1} aria-label={t('a11y.main')}>
        <GlobalBanner />
        {activePage === 'chat' ? (
          <>
            <HealthOverview onOpenMission={() => navigate('mission')} />
            <ChatView
              session={activeSession}
              busy={busy}
              pendingSince={pendingSince}
              error={error}
              onSend={send}
              onRetry={retryLast}
              onRevealed={onRevealed}
              onError={(msg) => setError(msg)}
              inputRef={inputRef}
              providerCount={providerStats?.core?.count || 0}
              onOpenShortcuts={() => setShortcutsOpen(true)}
              onOpenMission={() => navigate('mission')}
            />
          </>
        ) : activePage === 'mission' ? (
          <Suspense fallback={<PageSkeleton label={t('nav.mission')} />}>
            <MissionPage onError={(msg) => setError(msg)} onOpenShortcuts={() => setShortcutsOpen(true)} />
          </Suspense>
        ) : (
          <div className="page-wrap">
            <div className="page-head">
              <div>
                <h1 className="page-title">
                  {activePage === 'config' ? t('page.configTitle') : activePage === 'world' ? t('page.worldTitle') : t('page.opsTitle')}
                </h1>
              </div>
              <div className="page-actions">
                <button type="button" className="btn btn-ghost btn-xs" onClick={scrollToComposer}>
                  ← {t('nav.chat')}
                </button>
                <button type="button" className="btn btn-ghost btn-xs" onClick={() => hub.refreshAll({ force: true })}>
                  ↻ {t('common.refresh')}
                </button>
              </div>
            </div>
            <Suspense fallback={<PageSkeleton label={activePage} />}>
              {activePage === 'config' ? (
                <ConfigPanel onError={(msg) => setError(msg)} providerStats={providerStats} />
              ) : activePage === 'world' ? (
                <WorldPanel activeSessionId={activeSessionId} ensureSession={ensureSession} onError={(msg) => setError(msg)} />
              ) : (
                <OpsPanel onError={(msg) => setError(msg)} isAdmin={account?.role === 'admin'} />
              )}
            </Suspense>
            {error ? (
              <div className="banner banner-error" role="alert">
                {error}
                <button type="button" className="btn btn-ghost btn-xs" onClick={() => setError(null)}>
                  {t('common.close')}
                </button>
              </div>
            ) : null}
          </div>
        )}
      </main>

      <ShortcutsDialog open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
    </div>
  );
}

export default function App() {
  return (
    <AuthGate>
      <I18nProvider>
        <LiveDataProvider>
          <AppShell />
        </LiveDataProvider>
      </I18nProvider>
    </AuthGate>
  );
}

/* Re-exported for tests/tools that assert the request budget. */
export { KEYS };
