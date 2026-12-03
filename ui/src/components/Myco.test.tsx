import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import api from '../lib/api';
import Myco from './Myco';

vi.mock('../lib/api', () => ({ default: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));

const state = () => ({
  conversation: { transcript: [{ role: 'assistant', content: 'Your first brief', timestamp: '2026-12-03T12:00:00Z', run_id: 'r1', trigger: 'scheduled', routine_name: 'Daily brief' }] },
  routines: [{ id: 'daily', name: 'Morning review', instruction: 'Help prepare for today.', sources: ['gmail', 'calendar'], enabled: true,
    schedule: { kind: 'weekly', timezone: 'America/Los_Angeles', weekdays: [0, 1, 2, 3, 4], hour: 8, minute: 0, at: null }, next_at: '2026-12-04T16:00:00Z' }],
  runs: [], google: { configured: true, connected: false, calendars: ['primary'] },
});
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.get).mockResolvedValue({ data: state() });
  vi.mocked(api.post).mockResolvedValue({ data: { id: 'new-run' } });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('has one conversation and preserves the draft when a background brief arrives', async () => {
  const user = userEvent.setup();
  render(<Myco />);
  await screen.findByText('Your first brief');
  await user.type(screen.getByRole('textbox', { name: 'Message Myco' }), 'My unfinished reply');
  const updated = state();
  updated.conversation.transcript.push({ ...updated.conversation.transcript[0], run_id: 'r2', content: 'A newer brief' });
  vi.mocked(api.get).mockResolvedValue({ data: updated });
  await act(async () => { window.dispatchEvent(new Event('focus')); });
  await screen.findByText('A newer brief');
  expect((screen.getByRole('textbox', { name: 'Message Myco' }) as HTMLTextAreaElement).value).toBe('My unfinished reply');
  expect(screen.queryByText('New session')).toBeNull();
});

it('only clears the submitted draft after successful enqueue', async () => {
  const user = userEvent.setup(); render(<Myco />); await screen.findByText('Your first brief');
  await user.type(screen.getByRole('textbox', { name: 'Message Myco' }), 'I completed it');
  vi.mocked(api.post).mockRejectedValueOnce(new Error('Offline'));
  await user.click(screen.getByRole('button', { name: 'Send message' }));
  await screen.findByText('Offline');
  expect((screen.getByRole('textbox', { name: 'Message Myco' }) as HTMLTextAreaElement).value).toBe('I completed it');
  await user.click(screen.getByRole('button', { name: 'Send message' }));
  await waitFor(() => expect((screen.getByRole('textbox', { name: 'Message Myco' }) as HTMLTextAreaElement).value).toBe(''));
  expect(api.post).toHaveBeenLastCalledWith('/myco/messages', { message: 'I completed it' });
});

it('pauses and manually runs routines through the same application API', async () => {
  const user = userEvent.setup(); render(<Myco />); await screen.findByText('Your first brief');
  await user.click(screen.getByRole('button', { name: 'Routines' }));
  await user.click(screen.getByRole('button', { name: 'Pause' }));
  expect(api.patch).toHaveBeenCalledWith('/myco/routines/daily', { enabled: false });
  await user.click(screen.getByRole('button', { name: 'Run now' }));
  expect(api.post).toHaveBeenCalledWith('/myco/routines/daily/run');
});

it('does not create a daily brief until its schedule is supplied', async () => {
  const user = userEvent.setup(); render(<Myco />); await screen.findByText('Your first brief');
  await user.click(screen.getByRole('button', { name: 'Routines' }));
  await user.click(screen.getByRole('button', { name: 'Daily brief' }));
  expect(api.post).not.toHaveBeenCalled();
  const time = screen.getByLabelText('Time') as HTMLInputElement;
  expect(time.required).toBe(true); expect(time.value).toBe('');
  await user.type(time, '08:30');
  await user.click(screen.getByRole('button', { name: 'Save routine' }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/myco/routines', expect.objectContaining({ name: 'Daily brief', sources: ['gmail', 'calendar'], schedule: expect.objectContaining({ hour: 8, minute: 30 }) })));
});

it('keeps Google connections separate from routines without losing the conversation draft', async () => {
  const user = userEvent.setup(); render(<Myco />); await screen.findByText('Your first brief');
  await user.type(screen.getByRole('textbox', { name: 'Message Myco' }), 'Keep this draft');
  await user.click(screen.getByRole('button', { name: 'Routines' }));
  expect(screen.getByRole('button', { name: 'Run now' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Connect Google' })).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Settings' }));
  expect(screen.getByRole('button', { name: 'Connect Google' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Run now' })).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Close settings' }));
  expect((screen.getByRole('textbox', { name: 'Message Myco' }) as HTMLTextAreaElement).value).toBe('Keep this draft');
  expect(api.post).not.toHaveBeenCalled();
});
