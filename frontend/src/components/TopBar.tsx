import { useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  Building2,
  Eye,
  EyeOff,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import type { CaseSummary, WorkbenchSummary } from '../types/drishti';
import { StatusBadge } from './Badges';

interface TopBarProps {
  cases: CaseSummary[];
  activeCaseId: string | null;
  workbench: WorkbenchSummary | null;
  rbacMasked: boolean;
  onToggleRbac: () => void;
  onSelectCase: (caseId: string) => void;
  onCreateCase: (name: string, issuer: string) => Promise<void>;
  onRunPipeline: () => Promise<void>;
  onRefresh: () => Promise<void>;
  runningPipeline: boolean;
  loading: boolean;
}

export function TopBar({
  cases,
  activeCaseId,
  workbench,
  rbacMasked,
  onToggleRbac,
  onSelectCase,
  onCreateCase,
  onRunPipeline,
  onRefresh,
  runningPipeline,
  loading,
}: TopBarProps) {
  const [showNew, setShowNew] = useState(false);
  const [newName, setNewName] = useState('Tonbo Imaging IPO');
  const [newIssuer, setNewIssuer] = useState('Tonbo Imaging India Limited');
  const [creating, setCreating] = useState(false);

  const activeCase = cases.find((c) => c.id === activeCaseId) ?? null;

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!newName.trim() || !newIssuer.trim()) return;
    setCreating(true);
    try {
      await onCreateCase(newName.trim(), newIssuer.trim());
      setShowNew(false);
    } finally {
      setCreating(false);
    }
  }

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white shadow-xs">
      <div className="bg-[#091a30] text-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-[#c28e2b]/20 border border-[#c28e2b]/50 text-[#f3cb78]">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-wider uppercase">DRISHTI</span>
                <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-slate-200">
                  AU BANK · DCM WORKBENCH
                </span>
              </div>
              <p className="text-[11px] text-slate-300">
                Verified-Only IPO IC Note, Working &amp; 7-Rule Policy Governance
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Case Selector */}
            <label htmlFor="case-selector" className="sr-only">
              Active IPO Case
            </label>
            <select
              id="case-selector"
              value={activeCaseId ?? ''}
              onChange={(e) => e.target.value && onSelectCase(e.target.value)}
              className="rounded border border-slate-600 bg-[#0f2744] px-2.5 py-1.5 text-xs font-medium text-white focus:border-[#c28e2b] focus:outline-none"
            >
              {cases.length === 0 && <option value="">No cases yet</option>}
              {cases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} — {c.issuer} (v{c.version})
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setShowNew((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-slate-500 bg-[#0f2744] px-2.5 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-800 cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              New Case
            </button>

            <button
              type="button"
              onClick={onToggleRbac}
              title="Toggle RBAC masking for RESTRICTED documents"
              className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-xs font-medium cursor-pointer ${
                rbacMasked
                  ? 'border-amber-400/60 bg-amber-950/50 text-amber-200'
                  : 'border-emerald-400/50 bg-emerald-950/40 text-emerald-200'
              }`}
            >
              {rbacMasked ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              RBAC: {rbacMasked ? 'Masked (Standard)' : 'Unmasked (IC)'}
            </button>

            {activeCaseId && (
              <>
                <button
                  type="button"
                  onClick={() => void onRunPipeline()}
                  disabled={runningPipeline}
                  className="inline-flex items-center gap-1.5 rounded bg-[#c28e2b] px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-[#d4a03a] disabled:opacity-60 cursor-pointer"
                >
                  <Play className="h-3.5 w-3.5" />
                  {runningPipeline ? 'Running Pipeline...' : 'Run 10-Agent Pipeline'}
                </button>
                <button
                  type="button"
                  onClick={() => void onRefresh()}
                  disabled={loading}
                  aria-label="Refresh case state"
                  className="inline-flex items-center gap-1 rounded border border-slate-600 bg-[#0f2744] p-1.5 text-slate-200 hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Inline New Case Form */}
      {showNew && (
        <form
          onSubmit={handleCreate}
          className="border-b border-slate-200 bg-slate-100 px-4 py-3 sm:px-6"
        >
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-end gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Case Name
              </label>
              <input
                type="text"
                required
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="mt-1 w-60 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Issuer Entity
              </label>
              <input
                type="text"
                required
                value={newIssuer}
                onChange={(e) => setNewIssuer(e.target.value)}
                className="mt-1 w-72 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              />
            </div>
            <button
              type="submit"
              disabled={creating}
              className="rounded bg-[#0f2744] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
            >
              {creating ? 'Creating...' : 'Create Case'}
            </button>
            <button
              type="button"
              onClick={() => setShowNew(false)}
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Case Metadata & Decision-Support Strip */}
      {activeCase && (
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2 text-xs sm:px-6">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="font-semibold text-slate-900">{activeCase.issuer}</span>
            <span className="text-slate-400">|</span>
            <span className="font-mono text-[11px] text-slate-600">ID: {activeCase.id.slice(0, 12)}</span>
            <span className="rounded bg-slate-900 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
              v{workbench?.version ?? activeCase.version}
            </span>
            <StatusBadge label={workbench?.case_status ?? activeCase.status} />
            {workbench?.policy_overall_status && (
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-600">
                <ShieldCheck className="h-3.5 w-3.5 text-slate-500" />
                Policy Gate:
                <StatusBadge label={workbench.policy_overall_status} />
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600 tabular-nums">
            <span>
              Verified Claims:{' '}
              <strong className="text-emerald-700">
                {workbench?.verified_claims_count ?? 0}
              </strong>
            </span>
            <span>
              Escalated:{' '}
              <strong
                className={
                  (workbench?.escalated_claims_count ?? 0) > 0 ? 'text-rose-700' : 'text-slate-700'
                }
              >
                {workbench?.escalated_claims_count ?? 0}
              </strong>
            </span>
            <span>
              Open Exceptions:{' '}
              <strong
                className={
                  (workbench?.open_exceptions_count ?? 0) > 0 ? 'text-amber-700' : 'text-slate-700'
                }
              >
                {workbench?.open_exceptions_count ?? 0}
              </strong>
            </span>
            <span>
              Overrides: <strong>{workbench?.override_count ?? 0}</strong>
            </span>
          </div>
        </div>
      )}

      {/* Mandatory Synthetic Data Banner on Every View */}
      {workbench?.is_synthetic_fixture && (
        <div
          role="status"
          className="border-t border-amber-300 bg-amber-50 px-4 py-1.5 text-xs text-amber-950 sm:px-6"
        >
          <div className="mx-auto flex max-w-[1440px] items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
            <span>
              <strong>SYNTHETIC FIXTURE NOTICE:</strong> Loaded Tonbo Imaging fixtures contain
              illustrative test figures, <strong>NOT</strong> real RHP data. Upload an official RHP
              PDF in <em>Case &amp; Ingestion Hub</em> for live issuer evaluation.
            </span>
          </div>
        </div>
      )}
    </header>
  );
}
