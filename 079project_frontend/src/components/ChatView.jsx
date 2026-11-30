import React, { memo, useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { convertToWavBase64 } from '../lib/audio';
import { useI18n } from '../lib/i18n';
import { useReveal } from '../lib/useReveal';
import { useLive, useNow, useOnline } from '../lib/LiveData';
import { fetchHint } from '../lib/resources';
import {
  Chip,
  CopyButton,
  EmptyState,
  ErrorBanner,
  OfflineBanner,
  Pill,
  Kbd
} from './ui';
import ImagePanel from './ImagePanel';

/* Chat experience (v10.3): no background polling on this page at all.
   - an honest "thinking" state while /api/chat is in flight (the backend
     returns the whole reply, there is no token stream);
   - a bounded progressive reveal of the buffered reply (1.4 s, skippable);
   - one cached hint request per assistant turn, rendered as clickable chips;
   - empty / offline / error / retry states, keyboard-first composer. */

const ROLE_LABEL = { user: 'you', assistant: 'phoenix', system: 'system' };

function TypingIndicator({ startedAt }) {
  const { t } = useI18n();
  const now = useNow(1000);
  const secs = startedAt ? Math.max(0, Math.round((now - startedAt) / 1000)) : 0;
  return (
    <div className="msg assistant typing-msg" aria-live="polite">
      <div className="msg-role">phoenix</div>
      <div className="msg-bubble">
        <div className="typing">
          <span className="typing-dots" aria-hidden="true">
            <i /><i /><i />
          </span>
          <span>{t('chat.thinking')}</span>
          {startedAt ? <span className="typing-elapsed">{t('chat.elapsed', { s: secs })}</span> : null}
        </div>
        <div className="typing-hint muted small">{t('chat.thinkingHint')}</div>
      </div>
    </div>
  );
}

const ChatMessage = memo(function ChatMessage({ message: m, reveal, onRevealed, onRetry }) {
  const { t } = useI18n();
  const { shown, done, skip } = useReveal(m.text, { enabled: !!reveal, resetKey: m.id });
  const text = reveal && !done ? shown : m.text;
  const isError = m.role === 'system' && /error|失败|timeout/i.test(m.text || '');
  const canRetry = isError && m.meta?.retryText && onRetry;

  useEffect(() => {
    if (reveal && done) onRevealed?.(m.id);
  }, [reveal, done, m.id, onRevealed]);

  return (
    <article className={`msg ${m.role} ${isError ? 'msg-error' : ''}`} aria-label={ROLE_LABEL[m.role] || m.role}>
      <div className="msg-role">{ROLE_LABEL[m.role] || m.role}</div>
      <div className="msg-bubble">
        <div className="msg-text">{text || t('chat.emptyReply')}</div>
        {reveal && !done ? (
          <button type="button" className="btn btn-ghost btn-xs msg-skip" onClick={skip}>
            {t('common.skip')}
          </button>
        ) : null}
        {m.meta?.image?.preview ? (
          <div className="msg-image">
            <img src={m.meta.image.preview} alt={t('chat.imageAttached')} />
          </div>
        ) : null}
        {m.meta ? (
          <div className="msg-meta">
            {m.meta.latency != null ? <span>{t('chat.latency')}: {m.meta.latency}ms</span> : null}
            {m.meta.provider ? <span> provider: {m.meta.provider}</span> : null}
            {Array.isArray(m.meta.seeds) ? <span> seeds: {m.meta.seeds.length}</span> : null}
            {m.meta.imageContext ? <span> image: {String(m.meta.imageContext).slice(0, 48)}</span> : null}
            {m.role === 'assistant' ? <CopyButton text={m.text} labels={{ copy: t('common.copy'), copied: t('common.copied') }} /> : null}
            {canRetry ? (
              <button type="button" className="btn btn-ghost btn-xs" onClick={() => onRetry(m.meta.retryText)}>
                {t('chat.retry')}
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
});

function useHint(sessionId, lastAssistantText) {
  const [hint, setHint] = useState(null);
  useEffect(() => {
    setHint(null);
    if (!sessionId || !lastAssistantText) return undefined;
    let cancelled = false;
    let retryTimer = null;
    const run = async () => {
      try {
        const out = await fetchHint({ sessionId, text: lastAssistantText });
        if (cancelled) return;
        setHint(out);
        if (!out?.contextHint && !retryTimer) {
          retryTimer = setTimeout(() => {
            retryTimer = null;
            run();
          }, 4000);
        }
      } catch (_e) {
        /* advisory only */
      }
    };
    run();
    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [sessionId, lastAssistantText]);
  return hint;
}

/* The isolated/dev server has no summarisation model, so /context/hint falls
   back to a bracketed keyword transcript.  Strip that envelope for display so
   the strip still reads as a sentence; the production model response passes
   through unchanged. */
function cleanHint(text) {
  const s = String(text || '').trim();
  if (!s) return '';
  return s
    .replace(/^\[conversation history:\s*/i, '')
    .replace(/\]\s*$/, '')
    .replace(/\s+/g, ' ')
    .slice(0, 180);
}

function ChatStats({ turns, providerCount }) {
  const live = useLive();
  const { t } = useI18n();
  const p95 = live.chat?.p95;
  return (
    <div className="chat-stats muted small">
      <span>{t('chat.stats', { n: turns })}</span>
      <span>core={providerCount}</span>
      <span>
        {t('chat.p95')} {p95 == null ? '—' : `${Math.round(p95)}ms`}
      </span>
      {live.hintCache ? <span>hint {live.hintCache.hits}/{live.hintCache.misses}</span> : null}
    </div>
  );
}

export default function ChatView({
  session,
  busy,
  pendingSince,
  error,
  onSend,
  onRevealed,
  onRetry,
  onError,
  inputRef,
  providerCount,
  onOpenShortcuts,
  onOpenMission
}) {
  const { t } = useI18n();
  const live = useLive();
  const online = useOnline();
  const [draft, setDraft] = useState('');
  const [imagePayload, setImagePayload] = useState(null);
  const [showImage, setShowImage] = useState(false);
  const [listening, setListening] = useState(false);
  const [recording, setRecording] = useState(false);
  const [speechBusy, setSpeechBusy] = useState(false);
  const [speechInfo, setSpeechInfo] = useState(null);
  const [ttsEnabled, setTtsEnabled] = useState(true);
  const [voiceReady, setVoiceReady] = useState(false);
  const recognitionRef = useRef(null);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const scrollRef = useRef(null);
  const spokenRef = useRef(null);
  const messages = session?.messages || [];
  const lastMessage = messages[messages.length - 1] || null;
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant');
  const hint = useHint(session?.id, lastAssistant?.text);
  const hintText = cleanHint(hint?.contextHint);

  useEffect(() => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setVoiceReady(false);
      return;
    }
    const rec = new SR();
    rec.lang = 'zh-CN';
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (event) => {
      let transcript = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) transcript += event.results[i][0].transcript;
      setDraft(transcript.trim());
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
    setVoiceReady(true);
    return () => {
      try {
        rec.abort();
      } catch (_e) {
        /* ignore */
      }
    };
  }, []);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages.length, busy]);

  // Read the newest assistant reply once (never on re-render or page switch).
  useEffect(() => {
    if (!ttsEnabled || !lastAssistant || !window.speechSynthesis) return;
    if (spokenRef.current === lastAssistant.id) return;
    spokenRef.current = lastAssistant.id;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(lastAssistant.text);
      utter.lang = 'zh-CN';
      window.speechSynthesis.speak(utter);
    } catch (_e) {
      /* ignore */
    }
  }, [lastAssistant, ttsEnabled]);

  const toggleVoice = useCallback(() => {
    if (!voiceReady || !recognitionRef.current) return;
    if (listening) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    try {
      setListening(true);
      recognitionRef.current.start();
    } catch (_e) {
      setListening(false);
    }
  }, [voiceReady, listening]);

  const toggleRecord = useCallback(async () => {
    if (recording) {
      recorderRef.current?.stop();
      setRecording(false);
      return;
    }
    setSpeechBusy(true);
    setSpeechInfo(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        setSpeechBusy(true);
        try {
          const wav = await convertToWavBase64(new Blob(chunksRef.current, { type: 'audio/webm' }));
          const res = await api.speechIngest(wav, session?.id || 'chat', 'auto');
          const speech = res?.speech || {};
          setSpeechInfo(speech);
          if (speech?.text) setDraft((prev) => (prev ? `${prev}\n${speech.text}` : speech.text));
        } catch (err) {
          onError?.(err.message || 'speech analyze failed');
        } finally {
          setSpeechBusy(false);
          stream.getTracks().forEach((tr) => tr.stop());
        }
      };
      recorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch (err) {
      onError?.(err.message || 'record failed');
      setSpeechBusy(false);
    }
  }, [recording, session, onError]);

  const submit = useCallback(
    (textOverride) => {
      const text = (textOverride != null ? textOverride : draft).trim();
      if (!text || busy) return;
      onSend(text, imagePayload);
      setDraft('');
      setImagePayload(null);
      setShowImage(false);
      setSpeechInfo(null);
      if (inputRef?.current) inputRef.current.focus();
    },
    [draft, busy, imagePayload, onSend, inputRef]
  );

  const suggestions = [
    { key: 'chat.s1', text: t('chat.s1') },
    { key: 'chat.s2', text: t('chat.s2') },
    { key: 'chat.s3', text: t('chat.s3') }
  ];

  const backendDown = !online || (live.panelError && !live.system);

  return (
    <section className="chat" aria-label={t('nav.chat')}>
      <OfflineBanner
        online={online}
        backendDown={!!backendDown}
        text={t('net.offlineBanner')}
        backendText={t('net.backendDown')}
      />

      <div className="chat-scroll" ref={scrollRef} role="log" aria-label={t('a11y.chatlog')} aria-live="polite">
        {messages.length === 0 ? (
          <div className="chat-intro">
            <EmptyState
              title={t('chat.newChatTitle')}
              body={t('chat.newChatBody')}
              action={
                <div className="suggestion-grid">
                  <div className="suggestion-title">{t('chat.suggestions')}</div>
                  {suggestions.map((s) => (
                    <button
                      key={s.key}
                      type="button"
                      className="suggestion"
                      onClick={() => {
                        setDraft(s.text);
                        inputRef?.current?.focus();
                      }}
                    >
                      {s.text}
                    </button>
                  ))}
                </div>
              }
            />
          </div>
        ) : (
          messages.map((m) => (
            <ChatMessage
              key={m.id}
              message={m}
              reveal={m.meta?.reveal}
              onRevealed={onRevealed}
              onRetry={(text) => {
                setDraft(text);
                inputRef?.current?.focus();
              }}
            />
          ))
        )}
        {busy ? <TypingIndicator startedAt={pendingSince} /> : null}
      </div>

      {hintText ? (
        <div className="hint-bar" title={t('chat.hintUse')}>
          <span className="hint-label">{t('chat.hintTitle')}</span>
          <button
            type="button"
            className="hint-text hint-btn"
            onClick={() => {
              setDraft((prev) => (prev ? `${prev} ${hintText}` : hintText));
              inputRef?.current?.focus();
            }}
          >
            {hintText}
          </button>
          <Pill tone={hint.cached ? '' : 'ok'}>
            {hint.cached ? t('common.cached') : t('common.live')}
            {hint.cacheAgeMs > 1000 ? ` ${Math.round(hint.cacheAgeMs / 1000)}s` : ''}
          </Pill>
        </div>
      ) : null}

      {lastMessage ? (
        <div className="chat-foot">
          <ChatStats turns={messages.length} providerCount={providerCount} />
          {error ? (
            <ErrorBanner onRetry={onRetry} retryLabel={t('common.retry')}>
              {error}
            </ErrorBanner>
          ) : null}
        </div>
      ) : error ? (
        <ErrorBanner onRetry={onRetry} retryLabel={t('common.retry')}>
          {error}
        </ErrorBanner>
      ) : null}

      {showImage ? <ImagePanel onAttach={setImagePayload} onError={onError} /> : null}

      {speechInfo?.ok ? (
        <div className="speech-attach">
          <div className="speech-title">{t('chat.record')}</div>
          <div className="speech-text">{speechInfo.text || '—'}</div>
        </div>
      ) : null}

      <div className="composer">
        <div className="composer-panel">
          <div className="composer-tools">
            <button type="button" className={`btn btn-ghost btn-xs ${listening ? 'active' : ''}`} disabled={!voiceReady} onClick={toggleVoice}>
              {listening ? t('chat.stopVoice') : t('chat.voice')}
            </button>
            <button type="button" className={`btn btn-ghost btn-xs ${recording ? 'active' : ''}`} onClick={toggleRecord} disabled={speechBusy}>
              {recording ? t('chat.stopRecord') : speechBusy ? t('chat.recordingBusy') : t('chat.record')}
            </button>
            <button type="button" className="btn btn-ghost btn-xs" onClick={() => setTtsEnabled((v) => !v)} aria-pressed={ttsEnabled}>
              {ttsEnabled ? t('chat.ttsOn') : t('chat.ttsOff')}
            </button>
            <button
              type="button"
              className={`btn btn-ghost btn-xs ${showImage ? 'active' : ''}`}
              onClick={() => setShowImage((v) => !v)}
              aria-expanded={showImage}
            >
              {t('chat.addImage')}
            </button>
            {imagePayload ? <Chip tone="ok">{t('chat.imageAttached')}</Chip> : null}
            <span className="composer-spacer" />
            <button type="button" className="btn btn-ghost btn-xs" onClick={onOpenShortcuts} title={t('common.shortcuts')}>
              <Kbd>?</Kbd>
            </button>
          </div>
          <div className="composer-row">
            <label className="visually-hidden" htmlFor="composer-input">
              {t('chat.placeholder')}
            </label>
            <textarea
              id="composer-input"
              ref={inputRef}
              className="composer-input"
              value={draft}
              rows={1}
              placeholder={busy ? t('chat.sending') : t('chat.placeholder')}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                } else if (e.key === 'Escape') {
                  setDraft('');
                }
              }}
            />
            <button type="button" className="btn" disabled={busy || !draft.trim()} onClick={() => submit()}>
              {busy ? t('chat.sending') : t('chat.send')}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
