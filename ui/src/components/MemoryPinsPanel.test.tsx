import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import api from '../lib/api';
import MemoryPinsPanel from './MemoryPinsPanel';

vi.mock('../lib/api', () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it('pins to an explicitly selected session and can remove the pin', async () => {
  const pin = { pin_id: 'pin-1', claim_id: 'claim-1', session_id: 'session-1', created_at: '', current_claims: [{ claim_id: 'claim-1', text: 'Keep this context.' }] };
  vi.mocked(api.get).mockResolvedValueOnce({ data: [] }).mockResolvedValueOnce({ data: [pin] }).mockResolvedValue({ data: [] });
  vi.mocked(api.post).mockResolvedValue({ data: pin });
  vi.mocked(api.delete).mockResolvedValue({ data: {} });
  render(<MemoryPinsPanel claimId="claim-1" sessions={[{ id: 'session-1', query: 'Planning' }]} />);
  await screen.findByText('No pinned memories for this statement.');
  fireEvent.change(screen.getByLabelText('Include in'), { target: { value: 'session-1' } });
  fireEvent.click(screen.getByRole('button', { name: 'Pin memory' }));
  await screen.findByText('Keep this context.');
  expect(api.post).toHaveBeenCalledWith('/memory/pins', { claim_id: 'claim-1', session_id: 'session-1' });
  fireEvent.click(screen.getByRole('button', { name: 'Unpin Keep this context.' }));
  await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/memory/pins/pin-1'));
  await screen.findByText('No pinned memories for this statement.');
});

it('shows withdrawn pins without presenting old wording as active', async () => {
  vi.mocked(api.get).mockResolvedValue({ data: [{ pin_id: 'pin-old', claim_id: 'claim-old', session_id: null, current_claims: [] }] });
  render(<MemoryPinsPanel sessions={[]} />);
  await screen.findByText('No active memory remains. This pin is not included in context.');
  expect(screen.getByRole('button', { name: 'Unpin claim-old' })).toBeTruthy();
});
