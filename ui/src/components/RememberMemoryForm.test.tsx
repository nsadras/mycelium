import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import api from '../lib/api';
import RememberMemoryForm from './RememberMemoryForm';

vi.mock('../lib/api', () => ({ default: { post: vi.fn() } }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it('preserves authored text and reuses the same request key after an uncertain save', async () => {
  const saved = vi.fn();
  vi.mocked(api.post).mockRejectedValueOnce(new Error('connection lost')).mockResolvedValueOnce({ data: { claim_id: 'claim-saved' } });
  render(<RememberMemoryForm entities={[]} onSaved={saved} onCancel={vi.fn()} />);
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '  My exact statement.\n' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save memory' }));
  await screen.findByRole('alert');
  const first = vi.mocked(api.post).mock.calls[0][1];
  expect(first).toMatchObject({ text: '  My exact statement.\n', subject_entity_id: null });
  expect(saved).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Save memory' }));
  await waitFor(() => expect(saved).toHaveBeenCalledWith('claim-saved'));
  expect(vi.mocked(api.post).mock.calls[1][1]).toEqual(first);
});

it('uses a new request key after editing a failed submission', async () => {
  vi.mocked(api.post).mockRejectedValue(new Error('offline'));
  render(<RememberMemoryForm entities={[]} onSaved={vi.fn()} onCancel={vi.fn()} />);
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Original.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save memory' }));
  await screen.findByRole('alert');
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Edited.' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save memory' }));
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
  const calls = vi.mocked(api.post).mock.calls;
  expect((calls[0][1] as { idempotency_key: string }).idempotency_key)
    .not.toBe((calls[1][1] as { idempotency_key: string }).idempotency_key);
});
