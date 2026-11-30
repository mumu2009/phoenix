import React, { useEffect, useRef } from 'react';
import { useI18n } from '../lib/i18n';
import { Kbd } from './ui';

/* Keyboard-shortcut cheatsheet.  Rendered as a modal dialog with a focusable
   close button, Escape handling and a backdrop click.  Focus returns to the
   element that opened it (the opener is remembered on mount). */
export default function ShortcutsDialog({ open, onClose }) {
  const { t } = useI18n();
  const closeRef = useRef(null);
  const openerRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    openerRef.current = document.activeElement;
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    document.addEventListener('keydown', onKey);
    const timer = setTimeout(() => closeRef.current?.focus(), 30);
    return () => {
      document.removeEventListener('keydown', onKey);
      clearTimeout(timer);
      try {
        openerRef.current?.focus?.();
      } catch (_e) {
        /* ignore */
      }
    };
  }, [open, onClose]);

  if (!open) return null;

  const rows = [
    ['1 – 5', t('shortcuts.nav')],
    ['Ctrl/⌘ K', t('shortcuts.focus')],
    ['Enter', t('shortcuts.send')],
    ['Esc', t('shortcuts.escape')],
    ['Ctrl/⌘ R', t('shortcuts.refresh')],
    ['?', t('shortcuts.help')],
    ['Ctrl/⌘ J', t('shortcuts.theme')],
    ['Ctrl/⌘ L', t('shortcuts.lang')]
  ];

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="shortcuts-title">
        <div className="modal-head">
          <h2 id="shortcuts-title">{t('shortcuts.title')}</h2>
          <button ref={closeRef} type="button" className="btn btn-ghost btn-xs" onClick={onClose} aria-label={t('common.close')}>
            ✕
          </button>
        </div>
        <table className="shortcuts-table">
          <tbody>
            {rows.map(([keys, label]) => (
              <tr key={keys}>
                <th scope="row"><Kbd>{keys}</Kbd></th>
                <td>{label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
