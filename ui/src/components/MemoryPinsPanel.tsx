import { useEffect, useState } from 'react';
import { Loader2, Pin, X } from 'lucide-react';
import api, { type MemoryPin, type Session } from '../lib/api';

export default function MemoryPinsPanel({ sessions, claimId, canPin = true, onSelectClaim }: {
  sessions: Session[];
  claimId?: string;
  canPin?: boolean;
  onSelectClaim?: (id: string) => void;
}) {
  const [pins, setPins] = useState<MemoryPin[]>([]);
  const [scope, setScope] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api.get<MemoryPin[]>('/memory/pins', { signal: controller.signal }).then(response => {
      if (!controller.signal.aborted) { setPins(response.data); setLoading(false); setError(''); }
    }).catch(() => {
      if (!controller.signal.aborted) { setError('Could not load pinned memories.'); setLoading(false); }
    });
    return () => controller.abort();
  }, [reload]);

  async function change(pinId?: string) {
    setBusy(true); setError('');
    try {
      if (pinId) await api.delete(`/memory/pins/${encodeURIComponent(pinId)}`);
      else await api.post('/memory/pins', { claim_id: claimId, session_id: scope || null });
      setReload(value => value + 1);
    } catch (caught) {
      const detail = (caught as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not update pins. You can retry safely.');
    } finally { setBusy(false); }
  }

  const shown = claimId ? pins.filter(pin => pin.claim_id === claimId || pin.current_claims.some(claim => claim.claim_id === claimId)) : pins;
  const alreadyPinned = shown.some(pin => pin.session_id === (scope || null));
  return <section className="space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4" aria-label="Pinned memories">
    <h2 className="flex items-center gap-2 text-sm font-bold"><Pin size={15} /> Pinned memories</h2>
    <p className="text-xs text-slate-500">Pinned statements are included when a conversation starts or resumes. Choose up to eight for all chats and eight for each session. Corrections follow through; withdrawn statements stop being included.</p>
    {!claimId && <p className="text-xs text-slate-500">Open a statement under Claims to pin it.</p>}
    {loading && <p className="flex items-center gap-2 text-xs text-slate-500"><Loader2 size={14} className="animate-spin" /> Loading pins…</p>}
    {claimId && canPin && <div className="flex flex-wrap items-center gap-2">
      <label htmlFor={`pin-scope-${claimId}`} className="text-xs font-semibold">Include in</label>
      <select id={`pin-scope-${claimId}`} value={scope} disabled={busy || loading} onChange={event => setScope(event.target.value)}
        className="max-w-full rounded-lg border border-slate-200 bg-white p-2 text-xs">
        <option value="">All chats</option>
        {sessions.map(session => <option key={session.id} value={session.id}>{session.query}</option>)}
      </select>
      <button type="button" disabled={busy || loading || alreadyPinned} onClick={() => void change()}
        className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">
        {busy ? 'Updating…' : alreadyPinned ? 'Pinned here' : 'Pin memory'}
      </button>
    </div>}
    {!loading && shown.length === 0 && <p className="text-xs text-slate-500">No pinned memories{claimId ? ' for this statement' : ''}.</p>}
    <div className="space-y-2">{shown.map(pin => <div key={pin.pin_id} className="flex items-start gap-3 rounded-lg border border-slate-200 bg-white p-3">
      <div className="min-w-0 flex-1">
        <div className="text-xs font-semibold text-indigo-700">{pin.session_id === null ? 'All chats' : sessions.find(session => session.id === pin.session_id)?.query ?? pin.session_id}</div>
        {pin.current_claims.map(claim => <p key={claim.claim_id} className="mt-1 text-sm text-slate-700">
          {onSelectClaim ? <button type="button" onClick={() => onSelectClaim(claim.claim_id)} className="text-left hover:underline">{claim.text}</button> : claim.text}
        </p>)}
        {pin.current_claims.length === 0 && <p className="mt-1 text-xs text-amber-700">No active memory remains. This pin is not included in context.</p>}
      </div>
      <button type="button" disabled={busy} onClick={() => void change(pin.pin_id)} aria-label={`Unpin ${pin.current_claims[0]?.text ?? pin.claim_id}`}
        className="shrink-0 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-rose-700 disabled:opacity-50"><X size={16} /></button>
    </div>)}</div>
    {error && <div role="alert" className="text-sm text-rose-700">{error} <button type="button" onClick={() => setReload(value => value + 1)} className="underline">Reload pins</button></div>}
  </section>;
}
