import { useState, type Dispatch, type SetStateAction } from 'react';
import { Menu } from 'lucide-react';
import type { AssistantStatus } from '../lib/assistantStatus';
import type { NoteCapture } from '../lib/useNoteCapture';
import Engram from './Engram';
import Notes from './Notes';

export default function EngramWorkspace({ capture, setAssistantStatus, onOpenNavigation }: {
  capture: NoteCapture; setAssistantStatus: Dispatch<SetStateAction<AssistantStatus>>; onOpenNavigation: () => void;
}) {
  const [view, setView] = useState<'notes' | 'meetings'>('notes');
  return <section aria-label="Engram" className="flex min-h-0 flex-1 flex-col">
    <div className="flex shrink-0 items-center gap-1 border-b border-divider bg-workspace px-3 py-2">
      <button type="button" aria-label="Open Menu" onClick={onOpenNavigation} className="rounded-md p-2 text-slate-300 hover:bg-raised md:hidden"><Menu size={22} /></button>
      <nav aria-label="Engram views" className="flex gap-1">
        {(['notes', 'meetings'] as const).map(tab => <button key={tab} aria-current={view === tab ? 'page' : undefined} className={`rounded-lg px-3 py-2 text-sm ${view === tab ? 'bg-accent/10 text-accent' : 'text-slate-400 hover:bg-raised'}`} onClick={() => { if (tab !== view) capture.stop(); setView(tab); }}>{tab === 'notes' ? 'Notes' : 'Meetings'}</button>)}
      </nav>
    </div>
    {view === 'notes' ? <Notes capture={capture} /> : <Engram setAssistantStatus={setAssistantStatus} />}
  </section>;
}
