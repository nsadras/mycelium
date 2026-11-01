import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import api from '../lib/api';
import AgentContextPanel from './AgentContextPanel';

vi.mock('../lib/api', () => ({ default: { post: vi.fn() } }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it('previews bounded context and clears it when the task changes', async () => {
  vi.mocked(api.post).mockResolvedValue({ data: { rendered_context: 'Source-linked context' } });
  render(<AgentContextPanel onClose={vi.fn()} sessions={[{ id: 'session-1', query: 'Planning' }]} />);
  fireEvent.change(screen.getByLabelText('Task or question (optional)'), { target: { value: 'Continue planning' } });
  fireEvent.change(screen.getByLabelText('Context budget'), { target: { value: '2000' } });
  fireEvent.change(screen.getByLabelText('Pins for'), { target: { value: 'session-1' } });
  fireEvent.click(screen.getByRole('button', { name: 'Preview context' }));
  await screen.findByLabelText('Prepared memory context');
  expect(api.post).toHaveBeenCalledWith('/memory/context', { query: 'Continue planning', budget_tokens: 2000, session_id: 'session-1' }, expect.anything());
  expect((screen.getByLabelText('Prepared memory context') as HTMLTextAreaElement).value).toBe('Source-linked context');
  fireEvent.change(screen.getByLabelText('Task or question (optional)'), { target: { value: 'A different task' } });
  expect(screen.queryByLabelText('Prepared memory context')).toBeNull();
});

it('shows retrieval failure and cancels the request when closed', async () => {
  vi.mocked(api.post).mockRejectedValueOnce({ response: { data: { detail: 'Memory unavailable' } } });
  const view = render(<AgentContextPanel onClose={vi.fn()} />);
  fireEvent.click(screen.getByRole('button', { name: 'Preview context' }));
  expect((await screen.findByRole('alert')).textContent).toBe('Memory unavailable');
  vi.mocked(api.post).mockImplementationOnce(() => new Promise(() => {}));
  fireEvent.click(screen.getByRole('button', { name: 'Preview context' }));
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
  const signal = vi.mocked(api.post).mock.calls[1][2]?.signal;
  view.unmount();
  expect(signal?.aborted).toBe(true);
});
