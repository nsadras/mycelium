import { useEffect, useRef, useState } from 'react';
import { Copy, Loader2 } from 'lucide-react';
import api, { type Session } from '../lib/api';

export default function AgentContextPanel({ onClose, sessions = [] }: { onClose: () => void; sessions?: Session[] }) {
  const [query, setQuery] = useState('');
  const [budget, setBudget] = useState(6000);
  const [session, setSession] = useState('');
  const [context, setContext] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copyStatus, setCopyStatus] = useState('');
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function preview(event: React.FormEvent) {
    event.preventDefault();
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setError(''); setContext(''); setCopyStatus('');
    try {
      const response = await api.post<{ rendered_context: string }>('/memory/context',
        { query, budget_tokens: budget, session_id: session || null }, { signal: controller.signal });
      if (!controller.signal.aborted) setContext(response.data.rendered_context);
    } catch (caught) {
      if (controller.signal.aborted) return;
      const detail = (caught as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not prepare memory context. Please retry.');
    } finally { if (!controller.signal.aborted) setBusy(false); }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(context); setCopyStatus('Copied'); }
    catch { setCopyStatus('Select and copy the context below.'); }
  }

  return <section className="space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4" aria-label="Agent context">
    <h2 className="text-sm font-bold">Restore agent context</h2>
    <p className="text-xs text-slate-500">Preview and copy cited memory for a new or resumed conversation. Describe the task to retrieve relevant evidence, or leave it blank for startup context.</p>
    <form onSubmit={preview} className="space-y-3">
      <label htmlFor="context-query" className="block text-xs font-semibold">Task or question (optional)</label>
      <textarea id="context-query" value={query} disabled={busy} maxLength={16000} rows={2}
        onChange={event => { setQuery(event.target.value); setContext(''); }}
        className="w-full rounded-lg border border-slate-200 bg-white p-3 text-sm outline-none focus:ring-2 focus:ring-indigo-500" />
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor="context-session" className="text-xs font-semibold">Pins for</label>
        <select id="context-session" value={session} disabled={busy} onChange={event => { setSession(event.target.value); setContext(''); }}
          className="max-w-full rounded-lg border border-slate-200 bg-white p-2 text-xs">
          <option value="">All chats</option>
          {sessions.map(item => <option key={item.id} value={item.id}>{item.query} + all chats</option>)}
        </select>
        <label htmlFor="context-budget" className="text-xs font-semibold">Context budget</label>
        <input id="context-budget" type="number" min={256} max={32768} required value={budget} disabled={busy}
          onChange={event => { setBudget(Number(event.target.value)); setContext(''); }}
          className="w-28 rounded-lg border border-slate-200 bg-white p-2 text-sm" />
        <span className="text-xs text-slate-500">tokens</span>
        <button type="submit" disabled={busy} className="flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
          {busy && <Loader2 size={14} className="animate-spin" />}{busy ? 'Retrieving…' : 'Preview context'}
        </button>
        <button type="button" onClick={onClose} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold">Close</button>
      </div>
    </form>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {context && <div className="space-y-2">
      <div className="flex items-center gap-3">
        <button type="button" onClick={() => void copy()} className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold"><Copy size={14} /> Copy context</button>
        <span role="status" className="text-xs text-slate-500">{copyStatus}</span>
      </div>
      <textarea aria-label="Prepared memory context" readOnly value={context} rows={12}
        className="w-full rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs" />
    </div>}
    <p className="text-xs text-slate-500">From a terminal connected to the running app: <code>mycelium prime "your task"</code>. Use <code>--json</code> for structured evidence.</p>
  </section>;
}
