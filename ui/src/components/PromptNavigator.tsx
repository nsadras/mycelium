import { useEffect, useRef, useState, type RefObject } from 'react';
import { Compass, X } from 'lucide-react';
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

interface PromptNavigatorProps {
  entries: Array<{ id: string; content: string }>;
  scrollRef: RefObject<HTMLDivElement | null>;
  onJump?: () => void;
}

export default function PromptNavigator({ entries, scrollRef, onJump }: PromptNavigatorProps) {
  const [activeId, setActiveId] = useState<string | null>(null);
  const [isHovered, setIsHovered] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const showExpanded = mobileOpen || isHovered || isFocused;

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    const updateActive = () => {
      const top = container.getBoundingClientRect().top + container.clientHeight / 3;
      let current: string | null = entries[0]?.id ?? null;
      for (const entry of entries) {
        const target = document.getElementById(entry.id);
        if (target && target.getBoundingClientRect().top <= top) current = entry.id;
      }
      if (container.scrollHeight - container.scrollTop - container.clientHeight <= 1) {
        current = entries.at(-1)?.id ?? null;
      }
      setActiveId(current);
    };
    const frame = requestAnimationFrame(updateActive);
    container.addEventListener('scroll', updateActive, { passive: true });
    window.addEventListener('resize', updateActive);
    return () => {
      cancelAnimationFrame(frame);
      container.removeEventListener('scroll', updateActive);
      window.removeEventListener('resize', updateActive);
    };
  }, [entries, scrollRef]);

  useEffect(() => {
    const list = listRef.current;
    const active = list?.querySelector('[aria-current="location"]');
    if (!list || !active) return;
    const bounds = list.getBoundingClientRect();
    const item = active.getBoundingClientRect();
    if (item.top < bounds.top) list.scrollTop += item.top - bounds.top;
    else if (item.bottom > bounds.bottom) list.scrollTop += item.bottom - bounds.bottom;
  }, [activeId, mobileOpen]);

  const closeMobile = () => {
    setMobileOpen(false);
    triggerRef.current?.focus();
  };

  return <>
    <button
      ref={triggerRef}
      type="button"
      onClick={() => setMobileOpen(true)}
      aria-label="Open thread navigation"
      aria-expanded={mobileOpen}
      className="absolute bottom-3 right-3 z-20 flex h-10 w-10 items-center justify-center rounded-full border border-divider bg-surface text-accent shadow-sm md:hidden"
    ><Compass size={20} /></button>
    {mobileOpen && <div className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={closeMobile} />}
    <nav
      aria-label="Thread navigation"
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onFocus={event => setIsFocused(event.target.matches(':focus-visible'))}
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setIsFocused(false); }}
      onKeyDown={event => { if (event.key === 'Escape' && mobileOpen) closeMobile(); }}
      className={cn(
        'absolute left-2 top-1/2 z-40 max-h-[calc(100%-1rem)] max-w-[calc(100%-1rem)] -translate-y-1/2 flex-col rounded-xl border p-1 transition-[width,background-color,box-shadow] duration-200',
        mobileOpen ? 'flex' : 'hidden md:flex',
        showExpanded ? 'w-72 border-divider bg-surface shadow-lg' : 'w-12 border-transparent bg-transparent',
      )}
    >
      {mobileOpen && <div className="flex shrink-0 items-center justify-between px-2 py-1 md:hidden">
        <span className="text-xs font-semibold text-accent">Thread navigation</span>
        <button type="button" onClick={closeMobile} aria-label="Close thread navigation" className="rounded p-1 text-slate-400 hover:text-white"><X size={16} /></button>
      </div>}
      <div ref={listRef} className="flex max-h-80 min-h-0 flex-col gap-1 overflow-y-auto overflow-x-hidden">
        {entries.map((entry, index) => {
          const isActive = activeId === entry.id;
          const snippet = entry.content.replace(/[\n\r]+/g, ' ').trim();
          return <button
            key={entry.id}
            type="button"
            aria-label={`Jump to message ${index + 1}: ${snippet.slice(0, 120)}`}
            aria-current={isActive ? 'location' : undefined}
            title={snippet.slice(0, 240)}
            onClick={() => {
              const target = document.getElementById(entry.id);
              if (!target) return;
              onJump?.();
              target.scrollIntoView({ behavior: 'smooth', block: 'start' });
              setActiveId(entry.id);
              if (mobileOpen) closeMobile();
            }}
            className="group flex h-8 w-full shrink-0 cursor-pointer items-center gap-2 rounded-md text-left hover:bg-accent/10 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            <span className="flex w-8 shrink-0 justify-center" aria-hidden="true">
              <span className={cn('h-1 shrink-0 rounded transition-all duration-200', isActive ? 'w-6 bg-accent' : 'w-4 bg-slate-500 group-hover:w-5 group-hover:bg-accent/60')} />
            </span>
            {showExpanded && <span className={cn('min-w-0 truncate pr-2 text-xs', isActive ? 'font-semibold text-accent' : 'text-slate-400 group-hover:text-white')}>{snippet}</span>}
          </button>;
        })}
      </div>
    </nav>
  </>;
}
