import { useState, type FormEvent } from 'react';
import {
  CheckSquare,
  Clock,
  Download,
  FileSpreadsheet,
  FileText,
  History,
  Layers,
  Scale,
  ShieldAlert,
} from 'lucide-react';
import type { AuditEventItem, WorkbenchSummary } from '../../types/drishti';
import { StatusBadge } from '../Badges';

interface DeliverablesAuditTabProps {
  caseId: string;
  workbench: WorkbenchSummary | null;
  auditEvents: AuditEventItem[];
  onGenerateDeliverables: () => Promise<void>;
  onSignOff: (payload: {
    reviewer: string;
    decision: 'APPROVED_FOR_COMMITTEE' | 'CONDITIONAL_HOLD' | 'DECLINED';
    rationale: string;
  }) => Promise<void>;
}

export function DeliverablesAuditTab({
  caseId,
  workbench,
  auditEvents,
  onGenerateDeliverables,
  onSignOff,
}: DeliverablesAuditTabProps) {
  const [generating, setGenerating] = useState(false);
  const [genMsg, setGenMsg] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState('ic_chair_vikram');
  const [decision, setDecision] = useState<'APPROVED_FOR_COMMITTEE' | 'CONDITIONAL_HOLD' | 'DECLINED'>(
    'APPROVED_FOR_COMMITTEE',
  );
  const [rationale, setRationale] = useState('');
  const [signingOff, setSigningOff] = useState(false);
  const [signOffMsg, setSignOffMsg] = useState<string | null>(null);
  const [eventFilter, setEventFilter] = useState('');

  const versionLabel = workbench?.version_label ?? 'v1';

  const links = workbench?.deliverables ?? {
    excel: `/api/cases/${caseId}/deliverables/excel`,
    ic_note_docx: `/api/cases/${caseId}/deliverables/ic-note.docx`,
    ic_note_pdf: `/api/cases/${caseId}/deliverables/ic-note.pdf`,
    exceptions_json: `/api/cases/${caseId}/deliverables/exceptions?format=json`,
    exceptions_xlsx: `/api/cases/${caseId}/deliverables/exceptions?format=xlsx`,
    exceptions_pdf: `/api/cases/${caseId}/deliverables/exceptions.pdf`,
    audit_json: `/api/cases/${caseId}/deliverables/audit?format=json`,
    audit_csv: `/api/cases/${caseId}/deliverables/audit?format=csv`,
  };

  async function handleGenerate() {
    setGenerating(true);
    setGenMsg(null);
    try {
      await onGenerateDeliverables();
      setGenMsg(
        `Generated & snapshotted all 4 deliverable families for ${versionLabel} on disk.`,
      );
    } catch (err) {
      setGenMsg(`Generation failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setGenerating(false);
    }
  }

  async function handleSignOff(e: FormEvent) {
    e.preventDefault();
    if (!reviewer.trim() || !rationale.trim()) return;
    setSigningOff(true);
    setSignOffMsg(null);
    try {
      await onSignOff({
        reviewer: reviewer.trim(),
        decision,
        rationale: rationale.trim(),
      });
      setSignOffMsg(`Human sign-off '${decision}' recorded in immutable audit trail.`);
      setRationale('');
    } catch (err) {
      setSignOffMsg(`Sign-off failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSigningOff(false);
    }
  }

  const filteredEvents = auditEvents.filter((ev) =>
    eventFilter.trim()
      ? ev.event_type.toLowerCase().includes(eventFilter.toLowerCase()) ||
        ev.actor.toLowerCase().includes(eventFilter.toLowerCase())
      : true,
  );

  return (
    <div className="space-y-6">
      {/* Deliverables Header & One-Click Snapshots */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Layers className="h-4 w-4 text-[#0f2744]" />
              Layer 4 · Version-Stamped Deliverables ({versionLabel}) &amp; Human Governance
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Strictly consumes <strong>VERIFIED</strong> claims plus approved human{' '}
              <strong>Overrides</strong>. Preserves <code>MANUAL_REVIEW</code>,{' '}
              <code>ESCALATED</code>, and <code>MISSING_FIELD</code> markers without fabrication.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleGenerate()}
            disabled={generating}
            className="inline-flex items-center gap-1.5 rounded bg-[#0f2744] px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5 text-[#f3cb78]" />
            {generating ? 'Generating Bundle...' : `Snapshot All Deliverables (${versionLabel})`}
          </button>
        </div>

        {genMsg && (
          <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
            {genMsg}
          </div>
        )}

        {/* Provenance Tag Legend */}
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-[11px]">
          <span className="font-bold uppercase tracking-wide text-slate-700">
            Deliverable Provenance Labels:
          </span>
          <StatusBadge label="[Verified Fact]" tone="EXTRACTED" />
          <StatusBadge label="[System Calculation]" tone="CALCULATED" />
          <StatusBadge label="[AI Narrative]" tone="AI_SYNTHESIS" />
          <StatusBadge label="[Reviewer Judgement]" tone="OVERRIDE" />
        </div>

        {/* 4 Downloadable Deliverable Cards */}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between">
                <FileSpreadsheet className="h-5 w-5 text-emerald-700" />
                <StatusBadge label={versionLabel} tone="CALCULATED" />
              </div>
              <h3 className="mt-2 font-bold text-slate-900">1. Tonbo_IPO_Working.xlsx</h3>
              <p className="mt-1 text-[11px] text-slate-600">
                8-tab openpyxl workbook with live Excel formulas, provenance color coding &amp; N/A
                handling.
              </p>
            </div>
            <a
              href={links.excel}
              download
              className="mt-3 inline-flex items-center justify-center gap-1.5 rounded bg-emerald-700 px-3 py-1.5 font-semibold text-white hover:bg-emerald-800"
            >
              <Download className="h-3.5 w-3.5" />
              Download .xlsx
            </a>
          </div>

          <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between">
                <FileText className="h-5 w-5 text-sky-700" />
                <StatusBadge label={versionLabel} tone="EXTRACTED" />
              </div>
              <h3 className="mt-2 font-bold text-slate-900">2. Tonbo_IC_Note_Draft (.docx / .pdf)</h3>
              <p className="mt-1 text-[11px] text-slate-600">
                11-section institutional IC memo with inline citations, tags, verbatim dissent &amp;
                sign-off block.
              </p>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <a
                href={links.ic_note_docx}
                download
                className="inline-flex items-center justify-center gap-1 rounded bg-[#0f2744] px-2.5 py-1.5 font-semibold text-white hover:bg-slate-800"
              >
                <Download className="h-3 w-3" />
                .DOCX
              </a>
              <a
                href={links.ic_note_pdf}
                download
                className="inline-flex items-center justify-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-800 hover:bg-slate-100"
              >
                <Download className="h-3 w-3" />
                .PDF
              </a>
            </div>
          </div>

          <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between">
                <ShieldAlert className="h-5 w-5 text-amber-700" />
                <StatusBadge
                  label={`${workbench?.open_exceptions_count ?? 0} OPEN`}
                  tone={(workbench?.open_exceptions_count ?? 0) > 0 ? 'MANUAL_REVIEW' : 'VERIFIED'}
                />
              </div>
              <h3 className="mt-2 font-bold text-slate-900">3. Tonbo_Exception_Report (.xlsx / .pdf)</h3>
              <p className="mt-1 text-[11px] text-slate-600">
                Categorized missing fields, source conflicts, stale snapshots, OCR alerts &amp;
                escalations.
              </p>
            </div>
            <div className="mt-3 grid grid-cols-3 gap-2">
              <a
                href={links.exceptions_xlsx}
                download
                className="inline-flex items-center justify-center gap-1 rounded bg-amber-700 px-2 py-1.5 font-semibold text-white hover:bg-amber-800"
              >
                <Download className="h-3 w-3" />
                .XLSX
              </a>
              <a
                href={links.exceptions_pdf ?? `/api/cases/${caseId}/deliverables/exceptions.pdf`}
                download
                className="inline-flex items-center justify-center gap-1 rounded border border-amber-700 bg-white px-2 py-1.5 font-semibold text-amber-800 hover:bg-amber-50"
              >
                <Download className="h-3 w-3" />
                .PDF
              </a>
              <a
                href={links.exceptions_json}
                download
                className="inline-flex items-center justify-center gap-1 rounded border border-slate-300 bg-white px-2 py-1.5 font-semibold text-slate-800 hover:bg-slate-100"
              >
                <Download className="h-3 w-3" />
                .JSON
              </a>
            </div>
          </div>

          <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between">
                <History className="h-5 w-5 text-purple-700" />
                <StatusBadge label={`${auditEvents.length} EVENTS`} tone="OVERRIDE" />
              </div>
              <h3 className="mt-2 font-bold text-slate-900">4. Tonbo_Audit_Trail (.json / .csv)</h3>
              <p className="mt-1 text-[11px] text-slate-600">
                Chronological log of agent verdicts, overrides, old/new values &amp; sign-off
                decisions.
              </p>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <a
                href={links.audit_csv}
                download
                className="inline-flex items-center justify-center gap-1 rounded bg-purple-800 px-2.5 py-1.5 font-semibold text-white hover:bg-purple-900"
              >
                <Download className="h-3 w-3" />
                .CSV
              </a>
              <a
                href={links.audit_json}
                download
                className="inline-flex items-center justify-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-800 hover:bg-slate-100"
              >
                <Download className="h-3 w-3" />
                .JSON
              </a>
            </div>
          </div>
        </div>
      </div>

      {/* Tier 5 GMP Timestamp/Caveat + Approval Routing Strip */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-amber-300 bg-amber-50/60 p-4 text-xs space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="inline-flex items-center gap-1.5 font-bold text-amber-950">
              <Clock className="h-4 w-4 text-amber-700" />
              Tier 5 Public Market Indicators (GMP &amp; Subscription)
            </h3>
            <StatusBadge
              label={workbench?.market_snapshot?.is_stale ? 'STALE SNAPSHOT' : 'CONTEXTUAL ONLY'}
              tone="STALE"
            />
          </div>
          {workbench?.market_snapshot ? (
            <>
              <div className="grid gap-2 sm:grid-cols-2 text-amber-950 tabular-nums">
                <div>
                  <strong>GMP:</strong>{' '}
                  {workbench.market_snapshot.gmp_inr !== null &&
                  workbench.market_snapshot.gmp_inr !== undefined
                    ? `₹${workbench.market_snapshot.gmp_inr.toFixed(2)} (${workbench.market_snapshot.gmp_pct?.toFixed(2) ?? 'N/A'}%)`
                    : 'N/A (No numeric GMP extracted)'}
                </div>
                <div>
                  <strong>Source:</strong> {workbench.market_snapshot.source ?? 'Tier 5 Public Snapshot'}
                </div>
                <div className="sm:col-span-2 font-mono text-[11px]">
                  <strong>Retrieval Timestamp:</strong>{' '}
                  {workbench.market_snapshot.retrieval_ts ?? 'MISSING_TS'}
                </div>
              </div>
              <p className="rounded border border-amber-300 bg-white/80 p-2 text-[11px] text-amber-950">
                <strong>Non-Reliance Caveat:</strong>{' '}
                {workbench.market_snapshot.non_reliance_caveat ??
                  'Unofficial secondary market indicator — strictly contextual, not primary valuation proof.'}
              </p>
            </>
          ) : (
            <p className="text-amber-900">
              No Tier 5 public market snapshot ingested yet (N/A).
            </p>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4 text-xs space-y-1.5 shadow-2xs">
          <div className="flex items-center justify-between gap-2">
            <h3 className="inline-flex items-center gap-1.5 font-bold text-slate-900">
              <Scale className="h-4 w-4 text-[#0f2744]" />
              IC Governance &amp; Approval Routing ({workbench?.policy_report?.issue_mode ?? 'MAINBOARD'})
            </h3>
            {workbench?.policy_overall_status && (
              <StatusBadge label={workbench.policy_overall_status} />
            )}
          </div>
          <p className="font-semibold text-[#0f2744]">
            {workbench?.policy_report?.approval_routing?.routing_summary ??
              'IPO Committee -> CFO (including CFO approval with deviations, or any two IC members in the CFO\'s absence)'}
          </p>
          <p className="text-[11px] text-slate-700">
            {workbench?.policy_report?.approval_routing?.deviation_power ??
              'CFO holds full powers to approve IPO with deviations on recommendations of IPO Committee; in the absence of CFO, any two IC members.'}
          </p>
          <p className="rounded border border-slate-200 bg-slate-50 p-2 text-[11px] font-medium text-slate-800">
            DRISHTI provides decision support only — zero automated final investment approval or
            execution occurs anywhere in the platform.
          </p>
        </div>
      </div>

      {/* Final Human Sign-Off Block + Live Audit Trail */}
      <div className="grid gap-4 lg:grid-cols-12">
        <form
          onSubmit={handleSignOff}
          className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs text-xs space-y-3 lg:col-span-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <CheckSquare className="h-4 w-4 text-[#0f2744]" />
              Final Human IC Sign-Off
            </h3>
            {workbench && <StatusBadge label={workbench.case_status} />}
          </div>
          <p className="rounded border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
            <strong>Governance Invariant:</strong> DRISHTI is strictly decision-support and makes
            zero automated investment decisions.
          </p>

          {signOffMsg && (
            <div className="rounded border border-emerald-200 bg-emerald-50 p-2 text-emerald-900">
              {signOffMsg}
            </div>
          )}

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-600">
              Committee Signatory *
            </label>
            <input
              required
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-600">
              Committee Decision *
            </label>
            <select
              value={decision}
              onChange={(e) => setDecision(e.target.value as typeof decision)}
              className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
            >
              <option value="APPROVED_FOR_COMMITTEE">APPROVED_FOR_COMMITTEE</option>
              <option value="CONDITIONAL_HOLD">CONDITIONAL_HOLD</option>
              <option value="DECLINED">DECLINED</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase text-slate-600">
              Sign-Off Rationale *
            </label>
            <textarea
              required
              rows={3}
              placeholder="Document review checks, policy confirmations, and IC conditions..."
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5"
            />
          </div>

          <button
            type="submit"
            disabled={signingOff}
            className="w-full rounded bg-[#0f2744] px-3 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
          >
            {signingOff ? 'Recording Sign-Off...' : `Record Sign-Off (${versionLabel})`}
          </button>
        </form>

        {/* Chronological Immutable Audit Trail */}
        <div className="rounded-lg border border-slate-200 bg-white shadow-2xs lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
            <h3 className="text-sm font-bold text-slate-900">
              Append-Only Chronological Audit Log ({filteredEvents.length} Events)
            </h3>
            <input
              type="search"
              placeholder="Filter event_type or actor..."
              value={eventFilter}
              onChange={(e) => setEventFilter(e.target.value)}
              className="w-56 rounded border border-slate-300 px-2.5 py-1 text-xs"
            />
          </div>

          <div className="max-h-[430px] overflow-y-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">Timestamp</th>
                  <th className="px-3 py-2">Actor</th>
                  <th className="px-3 py-2">Event Type</th>
                  <th className="px-3 py-2">Payload</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {filteredEvents.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-mono text-slate-500">{ev.id}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                      {ev.ts.slice(0, 19)}
                    </td>
                    <td className="px-3 py-2 font-medium text-slate-900">{ev.actor}</td>
                    <td className="px-3 py-2">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-800">
                        {ev.event_type}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px] text-slate-600 max-w-sm truncate">
                      {JSON.stringify(ev.payload)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
