import { useEffect, useMemo, useState } from 'react';
import {
  Calculator,
  ChevronLeft,
  ChevronRight,
  Crop,
  FileImage,
  Lock,
  Search,
} from 'lucide-react';
import { api } from '../../api/client';
import type { ClaimItem, DocumentItem, FactItem, WorkbenchSummary } from '../../types/drishti';
import { StatusBadge, formatValue } from '../Badges';

interface EvidenceInspectorTabProps {
  workbench?: WorkbenchSummary | null;
  claims: ClaimItem[];
  facts: FactItem[];
  documents: DocumentItem[];
  rbacMasked: boolean;
  selectedClaimId: string | null;
  selectedDocId: string | null;
  initialPage?: number | null;
  onSelectClaimId: (id: string | null) => void;
  onSelectDocId: (id: string | null) => void;
}

export function EvidenceInspectorTab({
  workbench,
  claims,
  facts,
  documents,
  rbacMasked,
  selectedClaimId,
  selectedDocId,
  initialPage,
  onSelectClaimId,
  onSelectDocId,
}: EvidenceInspectorTabProps) {
  const [mode, setMode] = useState<'claims' | 'facts' | 'anchor' | 'stub'>('claims');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [query, setQuery] = useState('');
  const [selectedFactId, setSelectedFactId] = useState<string | null>(null);
  const [activePage, setActivePage] = useState<number>(1);
  const [useCrop, setUseCrop] = useState<boolean>(false);

  const docByFilename = useMemo(() => {
    const map = new Map<string, DocumentItem>();
    for (const d of documents) map.set(d.filename, d);
    return map;
  }, [documents]);

  const docById = useMemo(() => {
    const map = new Map<string, DocumentItem>();
    for (const d of documents) map.set(d.doc_id, d);
    return map;
  }, [documents]);

  const filteredClaims = useMemo(() => {
    return claims.filter((c) => {
      if (statusFilter !== 'ALL' && c.status !== statusFilter) return false;
      if (query.trim()) {
        const q = query.toLowerCase();
        return (
          c.statement.toLowerCase().includes(q) ||
          c.owner_agent.toLowerCase().includes(q) ||
          (c.metric_key ?? '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [claims, statusFilter, query]);

  const filteredFacts = useMemo(() => {
    return facts.filter((f) => {
      if (query.trim()) {
        const q = query.toLowerCase();
        return (
          f.field.toLowerCase().includes(q) ||
          f.source_file.toLowerCase().includes(q) ||
          f.raw_excerpt.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [facts, query]);

  const activeClaim = useMemo(
    () => claims.find((c) => c.id === selectedClaimId) ?? filteredClaims[0] ?? null,
    [claims, selectedClaimId, filteredClaims],
  );

  const activeFact = useMemo(
    () => facts.find((f) => f.id === selectedFactId) ?? filteredFacts[0] ?? null,
    [facts, selectedFactId, filteredFacts],
  );

  // Determine source document & page for the side-by-side viewer
  const pdfDocs = useMemo(
    () => documents.filter((d) => d.filename.toLowerCase().endsWith('.pdf')),
    [documents],
  );

  const activeCitation = activeClaim?.citations?.[0] ?? null;

  const resolvedDoc: DocumentItem | null = useMemo(() => {
    if (selectedDocId && docById.has(selectedDocId)) {
      return docById.get(selectedDocId) ?? null;
    }
    if (mode === 'claims' && activeCitation) {
      return docByFilename.get(activeCitation.source_file) ?? pdfDocs[0] ?? null;
    }
    if (mode === 'facts' && activeFact) {
      return (
        (activeFact.doc_id ? docById.get(activeFact.doc_id) : undefined) ??
        docByFilename.get(activeFact.source_file) ??
        pdfDocs[0] ??
        null
      );
    }
    return pdfDocs[0] ?? null;
  }, [selectedDocId, docById, mode, activeCitation, activeFact, docByFilename, pdfDocs]);

  // Sync page number when user clicks a claim, fact, or explicit exception page link
  useEffect(() => {
    if (initialPage && initialPage > 0) {
      setActivePage(initialPage);
      setUseCrop(false);
    } else if (mode === 'claims' && activeCitation?.page_number) {
      setActivePage(activeCitation.page_number);
      setUseCrop(false);
    } else if (mode === 'facts' && activeFact?.page_number) {
      setActivePage(activeFact.page_number);
      setUseCrop(Boolean(activeFact.bbox));
    }
  }, [
    initialPage,
    mode,
    activeClaim?.id,
    activeFact?.id,
    activeCitation?.page_number,
    activeFact?.page_number,
    activeFact?.bbox,
  ]);

  // Find matching FactRecord bbox if viewing a claim whose metric_key matches a FactRecord field
  const matchingBbox = useMemo((): [number, number, number, number] | null => {
    if (mode === 'facts') return activeFact?.bbox ?? null;
    if (!activeClaim || !activeCitation) return null;
    const match = facts.find(
      (f) =>
        f.source_file === activeCitation.source_file &&
        f.page_number === activeCitation.page_number &&
        f.bbox &&
        (f.field === activeClaim.metric_key ||
          activeCitation.raw_excerpt.includes(f.raw_excerpt.slice(0, 20))),
    );
    return match?.bbox ?? null;
  }, [mode, activeClaim, activeCitation, activeFact, facts]);

  const isDocRestrictedMasked =
    rbacMasked && resolvedDoc?.confidentiality_level === 'RESTRICTED';

  const maxPages = resolvedDoc?.pages ?? 1;
  const safePage = Math.min(Math.max(1, activePage), Math.max(1, maxPages));
  const imgUrl =
    resolvedDoc && resolvedDoc.filename.toLowerCase().endsWith('.pdf')
      ? api.pageImageUrl(resolvedDoc.doc_id, safePage, useCrop ? matchingBbox : null)
      : null;

  const anchorAllocs = workbench?.anchor_info?.allocations ?? [];
  const anchorSummary = workbench?.anchor_info?.summary ?? null;
  const expected25x = (anchorSummary?.expected_25x_allotment as Record<string, unknown> | undefined) ?? null;
  const finPeriods = workbench?.financial_periods ?? [];

  const anchorCategoryLabel = (rawCat: unknown) => {
    const s = String(rawCat ?? 'OTHER');
    if (s === 'MUTUAL_FUND') return 'Mutual Fund';
    if (s === 'LIFE_INSURANCE' || s === 'INSURANCE') return 'Insurance';
    if (s === 'FPI_FOREIGN' || s === 'FPI') return 'FPI';
    if (s === 'AIF') return 'AIF';
    return 'Other';
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2.5 shadow-2xs text-xs">
        <div className="inline-flex flex-wrap rounded-md border border-slate-300 bg-slate-100 p-0.5">
          <button
            type="button"
            onClick={() => {
              setMode('claims');
              onSelectDocId(null);
            }}
            className={`rounded px-2.5 py-1 font-semibold cursor-pointer ${
              mode === 'claims' ? 'bg-[#0f2744] text-white' : 'text-slate-700'
            }`}
          >
            Claims ({claims.length})
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('facts');
              onSelectDocId(null);
            }}
            className={`rounded px-2.5 py-1 font-semibold cursor-pointer ${
              mode === 'facts' ? 'bg-[#0f2744] text-white' : 'text-slate-700'
            }`}
          >
            Fact Records ({facts.length})
          </button>
          <button
            type="button"
            onClick={() => setMode('anchor')}
            className={`rounded px-2.5 py-1 font-semibold cursor-pointer ${
              mode === 'anchor' ? 'bg-[#0f2744] text-white' : 'text-slate-700'
            }`}
          >
            Anchor Book ({anchorAllocs.length})
          </button>
          <button
            type="button"
            onClick={() => setMode('stub')}
            className={`rounded px-2.5 py-1 font-semibold cursor-pointer ${
              mode === 'stub' ? 'bg-[#0f2744] text-white' : 'text-slate-700'
            }`}
          >
            Financial Stub Guard ({finPeriods.length})
          </button>
        </div>
        <span className="text-[11px] text-slate-600">
          Inspect citations, unrounded formula lineage, PDF page crops, 43 anchor rows &amp; Q1 FY27 non-annualised guards.
        </span>
      </div>

      {mode === 'anchor' ? (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Anchor Investor Book ({anchorAllocs.length} Rows · 60% of QIB Portion)
              </h3>
              <p className="text-slate-600">
                Total Anchor Shares:{' '}
                <strong>{Number(anchorSummary?.total_anchor_shares ?? 0).toLocaleString('en-IN')}</strong>{' '}
                @ ₹{Number(anchorSummary?.allocation_price_inr ?? 700).toFixed(2)} = ₹
                {Number(anchorSummary?.total_anchor_value_cr ?? 0).toFixed(2)} Cr (₹
                {Number(anchorSummary?.total_anchor_value_inr ?? 0).toLocaleString('en-IN')})
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {anchorSummary?.domestic_mf_pct !== undefined && (
                <StatusBadge
                  label={`Domestic MF: ${Number(anchorSummary.domestic_mf_pct).toFixed(2)}% (${String(anchorSummary.domestic_mf_houses ?? 12)} MFs / ${String(anchorSummary.domestic_mf_schemes ?? 25)} schemes)`}
                  tone="EXTRACTED"
                />
              )}
              {anchorSummary?.life_insurance_pct !== undefined && (
                <StatusBadge
                  label={`Life Insurance: ${Number(anchorSummary.life_insurance_pct).toFixed(2)}% (${String(anchorSummary.life_insurance_companies ?? 4)} insurers / ${String(anchorSummary.life_insurance_schemes ?? 9)} schemes)`}
                  tone="CALCULATED"
                />
              )}
              {anchorSummary?.top5_concentration_pct !== undefined && (
                <StatusBadge
                  label={`Top 5: ${Number(anchorSummary.top5_concentration_pct).toFixed(2)}% · Top 10: ${Number(anchorSummary.top10_concentration_pct ?? 0).toFixed(2)}%`}
                  tone="DRAFT"
                />
              )}
            </div>
          </div>

          {expected25x && (
            <div className="rounded-md border border-indigo-200 bg-indigo-50/50 p-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-bold text-indigo-950">
                  {String(expected25x.label ?? 'EXPECTED (25x QIB Oversubscription Scenario)')}:
                </span>{' '}
                Expected Allotment{' '}
                <strong>₹{Number(expected25x.expected_allotment_cr ?? 23.8).toFixed(2)} Cr</strong>{' '}
                (~{(Number(expected25x.expected_shares ?? 340000) / 100000).toFixed(2)} lakh shares) ·{' '}
                <strong>
                  {Number(expected25x.expected_post_issue_bank_holding_pct ?? 0.59).toFixed(2)}%
                </strong>{' '}
                post-issue Bank holding (&lt; 1% Mainboard limit).
              </div>
              <StatusBadge label="EXPECTED" tone="MANUAL_REVIEW" />
            </div>
          )}

          {anchorAllocs.length === 0 ? (
            <p className="text-slate-500">
              No granular anchor rows ingested yet (N/A / MISSING_FIELD).
            </p>
          ) : (
            <div className="max-h-[520px] overflow-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                  <tr>
                    <th className="px-3 py-2">S.No</th>
                    <th className="px-3 py-2">Anchor Investor</th>
                    <th className="px-3 py-2">Category</th>
                    <th className="px-3 py-2 text-right">Shares</th>
                    <th className="px-3 py-2 text-right">Price (₹)</th>
                    <th className="px-3 py-2 text-right">Value (₹ Cr)</th>
                    <th className="px-3 py-2 text-right">% of Book</th>
                    <th className="px-3 py-2 text-center">Page</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 tabular-nums">
                  {anchorAllocs.map((a, idx) => {
                    const sh = Number(a.shares_allocated ?? a.shares ?? 0);
                    const pr = Number(a.allocation_price ?? anchorSummary?.allocation_price_inr ?? 700);
                    const valCr =
                      a.computed_allocation_value_inr !== undefined
                        ? Number(a.computed_allocation_value_inr) / 1e7
                        : (sh * pr) / 1e7;
                    const totSh = Number(anchorSummary?.total_anchor_shares ?? 1) || 1;
                    const sharePct =
                      a.computed_share_of_anchor_pct !== undefined
                        ? Number(a.computed_share_of_anchor_pct)
                        : (sh / totSh) * 100;
                    return (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="px-3 py-1.5 font-mono">{String(a.s_no ?? idx + 1)}</td>
                        <td className="px-3 py-1.5 font-medium text-slate-900">
                          {String(a.investor_name ?? a.investor ?? 'Unknown')}
                        </td>
                        <td className="px-3 py-1.5">{anchorCategoryLabel(a.investor_category)}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{sh.toLocaleString('en-IN')}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{pr.toFixed(2)}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{valCr.toFixed(2)}</td>
                        <td className="px-3 py-1.5 text-right font-mono">{sharePct.toFixed(2)}%</td>
                        <td className="px-3 py-1.5 text-center font-mono">{String(a.page_number ?? '—')}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : mode === 'stub' ? (
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Restated Financial Periods &amp; Q1 FY27 Non-Annualised Stub Guard
              </h3>
              <p className="text-slate-600">
                Stub periods (e.g., 3M ended June 30, 2026 [Stub], 91 days) are never annualised,
                excluded from CAGR/YoY, and never yield a positive P/E from negative PAT/EPS.
              </p>
            </div>
            <StatusBadge label="NO STUB ANNUALISATION · NO POSITIVE P/E" tone="MANUAL_REVIEW" />
          </div>
          {finPeriods.length === 0 ? (
            <p className="text-slate-500">No restated financial periods extracted yet (N/A).</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold uppercase text-slate-600">
                  <tr>
                    <th className="px-3 py-2">Period</th>
                    <th className="px-3 py-2">Annualised / Days</th>
                    <th className="px-3 py-2 text-right">Revenue (₹M)</th>
                    <th className="px-3 py-2 text-right">EBITDA (₹M)</th>
                    <th className="px-3 py-2 text-right">PAT (₹M)</th>
                    <th className="px-3 py-2 text-right">Diluted EPS (₹)</th>
                    <th className="px-3 py-2">Guard / Discrepancy Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 tabular-nums">
                  {finPeriods.map((fp) => {
                    const isStub = fp.months !== 12 || fp.is_annualised === false;
                    return (
                      <tr key={fp.period} className={isStub ? 'bg-amber-50/40' : ''}>
                        <td className="px-3 py-2 font-semibold text-slate-900">{fp.period}</td>
                        <td className="px-3 py-2">
                          {isStub ? (
                            <StatusBadge
                              label={`NON-ANNUALISED (${fp.days_in_period ?? 91}d)`}
                              tone="MANUAL_REVIEW"
                            />
                          ) : (
                            'YES (12M)'
                          )}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {fp.revenue !== null && fp.revenue !== undefined ? fp.revenue.toFixed(2) : 'N/A'}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {fp.ebitda !== null && fp.ebitda !== undefined ? fp.ebitda.toFixed(2) : 'N/A'}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {fp.pat !== null && fp.pat !== undefined ? fp.pat.toFixed(2) : 'N/A'}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {fp.diluted_eps !== null && fp.diluted_eps !== undefined
                            ? fp.diluted_eps.toFixed(2)
                            : 'N/A'}
                        </td>
                        <td className="px-3 py-2 text-[11px] text-slate-700">
                          {isStub
                            ? 'Positive P/E forbidden (Negative EPS/PAT). Preserves Rs (17.73) Cr vs Rs (17.74) Cr.'
                            : 'Full-year audited restated basis.'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-12">
          {/* Left Column: Searchable Claims / Facts List */}
          <div className="rounded-lg border border-slate-200 bg-white shadow-2xs lg:col-span-5">
            <div className="border-b border-slate-200 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-slate-800">
                  {mode === 'claims' ? `Typed Claims (${filteredClaims.length})` : `Field Records (${filteredFacts.length})`}
                </span>

            {mode === 'claims' && (
              <select
                aria-label="Filter claims by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800"
              >
                <option value="ALL">All Statuses</option>
                <option value="VERIFIED">VERIFIED Only</option>
                <option value="ESCALATED">ESCALATED</option>
                <option value="FAILED">FAILED</option>
                <option value="PENDING_AUDIT">PENDING_AUDIT</option>
                <option value="DRAFT">DRAFT</option>
              </select>
            )}
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="search"
              placeholder={
                mode === 'claims'
                  ? 'Filter by claim text, agent, metric key...'
                  : 'Filter by field name, source, excerpt...'
              }
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white pl-8 pr-3 py-1.5 text-xs text-slate-900"
            />
          </div>
        </div>

        <div className="max-h-[680px] divide-y divide-slate-200 overflow-y-auto">
          {mode === 'claims' ? (
            filteredClaims.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No claims match current filter. Run the 10-agent pipeline in Tab 2 first.
              </div>
            ) : (
              filteredClaims.map((c) => {
                const isSelected = activeClaim?.id === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => {
                      onSelectDocId(null);
                      onSelectClaimId(c.id);
                    }}
                    className={`block w-full px-3.5 py-2.5 text-left text-xs transition-colors cursor-pointer ${
                      isSelected ? 'bg-sky-50 border-l-4 border-l-[#0f2744]' : 'hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="font-mono text-[10px] font-semibold text-slate-600">
                        {c.owner_agent}
                      </span>
                      <div className="flex items-center gap-1">
                        <StatusBadge label={c.claim_type} tone={c.claim_type} />
                        <StatusBadge label={c.status} />
                      </div>
                    </div>
                    <p className="mt-1 font-medium text-slate-900 line-clamp-2">{c.statement}</p>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                      <span>
                        {c.citations[0]?.source_file}
                        {c.citations[0]?.page_number ? ` · p.${c.citations[0].page_number}` : ''}
                      </span>
                      {c.scope && <span className="font-mono text-[10px]">{c.scope}</span>}
                    </div>
                  </button>
                );
              })
            )
          ) : filteredFacts.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No extracted facts found. Load fixtures or upload documents in Tab 1.
            </div>
          ) : (
            filteredFacts.map((f) => {
              const isSelected = activeFact?.id === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => {
                    onSelectDocId(null);
                    setSelectedFactId(f.id);
                  }}
                  className={`block w-full px-3.5 py-2.5 text-left text-xs transition-colors cursor-pointer ${
                    isSelected ? 'bg-sky-50 border-l-4 border-l-[#0f2744]' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-900">{f.field}</span>
                    <span className="font-bold text-[#0f2744] tabular-nums">
                      {formatValue(f.value)} {f.unit ?? ''}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                    <span>
                      {f.source_file} · p.{f.page_number ?? '?'} ({f.period ?? '—'})
                    </span>
                    <span className="tabular-nums">conf {(f.confidence * 100).toFixed(0)}%</span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Right Column: Formula Lineage + Side-by-Side Source PDF Page / Crop */}
      <div className="space-y-4 lg:col-span-7">
        {/* Lineage & Citation Card */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
          {mode === 'claims' && activeClaim ? (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge label={activeClaim.status} />
                  <StatusBadge label={activeClaim.claim_type} tone={activeClaim.claim_type} />
                  {activeClaim.provenance_label && (
                    <StatusBadge
                      label={activeClaim.provenance_label}
                      tone={activeClaim.claim_type}
                    />
                  )}
                  {activeClaim.scope && (
                    <StatusBadge label={activeClaim.scope} tone={activeClaim.scope} />
                  )}
                </div>
                <span className="font-mono text-[11px] text-slate-500">
                  Confidence {(activeClaim.confidence * 100).toFixed(0)}% · Retries:{' '}
                  {activeClaim.retry_count}
                </span>
              </div>

              <p className="text-sm font-semibold text-slate-900">{activeClaim.statement}</p>

              {activeClaim.failure_reason && (
                <div className="rounded border border-rose-300 bg-rose-50 p-2.5 text-rose-900">
                  <strong>Auditor Rejection / Escalation Reason:</strong>{' '}
                  {activeClaim.failure_reason}
                </div>
              )}

              {activeClaim.calc_lineage && (
                <div className="rounded-md border border-indigo-200 bg-indigo-50/50 p-3">
                  <div className="flex items-center gap-1.5 font-bold text-indigo-950">
                    <Calculator className="h-3.5 w-3.5" />
                    Deterministic Python Formula Lineage (Zero LLM Arithmetic)
                  </div>
                  <div className="mt-1.5 font-mono text-xs text-slate-900">
                    formula = <span className="font-bold">{activeClaim.calc_lineage.formula}</span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    {Object.entries(activeClaim.calc_lineage.inputs).map(([k, v]) => (
                      <span
                        key={k}
                        className="rounded border border-indigo-200 bg-white px-2 py-0.5 font-mono text-[11px] tabular-nums"
                      >
                        {k} = {v}
                      </span>
                    ))}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-3 text-[11px] text-slate-700 tabular-nums">
                    <span>
                      Unrounded value:{' '}
                      <strong className="font-mono">
                        {activeClaim.calc_lineage.unrounded_value ?? 'N/A'}
                      </strong>{' '}
                      {activeClaim.calc_lineage.unit ?? ''}
                    </span>
                    {activeClaim.calc_lineage.flags.length > 0 && (
                      <StatusBadge
                        label={activeClaim.calc_lineage.flags.join(', ')}
                        tone="MANUAL_REVIEW"
                      />
                    )}
                  </div>
                </div>
              )}

              {/* Citations */}
              <div className="space-y-1.5">
                <h4 className="text-[11px] font-bold uppercase tracking-wide text-slate-600">
                  Evidence Citations ({activeClaim.citations.length})
                </h4>
                {activeClaim.citations.map((cit, i) => {
                  const srcDoc = docByFilename.get(cit.source_file);
                  const masked = rbacMasked && srcDoc?.confidentiality_level === 'RESTRICTED';
                  return (
                    <div
                      key={i}
                      className="rounded border border-slate-200 bg-slate-50 p-2.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-slate-800">
                        <span>
                          {cit.source_file} ·{' '}
                          {cit.page_number ? `Page ${cit.page_number}` : cit.section_id}
                        </span>
                        <span className="font-mono text-[10px] text-slate-500">
                          {cit.validation_status} · conf {(cit.confidence_score * 100).toFixed(0)}%
                        </span>
                      </div>
                      <blockquote className="mt-1 border-l-2 border-slate-300 pl-2 italic text-slate-700">
                        {masked ? '[EXCERPT MASKED — RESTRICTED POLICY ARTIFACT]' : cit.raw_excerpt}
                      </blockquote>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : mode === 'facts' && activeFact ? (
            <div className="space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm font-bold text-slate-900">
                  {activeFact.field} = {formatValue(activeFact.value)} {activeFact.unit ?? ''}
                </span>
                <StatusBadge label={activeFact.criticality ?? 'NON_CRITICAL'} />
              </div>
              <div className="text-slate-600">
                Source: <strong>{activeFact.source_file}</strong> · Page{' '}
                {activeFact.page_number ?? 'N/A'} · Period: {activeFact.period ?? '—'}
              </div>
              <blockquote className="rounded border border-slate-200 bg-slate-50 p-2.5 italic text-slate-800">
                {isDocRestrictedMasked
                  ? '[EXCERPT MASKED — RESTRICTED ARTIFACT]'
                  : activeFact.raw_excerpt}
              </blockquote>
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Select a claim or fact on the left to inspect its formula lineage and source PDF
              evidence.
            </p>
          )}
        </div>

        {/* Side-by-Side Source PDF Page / BBox Crop Viewer */}
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
            <div className="flex items-center gap-2">
              <FileImage className="h-4 w-4 text-[#0f2744]" />
              <select
                aria-label="Select source PDF document"
                value={resolvedDoc?.doc_id ?? ''}
                onChange={(e) => {
                  onSelectDocId(e.target.value || null);
                  setActivePage(1);
                  setUseCrop(false);
                }}
                className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-900"
              >
                {pdfDocs.length === 0 && <option value="">No PDF documents</option>}
                {pdfDocs.map((d) => (
                  <option key={d.doc_id} value={d.doc_id}>
                    [T{d.tier}] {d.filename} ({d.pages ?? 1}p)
                  </option>
                ))}
              </select>
            </div>

            {resolvedDoc && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {matchingBbox && (
                  <button
                    type="button"
                    onClick={() => setUseCrop((v) => !v)}
                    className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-semibold cursor-pointer ${
                      useCrop
                        ? 'border-[#0f2744] bg-[#0f2744] text-white'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    <Crop className="h-3 w-3" />
                    {useCrop ? 'BBox Crop Active' : 'Zoom to Excerpt BBox'}
                  </button>
                )}

                <div className="inline-flex items-center gap-1 rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 tabular-nums">
                  <button
                    type="button"
                    disabled={safePage <= 1}
                    onClick={() => {
                      setActivePage(safePage - 1);
                      setUseCrop(false);
                    }}
                    aria-label="Previous page"
                    className="p-0.5 text-slate-700 disabled:opacity-40 cursor-pointer"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </button>
                  <span className="px-1 text-[11px] font-semibold">
                    Page {safePage} / {maxPages}
                  </span>
                  <button
                    type="button"
                    disabled={safePage >= maxPages}
                    onClick={() => {
                      setActivePage(safePage + 1);
                      setUseCrop(false);
                    }}
                    aria-label="Next page"
                    className="p-0.5 text-slate-700 disabled:opacity-40 cursor-pointer"
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="mt-3 flex min-h-[380px] items-center justify-center rounded border border-slate-200 bg-slate-100 p-3">
            {isDocRestrictedMasked ? (
              <div className="flex max-w-sm flex-col items-center gap-2 text-center text-xs text-amber-900">
                <Lock className="h-8 w-8 text-amber-700" />
                <p className="font-semibold">
                  Page preview masked for RESTRICTED document ({resolvedDoc?.filename})
                </p>
                <p className="text-slate-600">
                  Switch the top-bar RBAC toggle to <strong>Unmasked (IC)</strong> to inspect
                  restricted internal policy scans.
                </p>
              </div>
            ) : imgUrl ? (
              <img
                src={imgUrl}
                alt={`${resolvedDoc?.filename ?? 'Document'} page ${safePage}`}
                className="max-h-[540px] w-auto rounded border border-slate-300 bg-white shadow-sm"
              />
            ) : (
              <p className="text-xs text-slate-500">
                Select or ingest a PDF document to view rendered page evidence.
              </p>
            )}
          </div>
        </div>
        </div>
      </div>
      )}
    </div>
  );
}
