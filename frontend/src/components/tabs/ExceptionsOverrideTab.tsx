import { useState, type FormEvent } from 'react';
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Edit3,
  FileSearch,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import type {
  DocumentItem,
  ExceptionItem,
  OverrideItem,
  WorkbenchSummary,
} from '../../types/drishti';
import { StatusBadge } from '../Badges';

interface ExceptionsOverrideTabProps {
  workbench: WorkbenchSummary | null;
  exceptions: ExceptionItem[];
  overrides: OverrideItem[];
  documents: DocumentItem[];
  onResolveException: (payload: {
    exceptionId: string;
    reviewer: string;
    rationale: string;
    chosen_value?: string;
    old_value?: string;
    override_field?: string;
    override_target_type?: string;
    create_override: boolean;
  }) => Promise<void>;
  onCreateOverride: (payload: {
    target_type: string;
    target_id: string;
    field: string;
    old_value?: string;
    new_value?: string;
    reviewer: string;
    rationale: string;
  }) => Promise<void>;
  onRegenerateDeliverables: () => Promise<void>;
  onInspectDocPage?: (docId: string, page: number) => void;
}

export function ExceptionsOverrideTab({
  workbench,
  exceptions,
  overrides,
  documents,
  onResolveException,
  onCreateOverride,
  onRegenerateDeliverables,
  onInspectDocPage,
}: ExceptionsOverrideTabProps) {
  const [selectedExcId, setSelectedExcId] = useState<string | null>(null);
  const [resReviewer, setResReviewer] = useState('dcm_analyst_priya');
  const [resRationale, setResRationale] = useState('');
  const [resValue, setResValue] = useState('');
  const [resCreateOverride, setResCreateOverride] = useState(true);
  const [resolving, setResolving] = useState(false);

  // Manual field override form
  const [ovrTargetType, setOvrTargetType] = useState('fact_field');
  const [ovrField, setOvrField] = useState('price_band_cap');
  const [ovrOldVal, setOvrOldVal] = useState('');
  const [ovrNewVal, setOvrNewVal] = useState('');
  const [ovrReviewer, setOvrReviewer] = useState('dcm_head_reviewer');
  const [ovrRationale, setOvrRationale] = useState('');
  const [creatingOvr, setCreatingOvr] = useState(false);

  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const openExceptions = exceptions.filter((e) => e.status === 'OPEN');
  const resolvedExceptions = exceptions.filter((e) => e.status === 'RESOLVED');
  const activeExc = exceptions.find((e) => e.id === selectedExcId) ?? openExceptions[0] ?? null;

  const excSummary = workbench?.exception_summary;
  const conflictGroups = excSummary?.conflict_groups ?? [];
  const missingCritical = excSummary?.missing_fields_breakdown?.critical ?? [];
  const missingNonCritical = excSummary?.missing_fields_breakdown?.non_critical ?? [];
  const staleSnapshots = excSummary?.stale_snapshots ?? [];
  const lowConfOcr = excSummary?.low_confidence_ocr ?? [];
  const stubNegFlags = excSummary?.stub_and_negative_calc_flags ?? [];
  const policyNonPass = excSummary?.policy_non_pass_items ?? [];

  function prefillFromException(exc: ExceptionItem) {
    setSelectedExcId(exc.id);
    const det = exc.details ?? {};
    if (exc.category === 'SOURCE_CONFLICT') {
      const values = (det.values as Array<{ value?: unknown }>) ?? [];
      const conflictField =
        typeof det.conflict_key === 'string' ? det.conflict_key.split('|')[0] : 'conflict';
      setResValue(values[0]?.value !== undefined ? String(values[0].value) : '');
      setResCreateOverride(true);
      setResRationale(`Resolved ${conflictField} in favor of Tier 1 RHP authority.`);
    } else if (exc.category === 'LOW_CONFIDENCE_OCR') {
      setResValue('CONFIRMED');
      setResCreateOverride(true);
      setResRationale('Verified OCR numeric tokens directly against scanned source page.');
    } else {
      setResValue('');
      setResCreateOverride(false);
      setResRationale('Reviewed and documented in IC exception register.');
    }
  }

  async function handleResolveSubmit(e: FormEvent) {
    e.preventDefault();
    if (!activeExc || !resReviewer.trim() || !resRationale.trim()) return;
    setResolving(true);
    setActionMsg(null);
    try {
      const det = activeExc.details ?? {};
      const conflictField =
        typeof det.conflict_key === 'string' ? det.conflict_key.split('|')[0] : undefined;
      const fieldName =
        activeExc.category === 'LOW_CONFIDENCE_OCR'
          ? 'ALL'
          : typeof det.field === 'string'
            ? det.field
            : conflictField ?? activeExc.category;
      await onResolveException({
        exceptionId: activeExc.id,
        reviewer: resReviewer.trim(),
        rationale: resRationale.trim(),
        chosen_value: resValue.trim() || undefined,
        override_field: fieldName,
        override_target_type:
          activeExc.category === 'LOW_CONFIDENCE_OCR' ? 'policy_threshold' : 'exception_resolution',
        create_override: resCreateOverride,
      });
      setActionMsg(
        `Exception resolved (${activeExc.category}). Case version updated for v(n+1) deliverable regeneration.`,
      );
      setSelectedExcId(null);
    } catch (err) {
      setActionMsg(`Resolve failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setResolving(false);
    }
  }

  async function handleOverrideSubmit(e: FormEvent) {
    e.preventDefault();
    if (!ovrField.trim() || !ovrReviewer.trim() || !ovrRationale.trim()) return;
    setCreatingOvr(true);
    setActionMsg(null);
    try {
      const targetDoc = documents[0]?.doc_id ?? workbench?.case_id ?? 'case';
      await onCreateOverride({
        target_type: ovrTargetType,
        target_id: targetDoc,
        field: ovrField.trim(),
        old_value: ovrOldVal.trim() || undefined,
        new_value: ovrNewVal.trim() || undefined,
        reviewer: ovrReviewer.trim(),
        rationale: ovrRationale.trim(),
      });
      setOvrRationale('');
      setActionMsg(
        `Override recorded on '${ovrField}'. Case bumped to next version; click Regenerate Deliverables.`,
      );
    } catch (err) {
      setActionMsg(`Override failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCreatingOvr(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Banner */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <AlertOctagon className="h-4 w-4 text-rose-700" />
              Invariant 4 · Human Exception Register &amp; Non-Destructive Override Queue
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Ingested source records are never mutated. Resolving conflicts or editing fields
              creates an immutable <code>Override</code> row and bumps{' '}
              <code>CaseFile.version</code> for <strong>v(n+1)</strong> deliverable regeneration.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void onRegenerateDeliverables()}
            className="inline-flex items-center gap-1.5 rounded bg-[#0f2744] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5 text-[#f3cb78]" />
            Regenerate Deliverables (v{workbench?.version ?? 1})
          </button>
        </div>

        {actionMsg && (
          <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
            {actionMsg}
          </div>
        )}
      </div>

      {/* Four Conflict Groups & Reference Anomalies (Always Visible; UNRESOLVED Unless Reviewer Acts With Rationale) */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <AlertTriangle className="h-4 w-4 text-amber-700" />
              Source Conflict Groups &amp; Reference Anomalies ({conflictGroups.length})
            </h3>
            <p className="mt-0.5 text-xs text-slate-600">
              All four conflict groups remain visible and <strong>UNRESOLVED</strong> until a human
              reviewer records an explicit resolution rationale (original records are never
              overwritten).
            </p>
          </div>
        </div>

        {conflictGroups.length === 0 ? (
          <p className="text-xs text-slate-500">
            Run <strong>Scan 6-Tier Conflicts</strong> in Tab 1 to inspect detected source
            conflict groups.
          </p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {conflictGroups.map((cg) => {
              const matchingExc = exceptions.find((e) => e.id === cg.exception_id);
              return (
                <div
                  key={cg.exception_id}
                  className={`rounded-md border p-3 text-xs ${
                    cg.unresolved
                      ? 'border-amber-300 bg-amber-50/40'
                      : 'border-emerald-300 bg-emerald-50/30'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-mono text-[11px] font-bold text-slate-900">
                      {cg.conflict_group}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge label={cg.severity} />
                      <StatusBadge
                        label={cg.unresolved ? 'UNRESOLVED' : 'RESOLVED'}
                        tone={cg.unresolved ? 'OPEN' : 'RESOLVED'}
                      />
                    </div>
                  </div>
                  <p className="mt-1 font-semibold text-slate-800">{cg.label}</p>
                  <p className="mt-1 text-[11px] text-slate-700">{cg.description}</p>
                  {cg.resolution_rationale ? (
                    <p className="mt-1.5 text-[11px] text-emerald-800">
                      <strong>Resolved by {cg.resolved_by ?? 'reviewer'}:</strong>{' '}
                      {cg.resolution_rationale}
                    </p>
                  ) : (
                    matchingExc &&
                    matchingExc.status === 'OPEN' && (
                      <button
                        type="button"
                        onClick={() => prefillFromException(matchingExc)}
                        className="mt-2 rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0f2744] hover:bg-slate-100 cursor-pointer"
                      >
                        Select to Resolve With Rationale
                      </button>
                    )
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Categorized Governance Exceptions: Missing, Stale, OCR, Stub Guards & Policy Non-Pass */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3 text-xs">
        <div className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-slate-900">Missing Fields (Critical vs Non-Critical)</h4>
            <StatusBadge
              label={`${missingCritical.length} CRIT / ${missingNonCritical.length} NON-CRIT`}
              tone={missingCritical.length > 0 ? 'CRITICAL' : 'PASS'}
            />
          </div>
          {missingCritical.length + missingNonCritical.length === 0 ? (
            <p className="text-slate-500">No missing field exceptions logged.</p>
          ) : (
            <ul className="space-y-1 max-h-40 overflow-y-auto">
              {[...missingCritical, ...missingNonCritical].map((m, idx) => (
                <li key={idx} className="rounded border border-slate-200 bg-slate-50 p-2">
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono font-semibold text-slate-900">
                      {String(m.field ?? 'field')}
                    </span>
                    <StatusBadge label={String(m.severity ?? 'NON_CRITICAL')} />
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-600">{String(m.description ?? '')}</p>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2">
          <div className="flex items-center justify-between">
            <h4 className="inline-flex items-center gap-1 font-bold text-slate-900">
              <Clock className="h-3.5 w-3.5 text-amber-700" />
              Stale Snapshots (Retrieval Timestamp)
            </h4>
            <StatusBadge
              label={`${staleSnapshots.length} STALE`}
              tone={staleSnapshots.length > 0 ? 'STALE' : 'FRESH'}
            />
          </div>
          {staleSnapshots.length === 0 ? (
            <p className="text-slate-500">No stale (&gt;24h) Tier 5 market snapshots detected.</p>
          ) : (
            <ul className="space-y-1.5 max-h-40 overflow-y-auto">
              {staleSnapshots.map((s, idx) => (
                <li key={idx} className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-950">
                  <div className="font-semibold">{String(s.filename ?? 'Snapshot')}</div>
                  <div className="font-mono text-[10px]">
                    Retrieval TS: {String(s.retrieval_ts ?? 'MISSING')} — Warning: stale snapshot (&gt;24h)
                  </div>
                  {Boolean(s.non_reliance_caveat) && (
                    <p className="mt-0.5 text-[11px]">{String(s.non_reliance_caveat)}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-slate-900">Low-Confidence / Scanned OCR Excerpts</h4>
            <StatusBadge
              label={`${lowConfOcr.length} OCR`}
              tone={lowConfOcr.length > 0 ? 'MANUAL_REVIEW' : 'PASS'}
            />
          </div>
          {lowConfOcr.length === 0 ? (
            <p className="text-slate-500">No low-confidence or scanned OCR alerts logged.</p>
          ) : (
            <ul className="space-y-1.5 max-h-40 overflow-y-auto">
              {lowConfOcr.map((oc, idx) => {
                const matchedDoc =
                  documents.find((d) => d.doc_id === oc.doc_id) ??
                  documents.find((d) => d.filename === oc.source_file);
                const pageNum =
                  Array.isArray(oc.ocr_pages) && oc.ocr_pages.length > 0
                    ? oc.ocr_pages[0]
                    : Number(String(oc.page_or_section ?? '').match(/\d+/)?.[0] ?? 1);
                return (
                  <li key={idx} className="rounded border border-slate-200 bg-slate-50 p-2">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-slate-900 truncate">
                        {oc.source_file ?? 'Document'} ({oc.page_or_section ?? 'p.1'})
                      </span>
                      {matchedDoc && matchedDoc.filename.toLowerCase().endsWith('.pdf') && onInspectDocPage && (
                        <button
                          type="button"
                          onClick={() => onInspectDocPage(matchedDoc.doc_id, pageNum)}
                          className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-300 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-[#0f2744] hover:bg-slate-100 cursor-pointer"
                        >
                          <FileSearch className="h-3 w-3" />
                          Page Image
                        </button>
                      )}
                    </div>
                    {oc.raw_excerpt && (
                      <p className="mt-0.5 italic text-[11px] text-slate-700 line-clamp-2">
                        &ldquo;{oc.raw_excerpt}&rdquo;
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2 md:col-span-1">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-slate-900">Stub &amp; Negative-Denominator Guards</h4>
            <StatusBadge
              label={`${stubNegFlags.length} GUARDED`}
              tone={stubNegFlags.length > 0 ? 'MANUAL_REVIEW' : 'PASS'}
            />
          </div>
          {stubNegFlags.length === 0 ? (
            <p className="text-slate-500">No unsupported stub or negative denominator flags.</p>
          ) : (
            <ul className="space-y-1 max-h-40 overflow-y-auto">
              {stubNegFlags.map((sg, idx) => (
                <li key={idx} className="rounded border border-slate-200 bg-slate-50 p-2">
                  <div className="font-mono text-[11px] font-semibold text-slate-900">
                    {String(sg.kind ?? 'GUARD')} · {String(sg.period ?? sg.metric ?? sg.flag ?? '')}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-600">
                    {String(sg.guard ?? sg.detail ?? '')}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2 md:col-span-2">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-slate-900">
              Policy Breached / Conditional / Manual Review Items
            </h4>
            <StatusBadge
              label={`${policyNonPass.length} FLAGGED`}
              tone={policyNonPass.length > 0 ? 'MANUAL_REVIEW' : 'PASS'}
            />
          </div>
          {policyNonPass.length === 0 ? (
            <p className="text-slate-500">No Breached, Conditional, or Manual Review policy items.</p>
          ) : (
            <div className="max-h-40 overflow-y-auto space-y-1.5">
              {policyNonPass.map((pi, idx) => (
                <div key={idx} className="rounded border border-slate-200 bg-slate-50 p-2">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-slate-900">
                      {pi.id} — {pi.title}
                    </span>
                    <StatusBadge label={pi.status_label} tone={pi.status} />
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-600">
                    {pi.clause_citation} · Threshold: {pi.threshold} · Observed: {pi.observed}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-700">{pi.reason}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Escalated Claims Notice (never silently promoted to VERIFIED) */}
      {(workbench?.escalated_claims.length ?? 0) > 0 && (
        <div className="rounded-lg border border-rose-300 bg-rose-50 p-4 text-xs text-rose-950">
          <div className="flex items-center gap-2 font-bold">
            <ShieldAlert className="h-4 w-4 text-rose-700" />
            ESCALATED Claims Blocked From Deliverable Ground Truth (
            {workbench?.escalated_claims.length})
          </div>
          <ul className="mt-2 space-y-1.5">
            {workbench?.escalated_claims.map((ec) => (
              <li key={ec.id} className="rounded border border-rose-200 bg-white p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-slate-800">{ec.owner_agent}</span>
                  <StatusBadge label="ESCALATED" />
                </div>
                <p className="mt-1 font-medium text-slate-900">{ec.statement}</p>
                {ec.failure_reason && (
                  <p className="mt-0.5 text-[11px] text-rose-800">Reason: {ec.failure_reason}</p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Split Exception Register + Resolution Form */}
      <div className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-slate-200 bg-white shadow-2xs lg:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h3 className="text-sm font-bold text-slate-900">
              Exception Register ({openExceptions.length} Open · {resolvedExceptions.length}{' '}
              Resolved)
            </h3>
          </div>

          {exceptions.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No exceptions logged yet for this case.
            </div>
          ) : (
            <div className="max-h-[460px] divide-y divide-slate-200 overflow-y-auto">
              {exceptions.map((exc) => {
                const isSelected = activeExc?.id === exc.id;
                return (
                  <div
                    key={exc.id}
                    className={`p-3.5 text-xs ${isSelected ? 'bg-amber-50/60' : 'hover:bg-slate-50'}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge label={exc.category} tone={exc.severity} />
                        <StatusBadge label={exc.severity} />
                        <StatusBadge label={exc.status} />
                      </div>
                      {exc.status === 'OPEN' && (
                        <button
                          type="button"
                          onClick={() => prefillFromException(exc)}
                          className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-[#0f2744] hover:bg-slate-100 cursor-pointer"
                        >
                          Resolve / Override
                        </button>
                      )}
                    </div>
                    <p className="mt-1.5 font-medium text-slate-900">{exc.description}</p>
                    {exc.details && Object.keys(exc.details).length > 0 && (
                      <pre className="mt-1.5 overflow-x-auto rounded bg-slate-100 p-2 font-mono text-[10px] text-slate-700">
                        {JSON.stringify(exc.details, null, 2)}
                      </pre>
                    )}
                    {exc.resolution && (
                      <div className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-emerald-800">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Resolved by <strong>{exc.resolved_by}</strong>: {exc.resolution}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Resolve Selected Exception OR Record Field Override */}
        <div className="space-y-4 lg:col-span-5">
          <form
            onSubmit={handleResolveSubmit}
            className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs text-xs space-y-3"
          >
            <h3 className="text-sm font-bold text-slate-900">
              Resolve Open Exception {activeExc ? `(${activeExc.category})` : ''}
            </h3>
            {!activeExc || activeExc.status !== 'OPEN' ? (
              <p className="text-slate-500">
                Select an <strong>OPEN</strong> exception on the left to record a conflict
                resolution or human confirmation.
              </p>
            ) : (
              <>
                <p className="rounded border border-slate-200 bg-slate-50 p-2 text-slate-800">
                  {activeExc.description}
                </p>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600">
                    Reviewer ID *
                  </label>
                  <input
                    required
                    value={resReviewer}
                    onChange={(e) => setResReviewer(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600">
                    Chosen / Confirmed Value (optional, triggers Override)
                  </label>
                  <input
                    placeholder="e.g. 480 or CONFIRMED"
                    value={resValue}
                    onChange={(e) => setResValue(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600">
                    Mandatory Resolution Rationale *
                  </label>
                  <textarea
                    required
                    rows={2}
                    value={resRationale}
                    onChange={(e) => setResRationale(e.target.value)}
                    placeholder="Explain basis against RHP / signed policy PDF..."
                    className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <label className="inline-flex items-center gap-2 text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={resCreateOverride}
                    onChange={(e) => setResCreateOverride(e.target.checked)}
                  />
                  Record Override &amp; bump case version to v(n+1)
                </label>
                <button
                  type="submit"
                  disabled={resolving}
                  className="w-full rounded bg-emerald-700 px-3 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
                >
                  {resolving ? 'Resolving...' : 'Commit Exception Resolution'}
                </button>
              </>
            )}
          </form>

          {/* Direct Human Override Form */}
          <form
            onSubmit={handleOverrideSubmit}
            className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs text-xs space-y-2.5"
          >
            <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Edit3 className="h-4 w-4 text-[#0f2744]" />
              Record Direct Value Override (Triggers v(n+1))
            </h3>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">
                  Target Type
                </label>
                <select
                  value={ovrTargetType}
                  onChange={(e) => setOvrTargetType(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                >
                  <option value="fact_field">fact_field</option>
                  <option value="policy_threshold">policy_threshold</option>
                  <option value="claim_value">claim_value</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Field Key *</label>
                <input
                  required
                  value={ovrField}
                  onChange={(e) => setOvrField(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Old Value</label>
                <input
                  value={ovrOldVal}
                  onChange={(e) => setOvrOldVal(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">New Value</label>
                <input
                  value={ovrNewVal}
                  onChange={(e) => setOvrNewVal(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
                />
              </div>
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">Reviewer ID *</label>
              <input
                required
                value={ovrReviewer}
                onChange={(e) => setOvrReviewer(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Mandatory Rationale *
              </label>
              <input
                required
                placeholder="Reason for manual override..."
                value={ovrRationale}
                onChange={(e) => setOvrRationale(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2 py-1.5"
              />
            </div>
            <button
              type="submit"
              disabled={creatingOvr}
              className="w-full rounded bg-[#0f2744] px-3 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
            >
              {creatingOvr ? 'Recording...' : 'Record Human Override'}
            </button>
          </form>
        </div>
      </div>

      {/* Override History Table */}
      <div className="rounded-lg border border-slate-200 bg-white shadow-2xs">
        <div className="border-b border-slate-200 px-4 py-3">
          <h3 className="text-sm font-bold text-slate-900">
            Immutable Human Override History ({overrides.length})
          </h3>
        </div>
        {overrides.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-500">
            No overrides recorded yet. All values remain straight from verified source extraction.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-2">Version</th>
                  <th className="px-4 py-2">Target / Field</th>
                  <th className="px-4 py-2">Old → New</th>
                  <th className="px-4 py-2">Reviewer</th>
                  <th className="px-4 py-2">Rationale</th>
                  <th className="px-4 py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {overrides.map((o) => (
                  <tr key={o.id}>
                    <td className="px-4 py-2.5 font-mono font-bold">v{o.version}</td>
                    <td className="px-4 py-2.5">
                      <span className="font-mono font-semibold text-slate-900">{o.field}</span>
                      <span className="ml-1.5 text-[11px] text-slate-500">({o.target_type})</span>
                    </td>
                    <td className="px-4 py-2.5 font-mono">
                      <span className="text-slate-500">{o.old_value ?? '—'}</span> →{' '}
                      <span className="font-bold text-purple-800">{o.new_value ?? '—'}</span>
                    </td>
                    <td className="px-4 py-2.5 font-medium">{o.reviewer}</td>
                    <td className="px-4 py-2.5 text-slate-700">{o.rationale}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                      {o.timestamp.slice(0, 19)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
