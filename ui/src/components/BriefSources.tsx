import { ExternalLink } from 'lucide-react';
import type { Message, ToolEvent } from '../lib/api';

type GoogleResult = {
  fetched_at?: string;
  url?: string;
  subject?: string;
  threads?: { id: string }[];
  events?: { id: string; summary?: string; htmlLink?: string }[];
};

function readResult(event: ToolEvent): GoogleResult | null {
  if (event.failed) return null;
  try {
    const value = JSON.parse(event.result);
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null;
  } catch { return null; }
}

function sourceUrl(value: string | undefined) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined;
  } catch { return undefined; }
}

export default function BriefSources({ message }: { message: Message }) {
  const google = (message.tool_events ?? []).filter(event => event.tool_name === 'google_read');
  const groups = [
    { id: 'gmail', label: 'Gmail', calls: google.filter(event => event.arguments.action === 'search_mail' || event.arguments.action === 'read_thread') },
    { id: 'calendar', label: 'Calendar', calls: google.filter(event => event.arguments.action === 'events') },
  ].filter(group => group.calls.length > 0).map(group => {
    const results = group.calls.map(event => ({ event, result: readResult(event) }));
    const failures = group.calls.filter(event => event.failed);
    const successful = results.filter(item => item.result !== null);
    const fetched = successful.map(item => item.result?.fetched_at).filter((value): value is string => typeof value === 'string' && Number.isFinite(Date.parse(value)))
      .sort((a, b) => Date.parse(b) - Date.parse(a))[0];
    const links = new Map<string, string>();
    for (const { result } of successful) {
      const mailUrl = sourceUrl(result?.url);
      if (mailUrl) links.set(mailUrl, result?.subject || 'Email thread');
      for (const event of result?.events ?? []) {
        const url = sourceUrl(event.htmlLink);
        if (url) links.set(url, event.summary || 'Calendar event');
      }
    }
    const missingDetails = results.some(({ event, result }) => !event.failed && !result);
    return { ...group, successful, failures, fetched, links, missingDetails };
  });
  const unread = message.coverage?.unread_conversation_updates ?? 0;
  const otherErrors = message.coverage?.tool_errors.filter(error => error.tool !== 'google_read') ?? [];
  if (!groups.length && !unread && !otherErrors.length) return null;

  return <details className="mx-4 mt-2 text-xs text-slate-400">
    <summary className="cursor-pointer py-1 leading-relaxed">
      Sources
      {groups.map(group => <span key={group.id} className={group.failures.length ? 'text-amber-200' : ''}>
        {' · '}{group.label}{group.failures.length ? group.successful.length ? ' partially read' : ' unavailable' : ''}
      </span>)}
      {(unread > 0 || otherErrors.length > 0) && <span className="text-amber-200"> · Partial coverage</span>}
    </summary>
    <div className="mt-2 space-y-4 rounded-lg bg-surface p-3">
      {groups.map(group => <section key={group.id} className="space-y-2">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h3 className="font-medium text-slate-200">{group.label}</h3>
          {group.fetched && <span>Last read <time dateTime={group.fetched}>{new Date(group.fetched).toLocaleString()}</time></span>}
        </div>
        {group.successful.some(({ event }) => event.arguments.action === 'search_mail') &&
          !group.successful.some(({ event }) => event.arguments.action === 'read_thread') && <p>
            {group.successful.some(({ result }) => (result?.threads?.length ?? 0) > 0)
              ? 'Search results were checked; email bodies were not read.' : 'No matching threads in the completed searches.'}
          </p>}
        {group.id === 'calendar' && group.successful.length > 0 &&
          group.successful.every(({ result }) => !result?.events?.length) && <p>No events returned for the requested dates.</p>}
        {group.missingDetails && <p>Read details are unavailable.</p>}
        {group.links.size > 0 && <ul className="space-y-2">
          {Array.from(group.links, ([url, label]) => <li key={url}><a href={url} target="_blank" rel="noopener noreferrer"
            className="inline-flex max-w-full items-start gap-1.5 break-words text-accent underline underline-offset-2">
            <span className="min-w-0">{label}</span><ExternalLink size={12} className="mt-0.5 shrink-0" aria-hidden="true" />
          </a></li>)}
        </ul>}
        {group.failures.map((event, index) => <p key={index} className="break-words text-amber-200">{event.result}</p>)}
      </section>)}
      {unread > 0 && <p className="text-amber-200">{unread} earlier conversation updates were not fully reviewed.</p>}
      {otherErrors.map((error, index) => <p key={index} className="text-amber-200">{error.error}</p>)}
    </div>
  </details>;
}
