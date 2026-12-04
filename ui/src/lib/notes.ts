export type NoteOrigin = { app: string; document_id: string; document_title: string; url: string; selection_id: string };
export type NoteSegment = { id: string; start_seconds: number; end_seconds: number; text: string };
export type NoteSummary = {
  id: string; kind: 'text' | 'audio'; title: string; preview: string; origin: NoteOrigin | null;
  revision: number; created_at: string; updated_at: string;
  status: 'queued' | 'transcribing' | 'ready' | 'failed';
  memory_status: 'pending' | 'queued' | 'failed' | 'withdrawn';
  error: string | null; deleted: boolean; audio_url: string | null;
};
export type Note = NoteSummary & { text: string; segments: NoteSegment[] };

export function noteStatus(note: NoteSummary) {
  if (note.deleted) return note.error ? 'Deletion incomplete' : 'Withdrawing from memory…';
  if (note.error) return note.status === 'failed' ? 'Transcription failed' : 'Memory sync failed';
  if (note.status === 'queued') return 'Waiting to transcribe';
  if (note.status === 'transcribing') return 'Transcribing…';
  return note.memory_status === 'queued' ? 'Saved' : 'Queuing for memory build…';
}

export function requestError(error: unknown): string {
  const value = error as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = value.response?.data?.detail;
  return typeof detail === 'string' ? detail : value.message || 'The request failed. Your draft is preserved.';
}

export function saveKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
}
