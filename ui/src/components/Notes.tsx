import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { FileText, Mic, Pencil, Play, Square, Trash2, Upload } from 'lucide-react';
import api from '../lib/api';
import { type Note, type NoteSummary, noteStatus, requestError } from '../lib/notes';
import type { NoteCapture } from '../lib/useNoteCapture';

const button = 'inline-flex items-center justify-center gap-2 rounded-lg bg-raised px-3 py-2 text-sm hover:bg-divider disabled:opacity-50';
const primary = 'inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-3 py-2 text-sm font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50';
const input = 'w-full rounded-lg p-3 text-sm';
const time = (seconds: number) => `${Math.floor(seconds / 60)}:${Math.floor(seconds % 60).toString().padStart(2, '0')}`;

function AudioPreview({ file }: { file: File }) {
  const url = useMemo(() => URL.createObjectURL(file), [file]);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  return <audio aria-label="Recording preview" controls src={url} className="w-full" />;
}

function CaptureForm({ capture, onSaved }: { capture: NoteCapture; onSaved: (note: Note) => void }) {
  const locked = capture.busy || capture.recording || capture.starting;
  return <form onSubmit={async e => { e.preventDefault(); const note = await capture.save(); if (note) onSaved(note); }} className="mx-auto w-full max-w-3xl space-y-5 p-4 md:p-8">
    <h2 className="text-lg font-semibold">{capture.mode === 'write' ? 'Write a note' : capture.mode === 'record' ? 'Record a voice note' : 'Upload a note'}</h2>
    <label className="block space-y-2 text-sm"><span>Title <span className="text-slate-400">(optional)</span></span><input className={input} maxLength={500} value={capture.title} disabled={capture.busy} onChange={e => capture.setTitle(e.target.value)} /></label>
    {capture.mode === 'write' ? <label className="block space-y-2 text-sm"><span>Note</span><textarea className={`${input} min-h-64 resize-y leading-relaxed`} placeholder="A thought worth keeping…" value={capture.text} disabled={capture.busy} onChange={e => capture.setText(e.target.value)} /></label> : <>
      {capture.mode === 'record' && <div className="space-y-3">
        <p className="text-sm text-slate-400">Record your thought, stop, then save. Mycelium will transcribe it in the background.</p>
        <div className="flex flex-wrap items-center gap-3">
          {capture.recording || capture.starting ? <button type="button" className={button} onClick={capture.stop}><Square size={16} />{capture.starting ? 'Cancel microphone request' : 'Stop recording'}</button> : <button type="button" className={primary} disabled={capture.busy} onClick={() => void capture.record()}><Mic size={16} />{capture.file ? 'Record again' : 'Start recording'}</button>}
          <span role="status" className="text-sm tabular-nums">{capture.starting ? 'Waiting for microphone permission…' : capture.recording ? `Recording · ${time(capture.seconds)}` : ''}</span>
        </div>
      </div>}
      {capture.file && <div className="space-y-2"><p className="break-all text-sm text-slate-300">{capture.file.name}</p>{capture.file.type.startsWith('audio/') && <AudioPreview file={capture.file} />}</div>}
      <label className="block space-y-2 text-sm"><span>{capture.mode === 'record' ? 'Or upload an audio file' : 'Text, Markdown, or audio file'}</span><input type="file" className={input} disabled={locked} accept={capture.mode === 'record' ? 'audio/*,.webm,.m4a' : 'audio/*,.webm,.m4a,.txt,.md'} onChange={e => capture.setFile(e.target.files?.[0] ?? null)} /></label>
    </>}
    {capture.error && <p role="alert" className="text-sm text-rose-300">{capture.error}</p>}
    <div className="flex flex-wrap gap-2">
      <button className={primary} disabled={locked || (capture.mode === 'write' ? !capture.text.trim() : !capture.file)}>{capture.busy ? 'Saving…' : 'Save note'}</button>
      <button type="button" className={button} disabled={capture.busy} onClick={() => { if (window.confirm('Discard this unsaved note?')) capture.discard(); }}>Discard</button>
    </div>
    <p className="text-xs leading-relaxed text-slate-400">Saved text is queued for the next memory build. After an audio save completes, you can leave while transcription continues.</p>
  </form>;
}

function NoteDetail({ note, onChanged, onDelete }: { note: Note; onChanged: () => void; onDelete: () => void }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [edit, setEdit] = useState<{ revision: number; title: string; text: string; segments: Note['segments'] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [playingTime, setPlayingTime] = useState<number | null>(null);
  const act = async (operation: () => Promise<unknown>) => {
    setBusy(true); setError('');
    try { await operation(); onChanged(); } catch (err) { setError(requestError(err)); } finally { setBusy(false); }
  };
  const save = () => act(async () => {
    if (!edit) return;
    await api.patch(`/engram/notes/${note.id}`, { expected_revision: edit.revision, title: edit.title,
      ...(note.origin ? {} : note.kind === 'text' ? { text: edit.text } : { segments: edit.segments.map(({ id, text }) => ({ id, text })) }) });
    setEdit(null);
  });
  return <div className="mx-auto w-full max-w-4xl space-y-5 p-4 md:p-8">
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><h2 className="break-words text-xl font-semibold">{note.title}</h2><p className="mt-2 text-xs text-slate-400">{new Date(note.created_at).toLocaleString()} · {noteStatus(note)}</p></div>
      <div className="flex flex-wrap gap-2">
        {!edit && <button className={button} disabled={busy || (note.kind === 'audio' && note.status !== 'ready')} onClick={() => setEdit({ revision: note.revision, title: note.title, text: note.text, segments: note.segments.map(s => ({ ...s })) })}><Pencil size={14} />{note.origin ? 'Edit title' : note.kind === 'audio' ? 'Correct transcript' : 'Edit note'}</button>}
        <button className="inline-flex items-center gap-2 rounded-lg bg-rose-700 px-3 py-2 text-sm text-white hover:bg-rose-600 disabled:opacity-50" disabled={busy} onClick={() => {
          if (window.confirm('Delete this note and withdraw its contribution to memory? Memories supported by other sources will remain.')) void act(async () => { await api.delete(`/engram/notes/${note.id}`); onDelete(); });
        }}><Trash2 size={14} />Delete note</button>
      </div>
    </div>
    {note.origin && <p className="text-sm text-slate-400">Saved from <a className="text-accent underline" href={note.origin.url} target="_blank" rel="noreferrer">{note.origin.document_title || note.origin.app}</a>. Content updates come from an explicit update in {note.origin.app}.</p>}
    {note.audio_url && <audio ref={audio} aria-label="Note audio" controls src={note.audio_url} className="w-full" onTimeUpdate={() => setPlayingTime(audio.current?.currentTime ?? null)} onError={() => setError('Audio playback failed. Reload the note to try again.')} />}
    {note.error && <div className="space-y-2"><p role="alert" className="text-sm text-rose-300">{note.error}</p><button className={button} disabled={busy} onClick={() => void act(() => api.post(`/engram/notes/${note.id}/retry`))}>Retry</button></div>}
    {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
    {edit ? <form className="space-y-4" onSubmit={e => { e.preventDefault(); void save(); }}>
      {edit.revision !== note.revision && <p role="status" className="text-sm text-amber-300">This note changed while you were editing. Your draft is preserved; cancel and reopen the editor to use the latest version.</p>}
      <label className="block space-y-2 text-sm"><span>Title</span><input maxLength={500} className={input} value={edit.title} disabled={busy} onChange={e => setEdit({ ...edit, title: e.target.value })} /></label>
      {!note.origin && (note.kind === 'text' ? <label className="block space-y-2 text-sm"><span>Note text</span><textarea className={`${input} min-h-64 leading-relaxed`} value={edit.text} disabled={busy} onChange={e => setEdit({ ...edit, text: e.target.value })} /></label> : edit.segments.map((segment, index) => <label key={segment.id} className="block space-y-2 text-sm"><span>Transcript at {time(segment.start_seconds)}</span><textarea className={`${input} min-h-20 leading-relaxed`} value={segment.text} disabled={busy} onChange={e => setEdit({ ...edit, segments: edit.segments.map((s, i) => i === index ? { ...s, text: e.target.value } : s) })} /></label>))}
      <p className="text-xs text-slate-400">Content corrections replace this note’s earlier evidence and are queued for the next memory build.</p>
      <div className="flex gap-2"><button className={primary} disabled={busy || edit.revision !== note.revision}>Save changes</button><button type="button" className={button} disabled={busy} onClick={() => { setEdit(null); setError(''); }}>Cancel</button></div>
    </form> : note.kind === 'text' ? <div className="whitespace-pre-wrap break-words text-[15px] leading-relaxed">{note.text}</div> : <div className="space-y-4">
      {note.segments.map(segment => <div key={segment.id} className={`flex items-start gap-3 rounded-lg p-2 ${playingTime !== null && playingTime >= segment.start_seconds && playingTime < segment.end_seconds ? 'bg-accent/10' : ''}`}>
        <button className="inline-flex shrink-0 items-center gap-1 pt-1 text-xs tabular-nums text-accent" aria-label={`Play from ${time(segment.start_seconds)}`} onClick={() => { if (audio.current) { audio.current.currentTime = segment.start_seconds; void audio.current.play().catch(() => setError('Tap the audio player to start playback.')); } }}><Play size={12} />{time(segment.start_seconds)}</button>
        <p className="min-w-0 whitespace-pre-wrap break-words text-[15px] leading-relaxed">{segment.text}</p>
      </div>)}
      {!note.segments.length && <p role="status" className="text-sm text-slate-400">{note.status === 'failed' ? 'Your audio is saved. Retry transcription when you are ready.' : 'Your audio is saved. The transcript will appear here when it is ready.'}</p>}
    </div>}
  </div>;
}

export default function Notes({ capture }: { capture: NoteCapture }) {
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Note | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const mounted = useRef(false);
  const sequence = useRef(0);
  const refresh = useCallback(() => {
    const ticket = ++sequence.current;
    return api.get<NoteSummary[]>('/engram/notes').then(response => {
      if (mounted.current && ticket === sequence.current) { setNotes(response.data); setError(''); }
    }).catch(err => { if (mounted.current && ticket === sequence.current) setError(requestError(err)); })
      .finally(() => { if (mounted.current) setLoading(false); });
  }, []);
  useEffect(() => {
    mounted.current = true; void refresh();
    const timer = window.setInterval(() => { if (!document.hidden) void refresh(); }, 3000);
    return () => { mounted.current = false; window.clearInterval(timer); };
  }, [refresh]);
  const summary = notes.find(n => n.id === selected && !n.deleted);
  const revision = summary?.revision;
  const status = summary?.status;
  const memoryStatus = summary?.memory_status;
  const updatedAt = summary?.updated_at;
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    api.get<Note>(`/engram/notes/${selected}`, { signal: controller.signal }).then(response => { if (!controller.signal.aborted) setDetail(response.data); }).catch(err => { if (!controller.signal.aborted) setError(requestError(err)); });
    return () => controller.abort();
  }, [selected, revision, status, memoryStatus, updatedAt]);
  const choose = (mode: NoteCapture['mode']) => { setSelected(null); capture.setMode(mode); };
  const withdrawals = notes.filter(n => n.deleted);
  return <div className="flex min-h-0 flex-1 flex-col md:flex-row">
    <aside aria-label="Notes list" className="flex h-60 shrink-0 flex-col border-b border-divider md:h-full md:w-72 md:border-r md:border-b-0">
      <div className="flex flex-wrap gap-2 border-b border-divider p-3">
        <button className={button} disabled={capture.busy || capture.recording || capture.starting} onClick={() => choose('write')}><Pencil size={14} />Write</button>
        <button className={button} disabled={capture.busy || capture.recording || capture.starting} onClick={() => choose('record')}><Mic size={14} />Record</button>
        <button className={button} disabled={capture.busy || capture.recording || capture.starting} onClick={() => choose('upload')}><Upload size={14} />Upload</button>
      </div>
      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
        {loading && <p className="p-3 text-sm text-slate-400">Loading notes…</p>}
        {!loading && !notes.some(n => !n.deleted) && <p className="p-3 text-sm text-slate-400">Your saved notes will appear here.</p>}
        {notes.filter(n => !n.deleted).map(note => <button key={note.id} disabled={capture.recording || capture.starting} aria-current={selected === note.id ? 'true' : undefined} className={`w-full rounded-lg p-3 text-left ${selected === note.id ? 'bg-accent/10' : 'hover:bg-raised'}`} onClick={() => setSelected(note.id)}>
          <span className="flex items-center gap-2 text-sm font-medium">{note.kind === 'audio' ? <Mic size={14} /> : <FileText size={14} />}<span className="truncate">{note.title}</span></span>
          <span className="mt-1 block truncate text-xs text-slate-400">{note.preview || new Date(note.created_at).toLocaleString()}</span>
          <span className={`mt-2 block text-xs ${note.error ? 'text-rose-300' : 'text-slate-400'}`}>{noteStatus(note)}</span>
        </button>)}
      </div>
    </aside>
    <div className="min-h-0 min-w-0 flex-1 overflow-y-auto bg-workspace">
      {error && <div role="alert" className="space-y-2 p-4 text-sm text-rose-300"><p>{error}</p><button className={button} onClick={() => void refresh()}>Reload notes</button></div>}
      {withdrawals.map(note => <div key={note.id} role="status" className="space-y-2 p-4 text-sm text-slate-400"><p>{note.title}: {noteStatus(note)}</p>{note.error && <><p className="text-rose-300">{note.error}</p><button className={button} onClick={() => { void api.post(`/engram/notes/${note.id}/retry`).then(refresh).catch(err => setError(requestError(err))); }}>Retry deletion</button></>}</div>)}
      {!selected ? <CaptureForm capture={capture} onSaved={note => { setDetail(note); setSelected(note.id); void refresh(); }} /> : detail?.id === selected ? <NoteDetail key={selected} note={detail} onChanged={() => void refresh()} onDelete={() => { setSelected(null); setDetail(null); }} /> : <p className="p-6 text-sm text-slate-400">Loading note…</p>}
    </div>
  </div>;
}
