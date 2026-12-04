import { useState } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import api from '../lib/api';
import { type Note } from '../lib/notes';
import { useNoteCapture } from '../lib/useNoteCapture';
import Notes from './Notes';

vi.mock('../lib/api', () => ({ default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));
const written = (): Note => ({ id: 'one', title: 'Saved thought', kind: 'text', text: 'Original words', preview: 'Original words', origin: null, segments: [], revision: 1, created_at: '2026-12-03T12:00:00Z', updated_at: '2026-12-03T12:00:00Z', status: 'ready', memory_status: 'queued', error: null, deleted: false, audio_url: null });
let rows: Note[];
const track = { stop: vi.fn() };
let microphone: ReturnType<typeof vi.fn>;
class Recorder {
  static isTypeSupported(type: string) { return type.startsWith('audio/webm'); }
  mimeType = 'audio/webm;codecs=opus'; state = 'inactive';
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['recorded audio'], { type: this.mimeType }) }); this.onstop?.(); }
}
const originalMedia = Object.getOwnPropertyDescriptor(navigator, 'mediaDevices');
beforeEach(() => {
  vi.resetAllMocks(); rows = [];
  vi.mocked(api.get).mockImplementation(async url => ({ data: url === '/engram/notes' ? rows : rows.find(n => url.endsWith(n.id)) }));
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  vi.stubGlobal('MediaRecorder', Recorder); vi.stubGlobal('isSecureContext', true);
  microphone = vi.fn().mockResolvedValue({ getTracks: () => [track] });
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia: microphone } });
  URL.createObjectURL = vi.fn(() => 'blob:recording'); URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers();
  if (originalMedia) Object.defineProperty(navigator, 'mediaDevices', originalMedia);
  else Reflect.deleteProperty(navigator, 'mediaDevices');
});
function Harness() {
  const capture = useNoteCapture();
  const [visible, setVisible] = useState(true);
  return <><button onClick={() => { capture.stop(); setVisible(!visible); }}>Switch tab</button>{visible && <Notes capture={capture} />}</>;
}

it('preserves exact drafts across tabs and retries a failed save with the same key', async () => {
  const user = userEvent.setup(); render(<Harness />);
  await user.type(screen.getByRole('textbox', { name: 'Note' }), '  Exact thought{enter}{enter}second line  ');
  await user.click(screen.getByRole('button', { name: 'Switch tab' }));
  await user.click(screen.getByRole('button', { name: 'Switch tab' }));
  expect((screen.getByRole('textbox', { name: 'Note' }) as HTMLTextAreaElement).value).toBe('  Exact thought\n\nsecond line  ');
  vi.mocked(api.post).mockRejectedValueOnce(new Error('Offline'));
  await user.click(screen.getByRole('button', { name: 'Save note' }));
  await screen.findByText('Offline');
  const first = vi.mocked(api.post).mock.calls[0][1];
  vi.mocked(api.post).mockImplementationOnce(async (_url, data) => { rows = [{ ...written(), text: (data as { text: string }).text }]; return { data: rows[0] }; });
  await user.click(screen.getByRole('button', { name: 'Save note' }));
  await screen.findByRole('heading', { name: 'Saved thought' });
  expect(vi.mocked(api.post).mock.calls[1][1]).toEqual(first);
});

it('records, stops on navigation, releases the microphone and preserves the unsaved file', async () => {
  const user = userEvent.setup(); render(<Harness />);
  await user.click(screen.getByRole('button', { name: 'Record' }));
  await user.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByRole('button', { name: 'Stop recording' });
  await user.click(screen.getByRole('button', { name: 'Switch tab' }));
  expect(track.stop).toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'Switch tab' }));
  await screen.findByText('voice-note.webm');
  vi.mocked(api.post).mockImplementationOnce(async () => { rows = [{ ...written(), kind: 'audio', status: 'queued', text: '', segments: [], audio_url: '/api/audio' }]; return { data: rows[0] }; });
  await user.click(screen.getByRole('button', { name: 'Save note' }));
  const body = vi.mocked(api.post).mock.calls[0][1] as FormData;
  expect((body.get('file') as File).name).toBe('voice-note.webm');
  await screen.findByText('Your audio is saved. The transcript will appear here when it is ready.');
});

it('keeps file upload available when microphone permission is denied', async () => {
  const user = userEvent.setup(); render(<Harness />);
  microphone.mockRejectedValueOnce(new Error('Microphone denied'));
  await user.click(screen.getByRole('button', { name: 'Record' }));
  await user.click(screen.getByRole('button', { name: 'Start recording' }));
  await screen.findByText('Microphone denied');
  await user.upload(screen.getByLabelText('Or upload an audio file'), new File(['audio'], 'phone.wav', { type: 'audio/wav' }));
  expect((screen.getByRole('button', { name: 'Save note' }) as HTMLButtonElement).disabled).toBe(false);
});

it('corrects text without changing timestamps and seeks the original audio', async () => {
  const user = userEvent.setup();
  rows = [{ ...written(), kind: 'audio', audio_url: '/api/audio', segments: [{ id: 's1', start_seconds: 12, end_seconds: 16, text: 'Original words' }] }];
  const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
  render(<Harness />);
  await user.click(await screen.findByRole('button', { name: /Saved thought/ }));
  await user.click(await screen.findByRole('button', { name: 'Play from 0:12' }));
  expect((screen.getByLabelText('Note audio') as HTMLAudioElement).currentTime).toBe(12);
  expect(play).toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: 'Correct transcript' }));
  const editor = screen.getByRole('textbox', { name: 'Transcript at 0:12' });
  await user.clear(editor); await user.type(editor, 'Corrected words');
  vi.mocked(api.patch).mockResolvedValueOnce({ data: {} });
  await user.click(screen.getByRole('button', { name: 'Save changes' }));
  await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/engram/notes/one', { expected_revision: 1, title: 'Saved thought', segments: [{ id: 's1', text: 'Corrected words' }] }));
});

it('shows pending withdrawal separately and retries failed withdrawal', async () => {
  const user = userEvent.setup(); rows = [written()]; render(<Harness />);
  await user.click(await screen.findByRole('button', { name: /Saved thought/ }));
  vi.mocked(api.delete).mockImplementationOnce(async () => { rows = [{ ...rows[0], deleted: true, memory_status: 'failed', error: 'Memory unavailable' }]; return { data: rows[0] }; });
  await user.click(await screen.findByRole('button', { name: 'Delete note' }));
  await screen.findByText('Memory unavailable');
  expect(screen.queryByRole('button', { name: /Saved thought/ })).toBeNull();
  vi.mocked(api.post).mockResolvedValue({ data: {} });
  await user.click(screen.getByRole('button', { name: 'Retry deletion' }));
  expect(api.post).toHaveBeenCalledWith('/engram/notes/one/retry');
});

it('releases microphone permission granted after capture was cancelled', async () => {
  let grant!: (stream: unknown) => void;
  microphone.mockImplementationOnce(() => new Promise(resolve => { grant = resolve; }));
  const user = userEvent.setup(); render(<Harness />);
  await user.click(screen.getByRole('button', { name: 'Record' }));
  await user.click(screen.getByRole('button', { name: 'Start recording' }));
  await user.click(screen.getByRole('button', { name: 'Cancel microphone request' }));
  await act(async () => { grant({ getTracks: () => [track] }); });
  expect(track.stop).toHaveBeenCalled();
  expect(screen.queryByRole('button', { name: 'Stop recording' })).toBeNull();
});
