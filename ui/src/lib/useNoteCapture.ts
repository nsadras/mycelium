import { useCallback, useEffect, useRef, useState } from 'react';
import api from './api';
import { type Note, requestError, saveKey } from './notes';

export function useNoteCapture() {
  const [title, setTitleValue] = useState('');
  const [text, setTextValue] = useState('');
  const [file, setFileValue] = useState<File | null>(null);
  const [mode, setModeValue] = useState<'write' | 'record' | 'upload'>('write');
  const [recording, setRecording] = useState(false);
  const [starting, setStarting] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const request = useRef(0);
  const key = useRef('');
  const saving = useRef(false);
  const mounted = useRef(false);
  const stop = useCallback(() => {
    request.current += 1;
    setStarting(false);
    if (recorder.current?.state === 'recording') recorder.current.stop();
    stream.current?.getTracks().forEach(track => track.stop());
  }, []);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      request.current += 1;
      if (recorder.current?.state === 'recording') recorder.current.stop();
      stream.current?.getTracks().forEach(track => track.stop());
    };
  }, []);
  useEffect(() => {
    if (!recording) return;
    const started = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500);
    return () => window.clearInterval(timer);
  }, [recording]);
  const changed = () => { key.current = ''; setError(''); };
  const setTitle = (value: string) => { if (!saving.current) { changed(); setTitleValue(value); } };
  const setText = (value: string) => { if (!saving.current) { changed(); setTextValue(value); } };
  const setFile = (value: File | null) => { if (!saving.current) { changed(); setFileValue(value); } };
  const setMode = (value: typeof mode) => { if (!saving.current && !recording && !starting) { changed(); setModeValue(value); } };
  const discard = () => {
    if (saving.current) return;
    // Invalidate callbacks before stopping so discarded audio cannot reappear.
    if (recorder.current) recorder.current.onstop = null;
    stop(); setRecording(false); setFileValue(null); setTitleValue(''); setTextValue(''); changed();
  };
  const record = async () => {
    if (saving.current || recording || starting) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Recording needs microphone access over HTTPS or localhost. You can still upload an audio file.'); return;
    }
    const id = ++request.current;
    setStarting(true); setError('');
    let media: MediaStream | null = null;
    try {
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find(type => MediaRecorder.isTypeSupported(type));
      if (!mimeType) throw new Error('This browser cannot record a supported audio format. Upload an audio file instead.');
      media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current || id !== request.current) { media.getTracks().forEach(track => track.stop()); return; }
      stream.current = media;
      const capture = new MediaRecorder(media, { mimeType });
      recorder.current = capture;
      const chunks: Blob[] = [];
      capture.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      capture.onerror = () => { setError('Recording was interrupted. Review any captured audio before saving.'); stop(); };
      capture.onstop = () => {
        media?.getTracks().forEach(track => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        const blob = new Blob(chunks, { type: capture.mimeType });
        if (blob.size) {
          const extension = capture.mimeType.startsWith('audio/mp4') ? 'm4a' : capture.mimeType.startsWith('audio/ogg') ? 'ogg' : 'webm';
          setFileValue(new File([blob], `voice-note.${extension}`, { type: capture.mimeType }));
          key.current = '';
        } else setError('No audio was captured. Please try again or upload a file.');
      };
      capture.start(1000);
      setFileValue(null); setSeconds(0); setRecording(true);
    } catch (err) {
      media?.getTracks().forEach(track => track.stop());
      if (mounted.current && id === request.current) setError(requestError(err));
    } finally {
      if (mounted.current && id === request.current) setStarting(false);
    }
  };
  const save = async (): Promise<Note | null> => {
    if (saving.current || recording || starting) return null;
    saving.current = true; setBusy(true); setError('');
    if (!key.current) key.current = saveKey();
    try {
      let note: Note;
      if (mode === 'write') {
        note = (await api.post<Note>('/engram/notes', { text, title, idempotency_key: key.current })).data;
      } else {
        if (!file) throw new Error('Record or choose a file first.');
        const body = new FormData(); body.set('file', file); body.set('title', title); body.set('idempotency_key', key.current);
        note = (await api.post<Note>('/engram/notes/upload', body)).data;
      }
      setTitleValue(''); setTextValue(''); setFileValue(null); key.current = '';
      return note;
    } catch (err) { setError(requestError(err)); return null; }
    finally { saving.current = false; setBusy(false); }
  };
  return { title, text, file, mode, recording, starting, seconds, busy, error,
    setTitle, setText, setFile, setMode, discard, record, stop, save };
}
export type NoteCapture = ReturnType<typeof useNoteCapture>;
