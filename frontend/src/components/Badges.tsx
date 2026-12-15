import type { ReactNode } from 'react';

const TONE_CLASSES: Record<string, string> = {
  VERIFIED: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  PASS: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  FRESH: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  RESOLVED: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  APPROVED_FOR_COMMITTEE: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  CITED_FACT: 'bg-sky-50 text-sky-900 border-sky-300',
  CALCULATED_FACT: 'bg-indigo-50 text-indigo-900 border-indigo-300',
  EXTRACTED: 'bg-sky-50 text-sky-900 border-sky-300',
  CALCULATED: 'bg-indigo-50 text-indigo-900 border-indigo-300',
  AI_SYNTHESIS: 'bg-violet-50 text-violet-900 border-violet-300',
  OVERRIDE: 'bg-purple-50 text-purple-900 border-purple-300',
  MANUAL_REVIEW: 'bg-amber-50 text-amber-900 border-amber-400',
  CONDITIONAL: 'bg-amber-50 text-amber-900 border-amber-300',
  CONDITIONAL_HOLD: 'bg-amber-50 text-amber-900 border-amber-300',
  PENDING_AUDIT: 'bg-amber-50 text-amber-900 border-amber-300',
  STALE: 'bg-amber-50 text-amber-900 border-amber-400',
  LABELED_HYPOTHESIS: 'bg-orange-50 text-orange-900 border-orange-300',
  CONTEXTUAL_ONLY: 'bg-slate-100 text-slate-700 border-slate-300',
  MISSING_FIELD: 'bg-slate-100 text-slate-800 border-slate-400',
  ESCALATED: 'bg-rose-50 text-rose-900 border-rose-400',
  FAIL: 'bg-rose-50 text-rose-900 border-rose-400',
  FAILED: 'bg-rose-50 text-rose-900 border-rose-400',
  DECLINED: 'bg-rose-50 text-rose-900 border-rose-400',
  CRITICAL: 'bg-rose-50 text-rose-900 border-rose-400',
  OPEN: 'bg-rose-50 text-rose-900 border-rose-300',
  NON_CRITICAL: 'bg-slate-100 text-slate-700 border-slate-300',
  DRAFT: 'bg-slate-100 text-slate-700 border-slate-300',
};

export function StatusBadge({
  label,
  tone,
  children,
}: {
  label: string;
  tone?: string;
  children?: ReactNode;
}) {
  const cls =
    TONE_CLASSES[tone ?? label] ?? 'bg-slate-100 text-slate-800 border-slate-300';
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase ${cls}`}
    >
      {children}
      {label}
    </span>
  );
}

export const TIER_NAMES: Record<number, string> = {
  1: 'Tier 1 · RHP',
  2: 'Tier 2 · Exchange / LM',
  3: 'Tier 3 · Anchor Filing',
  4: 'Tier 4 · Investment Policy',
  5: 'Tier 5 · Public Snapshot',
  6: 'Tier 6 · Prior Note (Format)',
};

export function formatValue(val: unknown): string {
  if (val === null || val === undefined) return 'N/A';
  if (typeof val === 'number') {
    return Number.isInteger(val)
      ? val.toLocaleString('en-IN')
      : val.toLocaleString('en-IN', { maximumFractionDigits: 4 });
  }
  if (typeof val === 'boolean') return val ? 'TRUE' : 'FALSE';
  if (typeof val === 'string') return val;
  try {
    return JSON.stringify(val);
  } catch {
    return String(val);
  }
}
