import React, { useMemo, useState } from 'react';
import { useI18n, useToggleLang } from '../lib/i18n';
import { useToggleTheme } from '../lib/useTheme';
import StatusRail from './StatusRail';
import { Kbd } from './ui';

/* Sidebar: identity, live rail, sessions, navigation, and the two global
   toggles (language / theme).  Presentational only - App owns session state. */

const PAGES = ['chat', 'mission', 'config', 'world', 'ops'];
const PAGE_KEY = { chat: 'nav.chat', mission: 'nav.mission', config: 'nav.config', world: 'nav.world', ops: 'nav.ops' };
const PAGE_TITLE = { chat: 'Chat', mission: 'Mission', config: 'Config', world: 'World', ops: '运维' };
const PAGE_TITLE_EN = { chat: 'Chat', mission: 'Mission', config: 'Config', world: 'World', ops: 'Ops' };

function SessionItem({ session, active, onSelect, onDelete, t }) {
  return (
    <div className={`session-item ${active ? 'active' : ''}`}>
      <button type="button" className="session-main" onClick={() => onSelect(session.id)}>
        <span className="session-title">{session.title || t('nav.chat')}</span>
        <span className="session-sub">{new Date(session.createdAt).toLocaleString()}</span>
      </button>
      <button type="button" className="session-del" onClick={() => onDelete(session.id)} title={t('sessions.delete')} aria-label={t('sessions.delete')}>
        ×
      </button>
    </div>
  );
}

export default function Sidebar({
  account,
  sessions,
  activeSessionId,
  activePage,
  onSelectSession,
  onDeleteSession,
  onNewSession,
  onNavigate,
  onLogout,
  onOpenShortcuts
}) {
  const { t, lang } = useI18n();
  const toggleLang = useToggleLang();
  const { theme, toggle: toggleTheme } = useToggleTheme();
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => String(s.title || '').toLowerCase().includes(q));
  }, [sessions, query]);

  const titles = lang === 'en' ? PAGE_TITLE_EN : PAGE_TITLE;

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-title">079 Phoenix</div>
        <div className="brand-sub">{t('app.brandSub')}</div>
      </div>

      <div className="account">
        <div className="account-row">
          <div className="avatar" aria-hidden="true">{(account?.name || 'U').slice(0, 1).toUpperCase()}</div>
          <div className="account-meta">
            <div className="account-name">{account?.name || 'User'}</div>
            <div className="account-id">{account?.id || 'local'}</div>
          </div>
        </div>
        <div className="account-actions">
          <button type="button" className="btn btn-ghost btn-xs" onClick={onLogout}>
            {t('account.logout')}
          </button>
          <button type="button" className="btn btn-xs" onClick={onNewSession}>
            {t('account.newChat')}
          </button>
        </div>
      </div>

      <StatusRail onOpenMission={() => onNavigate('mission')} />

      <div className="sessions">
        <div className="section-title">{t('sessions.title')}</div>
        {sessions.length > 4 ? (
          <input
            className="input input-xs session-search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('sessions.search')}
            aria-label={t('sessions.search')}
          />
        ) : null}
        <div className="session-list">
          {filtered.length === 0 ? (
            <div className="muted small">{sessions.length ? t('common.noData') : t('sessions.empty')}</div>
          ) : (
            filtered.map((s) => (
              <SessionItem
                key={s.id}
                session={s}
                active={s.id === activeSessionId}
                onSelect={onSelectSession}
                onDelete={onDeleteSession}
                t={t}
              />
            ))
          )}
        </div>
      </div>

      <nav className="nav" aria-label={t('nav.sections')}>
        <div className="section-title">{t('nav.sections')}</div>
        <div className="nav-list">
          {PAGES.map((p, i) => (
            <button
              key={p}
              type="button"
              className={`nav-item ${activePage === p ? 'active' : ''}`}
              onClick={() => onNavigate(p)}
              aria-current={activePage === p ? 'page' : undefined}
              title={`${t(PAGE_KEY[p])} (${i + 1})`}
            >
              <span>{titles[p]}</span>
              <Kbd>{i + 1}</Kbd>
            </button>
          ))}
        </div>
      </nav>

      <div className="sidebar-foot">
        <button type="button" className="btn btn-ghost btn-xs" onClick={toggleLang} aria-label={t('a11y.lang')} title={t('a11y.lang')}>
          {t('lang.zh')} / {t('lang.en')}
        </button>
        <button type="button" className="btn btn-ghost btn-xs" onClick={toggleTheme} aria-label={t('a11y.theme')} title={t('a11y.theme')}>
          {theme === 'dark' ? '☀' : '☾'} {theme === 'dark' ? t('theme.light') : t('theme.dark')}
        </button>
        <button type="button" className="btn btn-ghost btn-xs" onClick={onOpenShortcuts}>
          ? {t('common.shortcuts')}
        </button>
      </div>
    </aside>
  );
}
