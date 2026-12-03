import { useState, useEffect, useMemo, useRef, memo, type Dispatch, type FormEvent, type SetStateAction } from 'react';
import ReactMarkdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import { BookOpen, Check, ChevronDown, ChevronRight, Globe, Pencil, Send, Plus, History, X, Compass } from 'lucide-react';
import api, { type Session, type Message } from '../lib/api';
import type { AssistantStatus } from '../lib/assistantStatus';
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import PromptNavigator from './PromptNavigator';
import SporeBackground from './SporeBackground';
import EvidenceWorkspace from './EvidenceWorkspace';

function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

function ToolEvents({ events }: { events: NonNullable<Message['tool_events']> }) {
  const [open, setOpen] = useState<Record<number, boolean>>({});

  return (
    <div className="mb-4 space-y-1">
      {events.map((event, index) => {
        const isOpen = Boolean(open[index]);
        return (
          <div
            key={`${event.tool_name}-${index}`}
            className="rounded-md text-xs"
          >
            <button
              type="button"
              onClick={() => setOpen(prev => ({ ...prev, [index]: !isOpen }))}
              className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-raised"
              aria-expanded={isOpen}
              title="Show tool call details"
            >
              {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              <Globe size={13} className={event.failed ? "text-rose-500" : "text-accent"} />
              <span className="font-semibold text-slate-700">{event.tool_name}</span>
              <span className={cn("ml-auto px-1.5 text-xs", event.failed ? "text-rose-300" : "text-slate-400")}>
                {event.failed ? "Failed" : "Done"}
              </span>
            </button>
            {isOpen && (
              <div className="space-y-2 px-2 py-2">
                <div>
                  <div className="mb-1 font-semibold uppercase tracking-wide text-slate-400">Arguments</div>
                  <pre className="max-h-40 overflow-auto rounded bg-slate-50 p-2 text-[11px] leading-relaxed text-slate-700">
                    {JSON.stringify(event.arguments, null, 2)}
                  </pre>
                </div>
                <div>
                  <div className="mb-1 flex items-center gap-2 font-semibold uppercase tracking-wide text-slate-400">
                    Result
                  </div>
                  <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-2 text-[11px] leading-relaxed text-slate-700">
                    {event.result || "(empty result)"}
                  </pre>
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function RetrievalTrace({ trace }: { trace: NonNullable<Message['retrieval_trace']> }) {
  const [open, setOpen] = useState(false);
  const included = trace.candidates.filter(candidate => candidate.decision?.disposition === 'include');

  return (
    <div className="mb-4 text-xs">
      <button
        type="button"
        onClick={() => setOpen(value => !value)}
        className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-raised"
        aria-expanded={open}
        title="Show memory retrieval decisions"
      >
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        <Compass size={13} className="text-accent" />
        <span className="font-semibold text-slate-700">Memory retrieval</span>
        <span className="ml-auto text-[10px] text-slate-500">
          {included.length} selected · {trace.rendered_claim_ids.length} rendered
        </span>
      </button>
      {open && (
        <div className="mt-1.5 max-h-72 space-y-1 overflow-auto rounded-md bg-workspace p-2">
          <div className="mb-2 text-[10px] text-slate-500">
            {trace.embedding_model} · hybrid candidates: {trace.candidates.length}/{trace.candidate_limit}
          </div>
          {trace.selection_error && (
            <div className="rounded bg-rose-50 p-2 text-rose-700">{trace.selection_error}</div>
          )}
          {!!trace.supported_aspects?.length && (
            <div className="p-2 text-slate-600">Supported: {trace.supported_aspects.join('; ')}</div>
          )}
          {!!trace.remaining_gaps?.length && (
            <div className="p-2 text-amber-700">Missing evidence: {trace.remaining_gaps.join('; ')}</div>
          )}
          {trace.candidates.map(candidate => (
            <div key={candidate.claim_id} className="rounded bg-surface px-2 py-1.5">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[10px] text-slate-400">#{candidate.rank}</span>
                <span className="truncate font-mono text-[10px] text-slate-600">{candidate.claim_id}</span>
                <span className={cn(
                  "ml-auto rounded px-1.5 py-0.5 text-[10px] font-semibold",
                  candidate.decision?.disposition === 'include'
                    ? "bg-accent/10 text-accent"
                    : "bg-slate-100 text-slate-600"
                )}>
                  {candidate.decision?.disposition ?? 'undecided'}
                </span>
              </div>
              {candidate.decision?.reason && (
                <div className="mt-1 text-[11px] leading-relaxed text-slate-500">
                  {candidate.decision.reason}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export const ChatMessageItem = memo(function ChatMessageItem({ m, id }: { m: Message; id?: string }) {
  return (
    <article id={id} aria-label={m.role === 'user' ? 'Your message' : 'Assistant message'} className={cn("mx-auto flex max-w-4xl scroll-mt-6", m.role === 'user' ? "justify-end" : "justify-start")}>
      <div className={cn(
        "min-w-0 rounded-2xl px-4 py-4 text-[15px] leading-relaxed break-words",
        m.role === 'user' 
          ? "max-w-[85%] bg-user-message text-slate-100"
          : "max-w-full md:max-w-[min(100%,48rem)] bg-surface text-slate-100"
      )}>
        {m.role === 'user' ? (
          <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>
        ) : (
          <>
            {m.loaded_pages && m.loaded_pages.length > 0 && (
              <div className="mb-4 flex flex-wrap gap-1.5">
                {m.loaded_pages.map((page) => (
                  <span
                    key={page.slug}
                    title={`Wiki page associated with the initial evidence: ${page.slug} v${page.version}`}
                    className="inline-flex items-center gap-1 rounded bg-workspace px-2 py-1 text-xs text-accent"
                  >
                    <BookOpen size={11} />
                    {page.title}
                  </span>
                ))}
              </div>
            )}
            {m.tool_events && m.tool_events.length > 0 && (
              <ToolEvents events={m.tool_events} />
            )}
            {m.memory_workspace && (
              <EvidenceWorkspace workspace={m.memory_workspace} />
            )}
            {m.retrieval_trace && (
              <RetrievalTrace trace={m.retrieval_trace} />
            )}
            <div className="prose-chat max-w-none overflow-hidden">
              <ReactMarkdown 
                remarkPlugins={[remarkGfm, remarkMath]} 
                rehypePlugins={[rehypeKatex]}
                components={{
                  table: (componentProps) => {
                    const tableProps = { ...componentProps };
                    delete tableProps.node;
                    return (
                      <div className="overflow-x-auto max-w-full my-4 rounded-lg border border-slate-700/40">
                        <table className="min-w-full divide-y divide-slate-800" {...tableProps} />
                      </div>
                    );
                  }
                }}
              >
                {m.content}
              </ReactMarkdown>
            </div>
          </>
        )}
      </div>
    </article>
  );
});

interface ChatProps {
  sessions: Session[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCreate: (query?: string) => void;
  onRename: (id: string, query: string) => void;
  setAssistantStatus: Dispatch<SetStateAction<AssistantStatus>>;
  sessionsOpenMobile?: boolean;
  onCloseSessionsMobile?: () => void;
}

export default function Chat({
  sessions,
  selectedId,
  onSelect,
  onCreate,
  onRename,
  setAssistantStatus,
  sessionsOpenMobile = false,
  onCloseSessionsMobile,
}: ChatProps) {
  const [history, setHistory] = useState<{ key: string; messages: Message[]; error: string | null } | null>(null);
  const [historyReload, setHistoryReload] = useState(0);
  const historyKey = JSON.stringify([selectedId, historyReload]);
  const messages = useMemo(() => history?.key === historyKey ? history.messages : [], [history, historyKey]);
  const historyReady = history?.key === historyKey && history.error === null;
  const historyError = history?.key === historyKey ? history.error : null;
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const input = selectedId ? drafts[selectedId] ?? '' : '';
  const [pendingSessions, setPendingSessions] = useState<Set<string>>(new Set());
  const isLoading = selectedId ? pendingSessions.has(selectedId) : false;
  const pending = useRef(new Set<string>());
  const [sendErrors, setSendErrors] = useState<Record<string, string>>({});
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);
  const activeSession = useRef(selectedId);
  const viewGeneration = useRef(0);
  const mounted = useRef(true);
  const statusTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      viewGeneration.current += 1;
      if (statusTimer.current) clearTimeout(statusTimer.current);
    };
  }, []);

  const userPrompts = useMemo(
    () => messages.flatMap((message, index) => message.role === 'user'
      ? [{ id: `msg-${index}`, content: message.content }]
      : []),
    [messages],
  );

  const showNav = userPrompts.length > 1;

  useEffect(() => {
    activeSession.current = selectedId;
    const controller = new AbortController();
    const generation = ++viewGeneration.current;
    if (statusTimer.current) clearTimeout(statusTimer.current);
    const loadHistory = selectedId
      ? api.get(`/sessions/${selectedId}`, { signal: controller.signal }).then((res) => res.data.transcript as Message[])
      : Promise.resolve([] as Message[]);
    loadHistory
      .then((transcript) => {
        if (controller.signal.aborted || generation !== viewGeneration.current) return;
        setHistory({ key: historyKey, messages: transcript, error: null });
        setAssistantStatus(selectedId && pending.current.has(selectedId)
          ? { activity: 'thinking', label: 'Thinking', detail: 'Reply request is still running' }
          : { activity: 'idle', label: 'Idle', detail: selectedId ? 'Ready' : 'Select a session' });
      })
      .catch(() => {
        if (controller.signal.aborted || generation !== viewGeneration.current) return;
        setHistory({ key: historyKey, messages: [], error: 'Could not load this session. Your draft is preserved.' });
        setAssistantStatus({ activity: 'error', label: 'History unavailable', detail: 'Retry loading the session' });
      });
    return () => { controller.abort(); };
  }, [historyKey, selectedId, setAssistantStatus]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim() || !selectedId || pending.current.has(selectedId) || !historyReady) return;

    const requestSession = selectedId;
    const generation = ++viewGeneration.current;
    const submittedText = input;
    setDrafts(current => ({ ...current, [requestSession]: '' }));
    setSendErrors(current => ({ ...current, [requestSession]: '' }));
    const optimisticTimestamp = new Date().toISOString();
    const userMsg: Message = { role: 'user', content: input, timestamp: optimisticTimestamp };
    setHistory({ key: historyKey, messages: [...messages, userMsg], error: null });
    pending.current.add(requestSession);
    setPendingSessions(new Set(pending.current));
    setAssistantStatus({ activity: 'thinking', label: 'Thinking', detail: 'Calling model' });

    try {
      const res = await api.post(`/sessions/${selectedId}/chat`, { message: input });
      if (!mounted.current || activeSession.current !== requestSession || generation !== viewGeneration.current) return;
      if (res.data.capture_error) {
        alert('Your reply was saved, but memory capture is pending. Build Memory will retry. ' + res.data.capture_error);
      }
      if (res.data.tool_events?.length > 0) {
        setAssistantStatus({ activity: 'tool_calling', label: 'Tool calls complete', detail: `${res.data.tool_events.length} result${res.data.tool_events.length === 1 ? '' : 's'}` });
      } else {
        setAssistantStatus({ activity: 'responding', label: 'Responding', detail: 'Rendering reply' });
      }
      setHistory(prev => prev?.key !== historyKey ? prev : ({ ...prev, messages: [
        ...prev.messages.map(message => (
          message === userMsg
            ? { ...message, timestamp: res.data.user_timestamp }
            : message
        )),
        {
          role: 'assistant',
          content: res.data.response,
          timestamp: res.data.assistant_timestamp,
          loaded_pages: res.data.loaded_pages,
          tool_events: res.data.tool_events,
          retrieval_trace: res.data.retrieval_trace,
          memory_workspace: res.data.memory_workspace,
        },
      ] }));
      statusTimer.current = window.setTimeout(() => {
        if (mounted.current && activeSession.current === requestSession && generation === viewGeneration.current) setAssistantStatus({ activity: 'idle', label: 'Idle', detail: 'Ready' });
      }, 900);
    } catch (err) {
      if (!mounted.current) return;
      setDrafts(current => ({ ...current, [requestSession]: current[requestSession] || submittedText }));
      setSendErrors(current => ({ ...current, [requestSession]: 'The reply request failed. Your draft is preserved.' }));
      if (activeSession.current !== requestSession || generation !== viewGeneration.current) return;
      setHistory(prev => prev?.key !== historyKey ? prev : ({ ...prev, messages: prev.messages.filter(message => message !== userMsg) }));
      console.error("Chat error", err);
      setAssistantStatus({ activity: 'error', label: 'Chat failed', detail: 'Your draft is preserved' });
    } finally {
      pending.current.delete(requestSession);
      if (mounted.current) {
        setPendingSessions(new Set(pending.current));
        if (activeSession.current === requestSession && generation !== viewGeneration.current) setHistoryReload(value => value + 1);
      }
    }
  };

  const handleCreate = () => {
    const name = window.prompt('Name this chat session:', 'New session');
    if (name === null) return;
    onCreate(name);
  };

  const startRename = (session: Session) => {
    setEditingSessionId(session.id);
    setEditingName(session.query);
  };

  const submitRename = () => {
    if (!editingSessionId) return;
    onRename(editingSessionId, editingName);
    setEditingSessionId(null);
    setEditingName('');
  };

  return (
    <div className="flex flex-1 min-w-0 min-h-0 relative">
      {/* Mobile backdrop for Session list */}
      {sessionsOpenMobile && (
        <div 
          className="fixed inset-0 bg-black/60 z-30 md:hidden"
          onClick={onCloseSessionsMobile}
        />
      )}
      {/* Session History Sidebar */}
      <div 
        className={cn(
          "isolate bg-panel border-r border-divider flex flex-col shrink-0 transition-transform duration-300 z-40 md:z-auto",
          // Desktop styling
          "md:translate-x-0 md:relative md:w-64 md:h-full md:flex md:shadow-none",
          // Mobile styling: overlay slide-in drawer
          "fixed top-0 left-0 h-full w-64 shadow-2xl",
          sessionsOpenMobile ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <SporeBackground />
        <div className="p-4 flex items-center justify-between border-b border-slate-200">
          <h2 className="font-semibold text-slate-700 flex items-center gap-2">
            <History size={16} /> Sessions
          </h2>
          <button onClick={handleCreate} title="New session" className="p-1 hover:bg-slate-100 rounded-md text-accent transition-colors">
            <Plus size={20} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {sessions.map((s) => (
            <div
              key={s.id}
              className={cn(
                "group flex items-center gap-1 rounded-md text-sm transition-colors",
                selectedId === s.id ? "bg-accent/10 text-accent font-medium" : "hover:bg-slate-50 text-slate-600"
              )}
            >
              {editingSessionId === s.id ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    submitRename();
                  }}
                  className="flex min-w-0 flex-1 items-center gap-1 px-2 py-1.5"
                >
                  <input
                    value={editingName}
                    onChange={(e) => setEditingName(e.target.value)}
                    className="min-w-0 flex-1 rounded border border-accent/20 bg-white px-2 py-1 text-sm text-slate-800 focus:outline-none focus:ring-1 focus:ring-accent"
                    autoFocus
                  />
                  <button type="submit" title="Save name" className="p-1 text-accent hover:bg-accent/10 rounded">
                    <Check size={14} />
                  </button>
                  <button
                    type="button"
                    title="Cancel"
                    onClick={() => setEditingSessionId(null)}
                    className="p-1 text-slate-400 hover:bg-slate-100 rounded"
                  >
                    <X size={14} />
                  </button>
                </form>
              ) : (
                <>
                  <button
                    onClick={() => onSelect(s.id)}
                    className="min-w-0 flex-1 text-left px-3 py-2 truncate"
                    title={s.query}
                  >
                    {s.query}
                  </button>
                  <button
                    onClick={() => startRename(s)}
                    title="Rename session"
                    className="mr-1 p-1 text-slate-400 opacity-0 transition-opacity hover:bg-slate-100 hover:text-accent rounded group-hover:opacity-100"
                  >
                    <Pencil size={14} />
                  </button>
                </>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col min-w-0 bg-workspace relative">
        {historyError && <div role="alert" className="m-4 text-sm text-rose-700">
          {historyError} <button type="button" onClick={() => setHistoryReload(value => value + 1)} className="underline">Retry history</button>
        </div>}
        {selectedId && sendErrors[selectedId] && <p role="alert" className="m-4 text-sm text-rose-700">{sendErrors[selectedId]}</p>}
        <div className="relative flex min-h-0 flex-1 flex-col">
          <div
            className={cn(
              "flex-1 overflow-y-auto px-3 py-6 space-y-6 md:pr-6",
              showNav ? "md:pl-20" : "md:pl-6"
            )}
            ref={scrollRef}
          >
            {messages.length === 0 ? (
              <div className="h-full flex items-center justify-center text-slate-400">
                {selectedId ? (historyReady ? "Start the conversation..." : historyError ? "Session history is unavailable." : "Loading session...") : "Select or create a session to start."}
              </div>
            ) : (
              messages.map((m, i) => (
                <ChatMessageItem key={i} m={m} id={m.role === 'user' ? `msg-${i}` : undefined} />
              ))
            )}
            {isLoading && (
              <div className="flex justify-start">
                <div className="bg-surface text-slate-100 rounded-2xl px-4 py-3 text-sm flex gap-1">
                  <div className="w-1.5 h-1.5 bg-slate-400 rounded-full animate-bounce" />
                  <div className="w-1.5 h-1.5 bg-slate-400 rounded-full animate-bounce [animation-delay:0.2s]" />
                  <div className="w-1.5 h-1.5 bg-slate-400 rounded-full animate-bounce [animation-delay:0.4s]" />
                </div>
              </div>
            )}
          </div>

          {showNav && <PromptNavigator key={selectedId} entries={userPrompts} scrollRef={scrollRef} />}
        </div>

        <form onSubmit={handleSend} className="p-3 md:p-6 border-t border-slate-200">
          <div className="relative">
            <input
              type="text"
              value={input}
              onChange={(e) => {
                const nextValue = e.target.value;
                if (selectedId) setDrafts(current => ({ ...current, [selectedId]: nextValue }));
                if (!isLoading) {
                  setAssistantStatus(prev => {
                    const isNextEmpty = !nextValue.trim();
                    const nextActivity = isNextEmpty ? 'idle' : 'listening';
                    if (prev.activity === nextActivity) {
                      return prev;
                    }
                    return isNextEmpty
                      ? { activity: 'idle', label: 'Idle', detail: selectedId ? 'Ready' : 'Select a session' }
                      : { activity: 'listening', label: 'Listening', detail: 'Composing' };
                  });
                }
              }}
              placeholder={selectedId ? "Message this session…" : "Select a session first"}
              disabled={!selectedId || isLoading}
              className="w-full bg-surface border-none rounded-xl pl-4 pr-12 py-3 focus:ring-2 focus:ring-accent disabled:opacity-50 transition-all"
            />
            <button
              type="submit"
              aria-label="Send message"
              disabled={!selectedId || !input.trim() || isLoading || !historyReady}
              className="absolute right-2 top-1.5 p-1.5 bg-accent text-on-accent rounded-lg hover:bg-accent-hover disabled:opacity-50 disabled:hover:bg-accent transition-colors"
            >
              <Send size={18} />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
