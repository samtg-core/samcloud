'use client';

import { useEffect, useRef, useState } from 'react';

type Listener = { readonly active: boolean; start(): void; stop(): void; cancel(): void };
type Recorder = {
  voiceMode(o: { server: boolean }): 'record' | 'browser' | 'keyboard';
  listener(
    mode: string,
    hooks: { onText(text: string, final: boolean): void; onState(state: string, message?: string): void },
    options?: { url?: string },
  ): Listener;
};

/**
 * Speak instead of typing (#1507): tap, talk, tap, and the words land in the
 * composer. They are never sent from here, because a misheard @mention would
 * wake the wrong seat. Draws nothing when the plane has no speech service.
 */
export function MicButton({ onText }: { onText: (text: string) => void }) {
  const [ready, setReady] = useState(false);
  const [state, setState] = useState<'idle' | 'listening' | 'working'>('idle');
  const [message, setMessage] = useState('');
  const [seconds, setSeconds] = useState(0);
  const ear = useRef<Listener | null>(null);
  const deliver = useRef(onText);
  useEffect(() => { deliver.current = onText; }, [onText]);

  useEffect(() => {
    let gone = false;
    (async () => {
      const res = await fetch('/api/voice');
      if (!res.ok || !(await res.json()).enabled) return;
      const src = '/api/voice/recorder.js';
      const mod = (await import(/* webpackIgnore: true */ /* turbopackIgnore: true */ src)) as Recorder;
      if (gone) return;
      const listen = (mode: string) => {
        ear.current = mode === 'keyboard' ? null : mod.listener(mode, {
          onText: (text, final) => { if (final && text && !gone) deliver.current(text); },
          onState: (next, msg) => {
            if (gone) return;
            if (next === 'browser' || next === 'keyboard') listen(next);
            setState(next === 'listening' || next === 'working' ? next : 'idle');
            setMessage(next === 'keyboard' ? `${msg ? `${msg} ` : ''}Use your keyboard's mic instead.` : msg || '');
          },
        });
      };
      listen(mod.voiceMode({ server: true }));
      setReady(true);
    })().catch(() => { /* no mic; typing is unaffected */ });
    return () => { gone = true; ear.current?.cancel(); };
  }, []);

  useEffect(() => {
    if (state !== 'listening') return;
    const from = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - from) / 1000)), 500);
    return () => { clearInterval(timer); setSeconds(0); };
  }, [state]);

  if (!ready) return null;
  const listening = state === 'listening';

  return (
    <span className="mx-2 inline-flex items-center gap-2">
      <button
        type="button"
        aria-pressed={listening}
        disabled={state === 'working'}
        onClick={() => {
          setMessage('');
          if (!ear.current) { setMessage("Use your keyboard's mic instead."); return; }
          if (ear.current.active) ear.current.stop(); else ear.current.start();
        }}
        className={`text-xs px-2 py-1 rounded border disabled:opacity-50 ${listening
          ? 'border-red-500 text-red-300 animate-pulse'
          : 'border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-zinc-200'}`}
      >
        {listening
          ? `Stop ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
          : state === 'working' ? 'Turning that into words…' : 'Speak'}
      </button>
      <span role="status" className="text-xs text-amber-400">{message}</span>
    </span>
  );
}
