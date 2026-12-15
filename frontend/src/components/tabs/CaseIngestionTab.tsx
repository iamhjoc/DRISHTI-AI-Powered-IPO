import { useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  DatabaseZap,
  FileSearch,
  FileText,
  Lock,
  ScanSearch,
  Upload,
} from 'lucide-react';
import type { DocumentItem, ExceptionItem, FactItem } from '../../types/drishti';
import { StatusBadge, TIER_NAMES } from '../Badges';

interface CaseIngestionTabProps {
  caseId: string;
  documents: DocumentItem[];
  facts: FactItem[];
  exceptions: ExceptionItem[];
  rbacMasked: boolean;
  onLoadTonboFixture: () => Promise<void>;
  onScanConflicts: () => Promise<void>;
  onUploadDocument: (payload: {
    file: File;
    source_tier: number;
    source_owner?: string;
    confidentiality_level?: string;
    version_date?: string;
    retrieval_ts?: string;
  }) => Promise<void>;
  onInspectDocument: (doc: DocumentItem) => void;
}

const HIERARCHY_TIERS = [
  { tier: 1, title: 'Tier 1: Red Herring Prospectus (RHP)', desc: 'Primary legal authority for offer, financials, objects & risks.' },
  { tier: 2, title: 'Tier 2: Exchange / Issuer / LM Filings', desc: 'NSE Issue Info, Post-Anchor Parameters, Rating Rationales.' },
  { tier: 3, title: 'Tier 3: Anchor Intimation Letter', desc: 'Anchor investor bidding date & allocation parameters.' },
  { tier: 4, title: 'Tier 4: AU Bank Investment Policy', desc: 'Internal 7-rule mandate & exposure limits (scanned OCR gated).' },
  { tier: 5, title: 'Tier 5: Approved Public Snapshots', desc: 'Timestamped NSE / Chittorgarh / InvestorGain feeds (24h window).' },
  { tier: 6, title: 'Tier 6: Prior Notes (Format Only)', desc: 'Reference templates only — never overrides Tier 1–5 facts.' },
];

export function CaseIngestionTab({
  documents,
  facts,
  exceptions,
  rbacMasked,
  onLoadTonboFixture,
  onScanConflicts,
  onUploadDocument,
  onInspectDocument,
}: CaseIngestionTabProps) {
  const [file, setFile] = useState<File | null>(null);
  const [tier, setTier] = useState<number>(1);
  const [owner, setOwner] = useState('');
  const [confLevel, setConfLevel] = useState('INTERNAL');
  const [versionDate, setVersionDate] = useState('2026-09-25');
  const [retrievalTs, setRetrievalTs] = useState('');
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const conflictCount = exceptions.filter(
    (e) => e.category === 'SOURCE_CONFLICT' && e.status === 'OPEN',
  ).length;
  const staleCount = documents.filter((d) => d.is_stale).length;

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusyAction('upload');
    setStatusMsg(null);
    try {
      await onUploadDocument({
        file,
        source_tier: tier,
        source_owner: owner.trim() || undefined,
        confidentiality_level: confLevel,
        version_date: versionDate.trim() || undefined,
        retrieval_ts: retrievalTs.trim() || undefined,
      });
      setStatusMsg(`Ingested '${file.name}' into Tier ${tier}.`);
      setFile(null);
    } catch (err) {
      setStatusMsg(`Upload failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleFixture() {
    setBusyAction('fixture');
    setStatusMsg(null);
    try {
      await onLoadTonboFixture();
      setStatusMsg(
        'Loaded 6 Tonbo Imaging synthetic fixture documents (RHP, NSE, Anchor, Scanned Policy, Fresh & Stale Snapshots).',
      );
    } catch (err) {
      setStatusMsg(`Fixture load failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleScan() {
    setBusyAction('scan');
    setStatusMsg(null);
    try {
      await onScanConflicts();
      setStatusMsg('6-Tier source conflict scan completed.');
    } catch (err) {
      setStatusMsg(`Scan failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Action Bar + KPI Strip */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Layer 1 · Ingestion &amp; 6-Tier Source Hierarchy Registry
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                SHA-256 deduplicated document ingestion. Higher-tier conflicts never silently
                overwrite lower tiers — all discrepancies route to the Exception Register.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleFixture()}
                disabled={busyAction !== null}
                className="inline-flex items-center gap-1.5 rounded bg-[#0f2744] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
              >
                <DatabaseZap className="h-3.5 w-3.5 text-[#f3cb78]" />
                {busyAction === 'fixture' ? 'Loading Fixtures...' : 'Load Tonbo Synthetic Dataset'}
              </button>
              <button
                type="button"
                onClick={() => void handleScan()}
                disabled={busyAction !== null || documents.length === 0}
                className="inline-flex items-center gap-1.5 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
              >
                <ScanSearch className="h-3.5 w-3.5" />
                {busyAction === 'scan' ? 'Scanning...' : 'Scan 6-Tier Conflicts'}
              </button>
            </div>
          </div>

          {statusMsg && (
            <div className="mt-3 rounded border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
              {statusMsg}
            </div>
          )}

          {/* Upload Form */}
          <form
            onSubmit={handleUpload}
            className="mt-4 grid gap-3 rounded-md border border-slate-200 bg-slate-50 p-3.5 sm:grid-cols-6"
          >
            <div className="sm:col-span-2">
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Document (PDF / JSON / HTML)
              </label>
              <input
                type="file"
                accept=".pdf,.json,.html,.txt"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1 block w-full text-xs text-slate-700 file:mr-2 file:rounded file:border-0 file:bg-[#0f2744] file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-white hover:file:bg-slate-800"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Source Precedence Tier
              </label>
              <select
                value={tier}
                onChange={(e) => setTier(Number(e.target.value))}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              >
                {Object.entries(TIER_NAMES).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Source Owner
              </label>
              <input
                type="text"
                placeholder="e.g. Issuer/BRLM"
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Confidentiality
              </label>
              <select
                value={confLevel}
                onChange={(e) => setConfLevel(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              >
                <option value="PUBLIC">PUBLIC</option>
                <option value="INTERNAL">INTERNAL</option>
                <option value="RESTRICTED">RESTRICTED</option>
              </select>
            </div>

            <div className="sm:col-span-2">
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Version Date
              </label>
              <input
                type="text"
                placeholder="YYYY-MM-DD"
                value={versionDate}
                onChange={(e) => setVersionDate(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="block text-[11px] font-semibold uppercase text-slate-600">
                Retrieval Timestamp (ISO, Tier 5)
              </label>
              <input
                type="text"
                placeholder="2026-12-15T00:00:00Z"
                value={retrievalTs}
                onChange={(e) => setRetrievalTs(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              />
            </div>

            <div className="flex items-end sm:col-span-2">
              <button
                type="submit"
                disabled={!file || busyAction !== null}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
              >
                <Upload className="h-3.5 w-3.5" />
                {busyAction === 'upload' ? 'Uploading...' : 'Ingest Artifact'}
              </button>
            </div>
          </form>
        </div>

        {/* Summary Metrics & Hierarchy */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
            Ingestion &amp; Hierarchy Summary
          </h3>
          <dl className="mt-3 grid grid-cols-2 gap-2.5 text-xs tabular-nums">
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <dt className="text-[11px] text-slate-500">Registered Artifacts</dt>
              <dd className="mt-0.5 text-lg font-bold text-slate-900">{documents.length}</dd>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <dt className="text-[11px] text-slate-500">Extracted Facts</dt>
              <dd className="mt-0.5 text-lg font-bold text-slate-900">{facts.length}</dd>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <dt className="text-[11px] text-slate-500">Stale Snapshots (&gt;24h)</dt>
              <dd
                className={`mt-0.5 text-lg font-bold ${
                  staleCount > 0 ? 'text-amber-700' : 'text-emerald-700'
                }`}
              >
                {staleCount}
              </dd>
            </div>
            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
              <dt className="text-[11px] text-slate-500">Open Source Conflicts</dt>
              <dd
                className={`mt-0.5 text-lg font-bold ${
                  conflictCount > 0 ? 'text-rose-700' : 'text-emerald-700'
                }`}
              >
                {conflictCount}
              </dd>
            </div>
          </dl>

          <div className="mt-3 space-y-1.5 border-t border-slate-200 pt-3">
            <p className="text-[11px] font-semibold uppercase text-slate-500">
              Strict 6-Tier Authority Order
            </p>
            {HIERARCHY_TIERS.map((h) => {
              const count = documents.filter((d) => d.tier === h.tier).length;
              return (
                <div
                  key={h.tier}
                  className="flex items-center justify-between text-[11px] text-slate-700"
                >
                  <span className="truncate pr-2" title={h.desc}>
                    {h.title}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono font-semibold text-slate-800">
                    {count}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Document Registry Table */}
      <div className="rounded-lg border border-slate-200 bg-white shadow-2xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <h3 className="text-sm font-bold text-slate-900">
            Ingested Document Artifacts &amp; Lineage
          </h3>
          <span className="text-xs text-slate-500">
            Click a PDF row to inspect rendered pages in Tab 3
          </span>
        </div>

        {documents.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No documents ingested for this case yet. Click{' '}
            <strong>Load Tonbo Synthetic Dataset</strong> above or upload a real PDF/JSON artifact.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Tier</th>
                  <th className="px-4 py-2.5">Filename</th>
                  <th className="px-4 py-2.5">Owner / Confidentiality</th>
                  <th className="px-4 py-2.5">Pages / OCR</th>
                  <th className="px-4 py-2.5">Freshness / Staleness</th>
                  <th className="px-4 py-2.5">SHA-256 Checksum</th>
                  <th className="px-4 py-2.5 text-right">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {documents.map((doc) => {
                  const isRestrictedMasked =
                    rbacMasked && doc.confidentiality_level === 'RESTRICTED';
                  const hasOcr = (doc.ocr_pages?.length ?? 0) > 0;
                  const isPdf = doc.filename.toLowerCase().endsWith('.pdf');
                  return (
                    <tr key={doc.doc_id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <span className="rounded bg-[#0f2744] px-2 py-0.5 font-mono text-[11px] font-semibold text-white">
                          T{doc.tier}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2 font-medium text-slate-900">
                          <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                          <span>{doc.filename}</span>
                          {doc.is_synthetic && <StatusBadge label="SYNTHETIC" tone="MANUAL_REVIEW" />}
                        </div>
                        {doc.version_date && (
                          <div className="text-[11px] text-slate-500">
                            Version date: {doc.version_date}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-1.5">
                          <span className="text-slate-800">
                            {isRestrictedMasked ? '[MASKED BY RBAC]' : doc.source_owner || '—'}
                          </span>
                          <StatusBadge
                            label={doc.confidentiality_level}
                            tone={
                              doc.confidentiality_level === 'RESTRICTED' ? 'MANUAL_REVIEW' : 'DRAFT'
                            }
                          />
                          {isRestrictedMasked && <Lock className="h-3 w-3 text-amber-700" />}
                        </div>
                      </td>
                      <td className="px-4 py-2.5 tabular-nums">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span>{doc.pages ?? '—'} pg</span>
                          {hasOcr && (
                            <StatusBadge label={`OCR p.${doc.ocr_pages?.join(',')}`} tone="MANUAL_REVIEW" />
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-2.5">
                        {doc.tier === 5 ? (
                          doc.is_stale ? (
                            <StatusBadge label="STALE (>24h)" tone="STALE">
                              <AlertTriangle className="h-3 w-3" />
                            </StatusBadge>
                          ) : (
                            <StatusBadge label="FRESH" tone="FRESH">
                              <CheckCircle2 className="h-3 w-3" />
                            </StatusBadge>
                          )
                        ) : (
                          <span className="text-[11px] text-slate-500">Primary / Filing</span>
                        )}
                        {doc.retrieval_ts && (
                          <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                            {doc.retrieval_ts.slice(0, 19)}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600">
                        {doc.sha256.slice(0, 14)}…
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        {isPdf ? (
                          <button
                            type="button"
                            onClick={() => onInspectDocument(doc)}
                            className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-800 hover:bg-slate-100 cursor-pointer"
                          >
                            <FileSearch className="h-3 w-3" />
                            View PDF
                          </button>
                        ) : (
                          <span className="text-[11px] text-slate-400">JSON</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
