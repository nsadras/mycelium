import { useState } from 'react';
import { BookOpen, Database, FileText, Loader2, Menu, Settings2 } from 'lucide-react';
import type { Session } from '../lib/api';
import type { InspectorTarget } from './memory-inspector/types';
import MemoryInspector from './MemoryInspector';
import WikiExplorer from './WikiExplorer';
import LogExplorer from './LogExplorer';

const views = [
  { id: 'wiki', label: 'Wiki', icon: BookOpen },
  { id: 'inspector', label: 'Inspector', icon: Database },
  { id: 'logs', label: 'Logs', icon: FileText },
  { id: 'maintenance', label: 'Maintenance', icon: Settings2 },
] as const;

export type MemoryOperation = 'build' | 'clear-memory' | 'rebuild-wiki';

export default function Memory({ refreshKey, sessions, onMemoryOperation, runningMemoryOperation, onOpenNavigation }: {
  refreshKey: number;
  sessions: Session[];
  onMemoryOperation: (operation: MemoryOperation) => void;
  runningMemoryOperation: MemoryOperation | null;
  onOpenNavigation?: () => void;
}) {
  const [view, setView] = useState<typeof views[number]['id']>('wiki');
  const [target, setTarget] = useState<InspectorTarget | null>(null);

  return <section aria-label="Memory" className="flex min-h-0 flex-1 flex-col">
    <header className="shrink-0 border-b border-divider bg-workspace px-3 py-2 md:px-5">
      <div className="flex flex-wrap items-center gap-1">
      {onOpenNavigation && <button type="button" aria-label="Open Menu" onClick={onOpenNavigation} className="rounded-md p-2 text-slate-300 hover:bg-raised md:hidden"><Menu size={22} /></button>}
      <nav aria-label="Memory views" className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
        {views.map(({ id, label, icon: Icon }) => <button key={id} type="button"
          aria-current={view === id ? 'page' : undefined}
          onClick={() => { setTarget(null); setView(id); }}
          className={`flex shrink-0 items-center gap-2 rounded-lg px-2 py-2 text-xs sm:px-3 sm:text-sm ${view === id ? 'bg-accent/10 text-accent' : 'text-slate-400 hover:bg-raised'}`}>
          <Icon size={16} className="hidden sm:block" />{label}
        </button>)}
      </nav>
      </div>
    </header>
    {view === 'wiki' && <WikiExplorer key={refreshKey} onInspectReview={id => { setTarget({ tab: 'reconsolidation', id }); setView('inspector'); }} />}
    {view === 'inspector' && <MemoryInspector refreshKey={refreshKey} target={target} sessions={sessions} />}
    {view === 'logs' && <LogExplorer key={refreshKey} />}
    {view === 'maintenance' && <div className="min-h-0 flex-1 overflow-y-auto bg-workspace p-4 md:p-6">
      <div className="max-w-2xl space-y-3">
        {([
          ['build', 'Build memory', 'Consolidate saved evidence into long-term memory.'],
          ['rebuild-wiki', 'Rebuild wiki views', 'Regenerate wiki pages while preserving evidence and corrections.'],
          ['clear-memory', 'Clear memory', 'Clear stored memory. This cannot be undone.'],
        ] as const).map(([operation, label, description]) => <div key={operation} className="flex flex-wrap items-center justify-between gap-4 rounded-xl bg-surface p-4">
          <p className="min-w-0 flex-1 basis-56 text-sm leading-relaxed text-slate-300">{description}</p>
          <button type="button" disabled={runningMemoryOperation !== null} onClick={() => onMemoryOperation(operation)}
            className={`flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-sm disabled:opacity-50 ${operation === 'clear-memory' ? 'bg-rose-700 text-white hover:bg-rose-600' : 'bg-accent text-on-accent hover:bg-accent-hover'}`}>
            {runningMemoryOperation === operation && <Loader2 size={14} className="animate-spin" />}{label}
          </button>
        </div>)}
        {runningMemoryOperation && <p role="status" className="text-sm text-accent">Memory maintenance is running…</p>}
      </div>
    </div>}
  </section>;
}
