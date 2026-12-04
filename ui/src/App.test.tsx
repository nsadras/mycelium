import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import api from './lib/api';
import App from './App';

vi.mock('./lib/api', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
vi.mock('./components/Avatar', () => ({ default: () => null }));
vi.mock('./components/SporeBackground', () => ({ default: () => null }));
vi.mock('./components/Myco', () => ({ default: () => <p>Myco conversation</p> }));
vi.mock('./components/Chat', () => ({ default: () => <p>Session conversations</p> }));
vi.mock('./components/Engram', () => ({ default: () => <p>Meeting recordings</p> }));
vi.mock('./components/WikiExplorer', () => ({ default: ({ onInspectReview }: { onInspectReview: (id: string) => void }) => <button onClick={() => onInspectReview('proposal-42')}>Review conflicting memory</button> }));
vi.mock('./components/MemoryInspector', () => ({ default: ({ target }: { target: { id: string; tab: string } | null }) => <p>{target ? `${target.tab}: ${target.id}` : 'Memory overview'}</p> }));
vi.mock('./components/LogExplorer', () => ({ default: () => <p>Saved daily logs</p> }));

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.get).mockResolvedValue({ data: [] });
  vi.mocked(api.post).mockResolvedValue({ data: {} });
  vi.spyOn(window, 'alert').mockImplementation(() => {});
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('opens Myco by default and provides one Memory destination with working wiki review links and logs', async () => {
  const user = userEvent.setup(); render(<App />);
  expect(screen.getByText('Myco conversation')).toBeTruthy();
  const navigation = within(screen.getByRole('navigation', { name: 'Main navigation' }));
  expect(navigation.queryByRole('button', { name: 'Wiki' })).toBeNull();
  expect(navigation.queryByRole('button', { name: 'Logs' })).toBeNull();
  await user.click(navigation.getByRole('button', { name: 'Memory' }));
  await user.click(screen.getByRole('button', { name: 'Review conflicting memory' }));
  expect(screen.getByText('reconsolidation: proposal-42')).toBeTruthy();
  const views = within(screen.getByRole('navigation', { name: 'Memory views' }));
  expect(views.getByRole('button', { name: 'Inspector' }).getAttribute('aria-current')).toBe('page');
  await user.click(views.getByRole('button', { name: 'Logs' }));
  expect(screen.getByText('Saved daily logs')).toBeTruthy();
  await user.click(views.getByRole('button', { name: 'Inspector' }));
  expect(screen.getByText('Memory overview')).toBeTruthy();
  await user.click(navigation.getByRole('button', { name: 'Sessions' }));
  expect(screen.getByText('Session conversations')).toBeTruthy();
});

it('opens maintenance as a Memory subview and preserves confirmation for clearing the store', async () => {
  const user = userEvent.setup(); render(<App />);
  expect(screen.queryByRole('button', { name: 'Maintenance' })).toBeNull();
  await user.click(screen.getByRole('button', { name: 'Memory' }));
  await user.click(screen.getByRole('button', { name: 'Maintenance' }));
  expect(screen.queryByRole('button', { name: 'Review conflicting memory' })).toBeNull();
  const views = within(screen.getByRole('navigation', { name: 'Memory views' }));
  expect(views.getByRole('button', { name: 'Maintenance' }).getAttribute('aria-current')).toBe('page');
  await user.click(screen.getByRole('button', { name: 'Build memory' }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/memory/build'));
  vi.spyOn(window, 'confirm').mockReturnValue(false);
  await user.click(screen.getByRole('button', { name: 'Clear memory' }));
  expect(window.confirm).toHaveBeenCalled();
  expect(api.post).not.toHaveBeenCalledWith('/memory/dev/clear');
  await user.click(views.getByRole('button', { name: 'Wiki' }));
  expect(screen.getByRole('button', { name: 'Review conflicting memory' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Build memory' })).toBeNull();
});

it('opens Engram Notes by default, retains a draft across primary tabs, and keeps Meetings accessible', async () => {
  const user = userEvent.setup(); render(<App />);
  const navigation = within(screen.getByRole('navigation', { name: 'Main navigation' }));
  await user.click(navigation.getByRole('button', { name: 'Engram' }));
  await user.type(screen.getByRole('textbox', { name: 'Note' }), 'Keep this capture');
  await user.click(navigation.getByRole('button', { name: 'Myco' }));
  await user.click(navigation.getByRole('button', { name: 'Engram' }));
  expect((screen.getByRole('textbox', { name: 'Note' }) as HTMLTextAreaElement).value).toBe('Keep this capture');
  await user.click(screen.getByRole('button', { name: 'Meetings' }));
  expect(screen.getByText('Meeting recordings')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: 'Notes' }));
  expect((screen.getByRole('textbox', { name: 'Note' }) as HTMLTextAreaElement).value).toBe('Keep this capture');
});
