import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import api, { type Message } from '../lib/api';
import { ChatMessageItem } from './Chat';

type Schedule = { kind: 'once' | 'weekly'; timezone: string; at: string | null; weekdays: number[]; hour: number; minute: number };
type Routine = { id: string; name: string; instruction: string; schedule: Schedule; sources: ('gmail' | 'calendar')[]; enabled: boolean; next_at?: string; last_run_id?: string };
type Run = { id: string; status: string; trigger: string; routine_id?: string; routine_name?: string; created_at: string; error?: string; capture_status?: string };
type MycoMessage = Message & { run_id?: string; trigger?: string; routine_name?: string };
type State = { conversation: { transcript: MycoMessage[] }; routines: Routine[]; runs: Run[]; google: { configured: boolean; connected: boolean; account?: string; calendars: string[] } };
type Calendar = { id: string; summary: string; primary?: boolean };
const dailyInstruction = 'Review my upcoming calendar events, recent email, and ongoing projects and discussions. Revise the previous brief using new evidence. Give me a concise daily brief and a suggested list of priorities, with source links. Distinguish suggestions from commitments and explain material gaps in coverage.';
const button = 'rounded-lg border border-slate-600 px-3 py-1.5 text-sm hover:bg-slate-700 disabled:opacity-40';
const inputStyle = 'w-full rounded-lg border border-slate-600 bg-slate-900 p-2 text-sm';

function errorText(error: unknown) {
  const value = error as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = value.response?.data?.detail;
  return typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : value.message || 'Request failed';
}

function RoutineEditor({ routine, preset, onSave, onClose }: {
  routine?: Routine; preset: boolean; onSave: (data: Omit<Routine, 'id'>) => Promise<void>; onClose: () => void;
}) {
  const [name, setName] = useState(routine?.name ?? (preset ? 'Daily brief' : ''));
  const [instruction, setInstruction] = useState(routine?.instruction ?? (preset ? dailyInstruction : ''));
  const [kind, setKind] = useState<'once' | 'weekly'>(routine?.schedule.kind ?? 'weekly');
  const [timezone, setTimezone] = useState(routine?.schedule.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);
  const [clock, setClock] = useState(routine ? `${String(routine.schedule.hour).padStart(2, '0')}:${String(routine.schedule.minute).padStart(2, '0')}` : '');
  const [at, setAt] = useState(routine?.schedule.at ?? '');
  const [days, setDays] = useState(routine?.schedule.weekdays ?? [0, 1, 2, 3, 4]);
  const [sources, setSources] = useState<Routine['sources']>(routine?.sources ?? (preset ? ['gmail', 'calendar'] : []));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const [hour, minute] = (clock || '08:00').split(':').map(Number);
      await onSave({ name, instruction, sources, enabled: routine?.enabled ?? true,
        schedule: { kind, timezone, at: kind === 'once' ? at : null, weekdays: kind === 'weekly' ? days : [], hour, minute } });
      onClose();
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  };
  return <form onSubmit={submit} className="space-y-3 rounded-xl border border-slate-600 bg-slate-800 p-4">
    <h3 className="font-semibold">{routine ? 'Edit routine' : preset ? 'Set up a daily brief' : 'New routine'}</h3>
    <label className="block text-sm">Name<input required maxLength={120} className={inputStyle} value={name} onChange={e => setName(e.target.value)} /></label>
    <label className="block text-sm">Instruction<textarea required maxLength={8000} rows={4} className={inputStyle} value={instruction} onChange={e => setInstruction(e.target.value)} /></label>
    <fieldset className="space-y-1 text-sm"><legend>Refresh before each run</legend>{(['gmail', 'calendar'] as const).map(source => <label key={source} className="mr-3 inline-flex items-center gap-1"><input type="checkbox" checked={sources.includes(source)} onChange={e => setSources(e.target.checked ? [...sources, source] : sources.filter(item => item !== source))} />{source === 'gmail' ? 'Gmail' : 'Google Calendar'}</label>)}</fieldset>
    <label className="block text-sm">Repeat<select className={inputStyle} value={kind} onChange={e => setKind(e.target.value as 'once' | 'weekly')}><option value="weekly">Selected weekdays</option><option value="once">Once</option></select></label>
    <label className="block text-sm">Timezone<input required className={inputStyle} value={timezone} onChange={e => setTimezone(e.target.value)} /></label>
    {kind === 'weekly' ? <>
      <label className="block text-sm">Time<input required type="time" className={inputStyle} value={clock} onChange={e => setClock(e.target.value)} /></label>
      <div className="flex flex-wrap gap-2">{['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((label, day) => <label key={day} className="text-xs"><input type="checkbox" checked={days.includes(day)} onChange={e => setDays(e.target.checked ? [...days, day] : days.filter(d => d !== day))} /> {label}</label>)}</div>
    </> : <label className="block text-sm">Timestamp with UTC offset<input required className={inputStyle} placeholder="2026-12-04T08:00:00-08:00" value={at} onChange={e => setAt(e.target.value)} /></label>}
    {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
    <div className="flex gap-2"><button disabled={busy || (kind === 'weekly' && !days.length)} className={button}>Save routine</button><button type="button" onClick={onClose} className={button}>Cancel</button></div>
  </form>;
}

export default function Myco() {
  const [state, setState] = useState<State | null>(null);
  const [draft, setDraft] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [settings, setSettings] = useState(false);
  const [editing, setEditing] = useState<{ routine?: Routine; preset: boolean } | null>(null);
  const [calendars, setCalendars] = useState<Calendar[]>([]);
  const [calendarPage, setCalendarPage] = useState<string | null>(null);
  const mounted = useRef(false);
  const fetching = useRef(false);
  const scroll = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const refresh = useCallback(() => {
    if (fetching.current) return;
    fetching.current = true;
    return api.get<State>('/myco/state')
      .then(response => { if (mounted.current) setState(response.data); })
      .catch(err => { if (mounted.current) setError(errorText(err)); })
      .finally(() => { fetching.current = false; });
  }, []);
  useEffect(() => {
    mounted.current = true;
    void refresh();
    const poll = () => { if (!document.hidden) void refresh(); };
    const interval = window.setInterval(poll, 5000);
    window.addEventListener('focus', poll);
    document.addEventListener('visibilitychange', poll);
    return () => { mounted.current = false; window.clearInterval(interval); window.removeEventListener('focus', poll); document.removeEventListener('visibilitychange', poll); };
  }, [refresh]);
  const messageCount = state?.conversation.transcript.length ?? 0;
  useEffect(() => {
    if (follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [messageCount]);
  const action = async (operation: () => Promise<unknown>) => {
    setBusy(true); setError('');
    try { await operation(); await refresh(); } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  };
  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (!draft.trim()) return;
    const sent = draft;
    await action(async () => {
      await api.post('/myco/messages', { message: sent });
      setDraft(current => current === sent ? '' : current);
      follow.current = true;
    });
  };
  const loadCalendars = async (page?: string | null) => {
    const response = await api.get('/myco/google/calendars', { params: { page_token: page || undefined } });
    setCalendars(current => page ? [...current, ...response.data.items] : response.data.items);
    setCalendarPage(response.data.next_page_token);
  };
  const running = state?.runs.filter(r => ['running', 'queued'].includes(r.status)) ?? [];
  return <section className="flex h-full min-h-0 flex-col">
    <header className="flex items-center justify-between border-b border-slate-700 px-5 py-4">
      <div><h1 className="text-xl font-semibold">Myco</h1><p className="text-xs text-slate-400">Your ongoing conversation and routines</p></div>
      <button className={button} onClick={() => setSettings(v => !v)}>{settings ? 'Close settings' : 'Routines & Google'}</button>
    </header>
    {error && <div role="alert" className="flex items-center justify-between bg-rose-950 p-3 text-sm text-rose-200"><span>{error}</span><button onClick={() => { setError(''); void refresh(); }}>Dismiss</button></div>}
    <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div ref={scroll} onScroll={() => { const el = scroll.current; if (el) follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 100; }} className="flex-1 space-y-5 overflow-y-auto p-5">
          {!state && <p className="text-slate-400">Loading Myco…</p>}
          {state && !messageCount && <div className="mx-auto max-w-lg py-12 text-slate-300"><p>Talk with Myco here. Your scheduled briefs will arrive in this same conversation.</p><p className="mt-3 text-sm text-slate-400">Connect Google and set up a daily brief in Routines & Google, or ask Myco to schedule one.</p></div>}
          {state?.conversation.transcript.map((message, index) => <div key={`${message.run_id ?? index}:${message.role}`}>
            {message.trigger && message.trigger !== 'interactive' && <p className="mb-2 text-xs text-emerald-300">{message.routine_name} · {new Date(message.timestamp).toLocaleString()}</p>}
            <ChatMessageItem m={message} />
          </div>)}
          {running.length > 0 && <p role="status" className="text-sm text-emerald-300">{running.some(r => r.status === 'running') ? 'Myco is working' : 'Waiting to run'} · {running.length} active or queued</p>}
          {state?.runs.filter(r => ['failed', 'interrupted'].includes(r.status)).slice(0, 3).map(run => <div key={run.id} className="rounded-lg border border-rose-900 p-3 text-sm text-rose-200"><p>{run.routine_name || 'Myco response'}: {run.error}</p>{run.routine_id && state.routines.some(r => r.id === run.routine_id) && <button disabled={busy} className={button} onClick={() => void action(() => api.post(`/myco/routines/${run.routine_id}/run`))}>Run again</button>}</div>)}
        </div>
        <form onSubmit={send} className="flex items-end gap-3 border-t border-slate-700 p-4">
          <label className="sr-only" htmlFor="myco-message">Message Myco</label>
          <textarea id="myco-message" rows={2} maxLength={16000} placeholder="Message Myco…" className={inputStyle} value={draft} onChange={e => setDraft(e.target.value)} />
          <button className={button} disabled={busy || !state || !draft.trim()}>Send</button>
        </form>
      </div>
      {settings && <aside className="max-h-[60vh] space-y-5 overflow-y-auto border-t border-slate-700 bg-slate-900/80 p-4 lg:max-h-none lg:w-96 lg:border-l lg:border-t-0">
        <section className="space-y-3"><h2 className="font-semibold">Google</h2>
          <p className="text-sm text-slate-400">Read-only Gmail and Calendar. Consulted evidence is saved for your next manual memory build.</p>
          <p className="text-sm">{state?.google.connected ? state.google.account : 'Not connected'}</p>
          {!state?.google.configured && <p className="text-sm text-amber-200">Configure your Google Desktop OAuth client on this machine using the setup guide.</p>}
          <div className="flex flex-wrap gap-2"><button disabled={busy || !state?.google.configured} className={button} onClick={() => {
            const tab = window.open('about:blank', '_blank');
            if (tab) tab.opener = null;
            void action(async () => { try { const response = await api.post('/myco/google/connect'); if (tab) tab.location.href = response.data.url; else window.location.assign(response.data.url); } catch (err) { tab?.close(); throw err; } });
          }}>{state?.google.connected ? 'Reconnect Google' : 'Connect Google'}</button>
          {state?.google.connected && <><button disabled={busy} className={button} onClick={() => void action(async () => { const result = await api.post('/myco/google/disconnect'); if (result.data.warning) setError(result.data.warning); setCalendars([]); })}>Disconnect</button><button disabled={busy} className={button} onClick={() => void action(() => loadCalendars())}>Choose calendars</button></>}</div>
          {calendars.map(calendar => <label key={calendar.id} className="flex gap-2 text-sm"><input type="checkbox" disabled={busy} checked={Boolean(state?.google.calendars.includes(calendar.id) || (state?.google.calendars.includes('primary') && calendar.primary))} onChange={e => {
            const primaryId = calendars.find(item => item.primary)?.id ?? 'primary';
            const selected = (state?.google.calendars ?? []).map(id => id === 'primary' ? primaryId : id);
            const next = e.target.checked ? [...selected, calendar.id] : selected.filter(id => id !== calendar.id);
            if (!next.length) { setError('Keep at least one calendar selected.'); return; }
            void action(() => api.put('/myco/google/calendars', { calendars: next }));
          }} />{calendar.summary}</label>)}
          {calendarPage && <button className={button} onClick={() => void action(() => loadCalendars(calendarPage))}>More calendars</button>}
        </section>
        <section className="space-y-3"><h2 className="font-semibold">Routines</h2><p className="text-xs text-slate-400">Runs while the local backend is on. Results appear here in Myco.</p>
          <div className="flex gap-2"><button className={button} onClick={() => setEditing({ preset: true })}>Daily brief</button><button className={button} onClick={() => setEditing({ preset: false })}>New routine</button></div>
          {editing && <RoutineEditor key={editing.routine?.id ?? String(editing.preset)} {...editing} onClose={() => setEditing(null)} onSave={async data => { if (editing.routine) await api.put(`/myco/routines/${editing.routine.id}`, data); else await api.post('/myco/routines', data); await refresh(); }} />}
          {state?.routines.map(routine => {
            const last = state.runs.find(r => r.routine_id === routine.id);
            return <article key={routine.id} className="space-y-2 rounded-xl border border-slate-700 p-3"><h3 className="font-semibold">{routine.name}</h3><p className="whitespace-pre-wrap text-xs text-slate-300">{routine.instruction}</p><p className="text-xs text-slate-400">{routine.enabled ? routine.next_at ? `Next: ${new Date(routine.next_at).toLocaleString(undefined, { timeZone: routine.schedule.timezone })} (${routine.schedule.timezone})` : 'No future occurrence' : 'Paused'}</p>{last && <p className="text-xs text-slate-400">Last run: {last.status}</p>}
              <div className="flex flex-wrap gap-2"><button disabled={busy} className={button} onClick={() => void action(() => api.post(`/myco/routines/${routine.id}/run`))}>Run now</button><button disabled={busy} className={button} onClick={() => void action(() => api.patch(`/myco/routines/${routine.id}`, { enabled: !routine.enabled }))}>{routine.enabled ? 'Pause' : 'Resume'}</button><button className={button} onClick={() => setEditing({ routine, preset: false })}>Edit</button><button disabled={busy} className={button} onClick={() => void action(() => api.delete(`/myco/routines/${routine.id}`))}>Delete</button></div>
            </article>;
          })}
        </section>
        <details><summary className="cursor-pointer text-sm">Recent runs</summary><ul className="mt-2 space-y-2 text-xs text-slate-400">{state?.runs.map(run => <li key={run.id}>{new Date(run.created_at).toLocaleString()} · {run.routine_name || 'Conversation'} · {run.status}{run.capture_status === 'pending' ? ' · memory capture pending' : ''}</li>)}</ul></details>
      </aside>}
    </div>
  </section>;
}
