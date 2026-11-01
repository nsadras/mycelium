import { useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import api, { type EntityRecord } from '../lib/api';

export default function RememberMemoryForm({ entities, onSaved, onCancel }: {
  entities: EntityRecord[];
  onSaved: (claimId: string) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useState('');
  const [subject, setSubject] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const requestKey = useRef<string | null>(null);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !text.trim()) return;
    setBusy(true); setError('');
    requestKey.current ??= Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16)).join('-');
    try {
      const response = await api.post<{ claim_id: string }>('/memory/remember', {
        text, subject_entity_id: subject || null, idempotency_key: requestKey.current,
      });
      onSaved(response.data.claim_id);
    } catch (caught) {
      const detail = (caught as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not save this memory. You can retry safely.');
    } finally { setBusy(false); }
  }

  return <form onSubmit={save} className="space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4">
    <label htmlFor="remember-text" className="block text-sm font-bold">Remember this</label>
    <p className="text-xs text-slate-500">Save a statement in your own words. It is available to memory search immediately; Build Memory organizes it into the wiki.</p>
    <textarea id="remember-text" autoFocus rows={4} maxLength={1600} required disabled={busy} value={text}
      onChange={event => { setText(event.target.value); requestKey.current = null; }}
      className="w-full rounded-lg border border-slate-200 bg-white p-3 text-sm outline-none focus:ring-2 focus:ring-indigo-500" />
    <div className="flex flex-wrap items-center gap-3">
      <label className="text-xs font-semibold" htmlFor="remember-subject">About (optional)</label>
      <select id="remember-subject" value={subject} disabled={busy}
        onChange={event => { setSubject(event.target.value); requestKey.current = null; }}
        className="max-w-full rounded-lg border border-slate-200 bg-white p-2 text-sm">
        <option value="">No subject selected</option>
        {entities.filter(entity => entity.status === 'active').map(entity => <option key={entity.entity_id} value={entity.entity_id}>{entity.title}</option>)}
      </select>
      <span className="ml-auto text-xs text-slate-400">{text.length}/1600</span>
    </div>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    <div className="flex gap-2">
      <button type="submit" disabled={busy || !text.trim()} className="flex items-center gap-2 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
        {busy && <Loader2 size={14} className="animate-spin" />}{busy ? 'Saving…' : 'Save memory'}
      </button>
      <button type="button" disabled={busy} onClick={onCancel} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold">Cancel</button>
    </div>
  </form>;
}
