import { useRef, type KeyboardEvent } from 'react';
import {
  AlertOctagon,
  FileCheck2,
  FolderUp,
  Scale,
  SearchCheck,
  Users2,
} from 'lucide-react';
import type { TabId } from '../types/drishti';

interface TabDef {
  id: TabId;
  label: string;
  shortLabel: string;
  icon: typeof FolderUp;
  badge?: number | string | null;
  badgeTone?: 'amber' | 'rose' | 'emerald' | 'slate';
}

interface TabNavProps {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  docsCount: number;
  dissentCount: number;
  claimsCount: number;
  openExceptionsCount: number;
  policyStatus: string | null;
}

export function TabNav({
  activeTab,
  onSelectTab,
  docsCount,
  dissentCount,
  claimsCount,
  openExceptionsCount,
  policyStatus,
}: TabNavProps) {
  const listRef = useRef<HTMLDivElement>(null);

  const tabs: TabDef[] = [
    {
      id: 'ingestion',
      label: '1. Case & Ingestion Hub',
      shortLabel: 'Ingestion Hub',
      icon: FolderUp,
      badge: docsCount || null,
      badgeTone: 'slate',
    },
    {
      id: 'committee',
      label: '2. Agent Committee & Debate',
      shortLabel: 'Committee & Debate',
      icon: Users2,
      badge: dissentCount ? `${dissentCount} Dissent` : null,
      badgeTone: dissentCount > 0 ? 'amber' : 'slate',
    },
    {
      id: 'evidence',
      label: '3. Evidence & Citation Inspector',
      shortLabel: 'Evidence Inspector',
      icon: SearchCheck,
      badge: claimsCount || null,
      badgeTone: 'slate',
    },
    {
      id: 'policy',
      label: '4. Policy Compliance & Limits',
      shortLabel: 'Policy Matrix',
      icon: Scale,
      badge: policyStatus,
      badgeTone:
        policyStatus === 'PASS'
          ? 'emerald'
          : policyStatus === 'FAIL'
            ? 'rose'
            : policyStatus
              ? 'amber'
              : 'slate',
    },
    {
      id: 'exceptions',
      label: '5. Exceptions & Human Override',
      shortLabel: 'Exceptions & Override',
      icon: AlertOctagon,
      badge: openExceptionsCount > 0 ? openExceptionsCount : null,
      badgeTone: openExceptionsCount > 0 ? 'rose' : 'slate',
    },
    {
      id: 'deliverables',
      label: '6. Deliverables & Audit Trail',
      shortLabel: 'Deliverables & Audit',
      icon: FileCheck2,
    },
  ];

  function handleKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const idx = tabs.findIndex((t) => t.id === activeTab);
    let nextIdx = idx;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = tabs.length - 1;
    else return;

    e.preventDefault();
    const nextTab = tabs[nextIdx];
    onSelectTab(nextTab.id);
    const btn = listRef.current?.querySelector<HTMLButtonElement>(`#tab-${nextTab.id}`);
    btn?.focus();
    btn?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  const badgeColors: Record<string, string> = {
    amber: 'bg-amber-100 text-amber-900',
    rose: 'bg-rose-100 text-rose-900',
    emerald: 'bg-emerald-100 text-emerald-900',
    slate: 'bg-slate-100 text-slate-700',
  };

  return (
    <nav className="border-b border-slate-200 bg-white">
      <div
        ref={listRef}
        role="tablist"
        aria-label="DRISHTI DCM Reviewer Workbench Tabs"
        onKeyDown={handleKeyDown}
        className="drishti-tablist mx-auto max-w-[1440px] gap-1 px-4 sm:px-6"
      >
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const selected = tab.id === activeTab;
          return (
            <button
              key={tab.id}
              id={`tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              tabIndex={selected ? 0 : -1}
              onClick={() => onSelectTab(tab.id)}
              className={`drishti-tab inline-flex items-center gap-2 px-3.5 py-3 text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap focus:outline-none focus-visible:bg-slate-100 ${
                selected
                  ? 'text-[#0f2744]'
                  : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
              }`}
            >
              <Icon className={`h-4 w-4 ${selected ? 'text-[#0f2744]' : 'text-slate-400'}`} />
              <span>{tab.label}</span>
              {tab.badge !== null && tab.badge !== undefined && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                    badgeColors[tab.badgeTone ?? 'slate']
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
