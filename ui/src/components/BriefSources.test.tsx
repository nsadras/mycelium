import { afterEach, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Message, ToolEvent } from '../lib/api';
import BriefSources from './BriefSources';

afterEach(cleanup);
const message = (events: ToolEvent[]): Message => ({ role: 'assistant', content: 'A brief', timestamp: '2026-12-03T16:10:00Z', tool_events: events });
const read = (action: string, result: object): ToolEvent => ({ tool_name: 'google_read', arguments: { action }, result: JSON.stringify(result) });

it('shows a failed source before expansion and uses the actual read time and links for successful sources', async () => {
  const user = userEvent.setup();
  const { container } = render(<BriefSources message={message([
    { tool_name: 'google_read', arguments: { action: 'search_mail' }, failed: true, result: 'Mail access expired' },
    read('events', { fetched_at: '2026-12-03T16:00:00Z', events: [{ id: 'event', summary: 'Design review', htmlLink: 'https://calendar.google.com/event?eid=review' }] }),
  ])} />);
  expect(screen.getByText(/Gmail unavailable/)).toBeTruthy();
  await user.click(container.querySelector('summary')!);
  expect(screen.getByText('Mail access expired')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Design review' }).getAttribute('href')).toBe('https://calendar.google.com/event?eid=review');
  expect(container.querySelector('time')?.dateTime).toBe('2026-12-03T16:00:00Z');
});

it('distinguishes search results from reading email bodies without inventing a freshness timestamp', async () => {
  const user = userEvent.setup();
  const { container } = render(<BriefSources message={message([read('search_mail', { threads: [{ id: 'thread' }] })])} />);
  await user.click(container.querySelector('summary')!);
  expect(screen.getByText('Search results were checked; email bodies were not read.')).toBeTruthy();
  expect(container.querySelector('time')).toBeNull();
  expect(screen.queryByText('Calendar')).toBeNull();
});

it('retains partial failures and deduplicates links from multiple excerpts of the same thread', async () => {
  const user = userEvent.setup();
  const thread = { subject: 'Delivery update', url: 'https://mail.google.com/mail/#all/thread', fetched_at: '2026-12-03T16:01:00Z' };
  const { container } = render(<BriefSources message={{ ...message([
    read('read_thread', thread), read('read_thread', thread),
    { tool_name: 'google_read', arguments: { action: 'read_thread' }, failed: true, result: 'The next excerpt could not be read' },
    read('read_thread', { subject: 'Unsafe link', url: 'javascript:alert(1)' }),
  ]), coverage: { unread_conversation_updates: 2, tool_errors: [] } }} />);
  expect(screen.getByText(/Gmail partially read/)).toBeTruthy();
  await user.click(container.querySelector('summary')!);
  expect(screen.getAllByRole('link', { name: 'Delivery update' })).toHaveLength(1);
  expect(screen.queryByRole('link', { name: 'Unsafe link' })).toBeNull();
  expect(screen.getByText('2 earlier conversation updates were not fully reviewed.')).toBeTruthy();
});
