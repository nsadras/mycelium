import { Database, MessageSquare, Mic } from 'lucide-react';
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import Avatar from './Avatar';
import SporeBackground from './SporeBackground';
import type { AssistantStatus } from '../lib/assistantStatus';

function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

function MushroomIcon({ size = 18 }: { size?: number }) {
  return (
    <svg
      viewBox="14 10 132 132"
      width={size}
      height={size}
      fill="currentColor"
      className="text-accent"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path d="M 50,75 C 50,110 56,128 65,128 C 72,128 74,120 80,120 C 86,120 88,128 95,128 C 104,128 110,110 110,75 Z" />
      <path d="M 20,70 C 20,32 45,18 80,18 C 115,18 140,32 140,70 C 140,84 115,88 80,88 C 45,88 20,84 20,70 Z" />
    </svg>
  );
}

export type PrimaryTab = 'chat' | 'myco' | 'engram' | 'memory';

interface SidebarProps {
  activeTab: PrimaryTab;
  setActiveTab: (tab: PrimaryTab) => void;
  assistantStatus: AssistantStatus;
  isOpenMobile?: boolean;
  onCloseMobile?: () => void;
}

export default function Sidebar({
  activeTab,
  setActiveTab,
  assistantStatus,
  isOpenMobile = false,
  onCloseMobile,
}: SidebarProps) {
  const tabs = [
    { id: 'myco', label: 'Myco', icon: MushroomIcon },
    { id: 'chat', label: 'Sessions', icon: MessageSquare },
    { id: 'engram', label: 'Engram', icon: Mic },
    { id: 'memory', label: 'Memory', icon: Database },
  ] as const;

  return (
    <>
      {/* Mobile Backdrop */}
      {isOpenMobile && (
        <div 
          className="fixed inset-0 bg-black/60 z-40 md:hidden animate-fade-in"
          onClick={onCloseMobile}
        />
      )}
      <aside 
        className={cn(
          "isolate bg-panel border-r border-divider text-slate-300 flex flex-col shrink-0 transition-transform duration-300 z-50 md:z-auto",
          // Desktop styling
          "md:translate-x-0 md:relative md:w-64 md:h-full md:flex md:shadow-none",
          // Mobile styling: overlay slide-in drawer
          "fixed top-0 left-0 h-full w-64 shadow-2xl",
          isOpenMobile ? "translate-x-0" : "-translate-x-full"
        )}
      >
      <SporeBackground />
      <div className="p-6">
        <h1 className="text-xl font-bold text-white tracking-tight">Mycelium</h1>
      </div>

      <Avatar status={assistantStatus} activeTab={activeTab} />

      <nav aria-label="Main navigation" className="flex-1 px-4 space-y-1">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            onClick={() => {
              setActiveTab(tab.id);
              if (onCloseMobile) onCloseMobile();
            }}
            className={cn(
              "w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors",
              activeTab === tab.id 
                ? "bg-accent/10 text-accent"
                : "hover:bg-slate-800 hover:text-white"
            )}
          >
            <tab.icon size={18} />
            {tab.label}
          </button>
        ))}
      </nav>

      </aside>
    </>
  );
}
