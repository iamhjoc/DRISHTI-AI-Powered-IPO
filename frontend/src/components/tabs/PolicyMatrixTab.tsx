import { useState, type FormEvent } from 'react';
import { AlertTriangle, CheckCircle2, Lock, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import type { DocumentItem, PolicyEvalReport, WorkbenchSummary } from '../../types/drishti';
import { StatusBadge } from '../Badges';

interface PolicyMatrixTabProps {
  workbench: WorkbenchSummary | null;
  documents: DocumentItem[];
  onConfirmOcrPolicy: (payload: {
    ruleId: string;
    docId: string;
    reviewer: string;
    rationale: string;
  }) => Promise<void>;
  onEvaluatePolicy: (req: Record<string, unknown>) => Promise<PolicyEvalReport>;
}

export function PolicyMatrixTab({
  workbench,
  documents,
  onConfirmOcrPolicy,
  onEvaluatePolicy,
}: PolicyMatrixTabProps) {
  const [reviewer, setReviewer] = useState('dcm_head_reviewer');
  const [rationale, setRationale] = useState(
    'Verified scanned AU Bank Investment Policy thresholds against signed PDF.',
  );
  const [confirming, setConfirming] = useState(false);
  const [customReport, setCustomReport] = useState<PolicyEvalReport | null>(null);
  const [showWhatIf, setShowWhatIf] = useState(false);

  // What-if evaluator inputs
  const [creditRating, setCreditRating] = useState('CRISIL A+');
  const [outlook, setOutlook] = useState('Stable');
  const [mcapCr, setMcapCr] = useState('2850');
  const [freeFloat, setFreeFloat] = useState('25');
  const [bankHold, setBankHold] = useState('0.45');
  const [groupAllot, setGroupAllot] = useState('35');
  const [stopLossPct, setStopLossPct] = useState('5');
  const [stopLossArmed, setStopLossArmed] = useState(true);
  const [busyEval, setBusyEval] = useState(false);

  const report = customReport ?? workbench?.policy_report ?? null;
  const policyDoc = documents.find((d) => d.tier === 4);
  const hasOcrUnconfirmed = Boolean(report?.rules.some((r) => r.ocr_gated && !r.human_confirmed));

  async function handleConfirmAll(ruleId: string) {
    if (!reviewer.trim() || !rationale.trim()) return;
    setConfirming(true);
    try {
      await onConfirmOcrPolicy({
        ruleId,
        docId: policyDoc?.doc_id ?? 'AU_Investment_Policy',
        reviewer: reviewer.trim(),
        rationale: rationale.trim(),
      });
      setCustomReport(null);
    } finally {
      setConfirming(false);
    }
  }

  async function handleWhatIfSubmit(e: FormEvent) {
    e.preventDefault();
    setBusyEval(true);
    try {
      const res = await onEvaluatePolicy({
        credit_rating: creditRating,
        rating_outlook: outlook,
        post_issue_market_cap_cr: Number(mcapCr),
        pat_last_3_fys: [210, 310, 445],
        post_issue_free_float_pct: Number(freeFloat),
        bank_post_issue_holding_pct: Number(bankHold),
        industry_group_allotment_cr: Number(groupAllot),
        stop_loss_trigger_pct: Number(stopLossPct),
        stop_loss_armed: stopLossArmed,
        acquisition_price: 480,
        exposure_limits: {
          proposed_allotment_cr: Number(groupAllot),
          existing_issuer_exposure_cr: 0,
          issuer_limit_cr: 50,
          existing_group_exposure_cr: 10,
          group_limit_cr: 50,
          existing_annual_cme_cr: 200,
          annual_cme_limit_cr: 500,
        },
      });
      setCustomReport(res);
    } finally {
      setBusyEval(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-[#0f2744]" />
              AU Bank Investment Policy · 7 Mandatory Rules &amp; Exposure Limits Matrix
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Deterministic compliance evaluation. OCR-sourced thresholds strictly return{' '}
              <strong>MANUAL_REVIEW</strong> until explicitly human-confirmed via an audited
              Override.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {report && (
              <>
                <span className="text-xs font-semibold text-slate-600">Overall Gate:</span>
                <StatusBadge label={report.overall_status} />
              </>
            )}
            <button
              type="button"
              onClick={() => setShowWhatIf((v) => !v)}
              className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              {showWhatIf ? 'Hide What-If Evaluator' : 'Policy What-If Check'}
            </button>
          </div>
        </div>

        {/* OCR Safety Gate Action Panel */}
        {hasOcrUnconfirmed && (
          <div className="mt-4 rounded-md border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div className="flex-1 space-y-2.5">
                <div>
                  <strong>OCR Threshold Safety Gate Active (MANUAL_REVIEW):</strong> The Tier 4
                  Investment Policy artifact was parsed via OCR (including numeric-token checks like{' '}
                  <code>2,0o0</code>). Automated PASS is blocked until a human reviewer verifies
                  the scanned PDF and records a mandatory rationale.
                </div>
                <div className="flex flex-wrap items-end gap-2.5">
                  <div>
                    <label className="block text-[10px] font-bold uppercase text-amber-900">
                      Reviewer ID
                    </label>
                    <input
                      type="text"
                      value={reviewer}
                      onChange={(e) => setReviewer(e.target.value)}
                      className="mt-0.5 w-44 rounded border border-amber-300 bg-white px-2 py-1 text-xs text-slate-900"
                    />
                  </div>
                  <div className="flex-1 min-w-[240px]">
                    <label className="block text-[10px] font-bold uppercase text-amber-900">
                      Mandatory Confirmation Rationale
                    </label>
                    <input
                      type="text"
                      value={rationale}
                      onChange={(e) => setRationale(e.target.value)}
                      className="mt-0.5 w-full rounded border border-amber-300 bg-white px-2 py-1 text-xs text-slate-900"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={confirming || !reviewer.trim() || !rationale.trim()}
                    onClick={() => void handleConfirmAll('ALL')}
                    className="inline-flex items-center gap-1 rounded bg-[#0f2744] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" />
                    {confirming
                      ? 'Recording Override...'
                      : 'Confirm All 7 Policy Thresholds (Bump Version)'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Interactive Policy What-If Form */}
        {showWhatIf && (
          <form
            onSubmit={handleWhatIfSubmit}
            className="mt-4 grid gap-3 rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs sm:grid-cols-4"
          >
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">Credit Rating</label>
              <input
                value={creditRating}
                onChange={(e) => setCreditRating(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">Outlook</label>
              <input
                value={outlook}
                onChange={(e) => setOutlook(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Post-Issue MCap (Cr)
              </label>
              <input
                type="number"
                step="0.01"
                value={mcapCr}
                onChange={(e) => setMcapCr(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Free Float (%)
              </label>
              <input
                type="number"
                step="0.1"
                value={freeFloat}
                onChange={(e) => setFreeFloat(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Bank Holding (%)
              </label>
              <input
                type="number"
                step="0.01"
                value={bankHold}
                onChange={(e) => setBankHold(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Group Allotment (Cr)
              </label>
              <input
                type="number"
                step="0.1"
                value={groupAllot}
                onChange={(e) => setGroupAllot(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-600">
                Stop-Loss (%)
              </label>
              <input
                type="number"
                step="0.1"
                value={stopLossPct}
                onChange={(e) => setStopLossPct(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </div>
            <div className="flex items-end justify-between gap-2">
              <label className="inline-flex items-center gap-1.5 text-slate-700">
                <input
                  type="checkbox"
                  checked={stopLossArmed}
                  onChange={(e) => setStopLossArmed(e.target.checked)}
                />
                Armed
              </label>
              <button
                type="submit"
                disabled={busyEval}
                className="rounded bg-[#0f2744] px-3 py-1.5 font-semibold text-white hover:bg-slate-800 cursor-pointer"
              >
                {busyEval ? 'Evaluating...' : 'Run Engine'}
              </button>
            </div>
          </form>
        )}
      </div>

      {!report ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          No policy compliance report available yet. Run the 10-agent pipeline (Tab 2) or use{' '}
          <strong>Policy What-If Check</strong> above.
        </div>
      ) : (
        <>
          {/* 7 Mandatory Rules Table */}
          <div className="rounded-lg border border-slate-200 bg-white shadow-2xs">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
              <h3 className="text-sm font-bold text-slate-900">
                7 Mandatory AU Bank IPO Investment Policy Rules
              </h3>
              <span className="text-xs text-slate-500">
                Rule status reflects live DB Overrides &amp; OCR certainty gates
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">#</th>
                    <th className="px-4 py-2.5">Rule &amp; Policy Clause</th>
                    <th className="px-4 py-2.5">Threshold</th>
                    <th className="px-4 py-2.5">Observed</th>
                    <th className="px-4 py-2.5">OCR / Override</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Deterministic Reason / Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {report.rules.map((r) => (
                    <tr key={r.rule_id} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-mono font-bold text-slate-700">
                        R{r.rule_number}
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{r.title}</div>
                        <div className="text-[11px] text-slate-500">{r.clause_citation}</div>
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-800 whitespace-nowrap">
                        {r.threshold_display}
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-900 whitespace-nowrap tabular-nums">
                        {r.observed_display}
                      </td>
                      <td className="px-4 py-3">
                        {r.human_confirmed ? (
                          <StatusBadge label="HUMAN CONFIRMED" tone="OVERRIDE" />
                        ) : r.ocr_gated ? (
                          <StatusBadge label="OCR UNCONFIRMED" tone="MANUAL_REVIEW">
                            <Lock className="h-3 w-3" />
                          </StatusBadge>
                        ) : (
                          <span className="text-[11px] text-slate-500">Digital / Verified</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge label={r.status} />
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        <p>{r.reason}</p>
                        {r.ocr_gated && !r.human_confirmed && (
                          <button
                            type="button"
                            disabled={confirming || !reviewer.trim() || !rationale.trim()}
                            onClick={() => void handleConfirmAll(r.rule_id)}
                            className="mt-1.5 rounded border border-amber-400 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-950 hover:bg-amber-100 cursor-pointer"
                          >
                            Confirm {r.rule_id}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Exposure Limits Utilization Bars */}
          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
            <h3 className="text-sm font-bold text-slate-900">
              Capital Market Exposure (CME) &amp; Concentration Utilization Bars
            </h3>
            <p className="mt-0.5 text-xs text-slate-600">
              Post-deal exposure = Existing + Proposed Allotment; deterministic headroom computed in
              unrounded ₹ Cr.
            </p>

            {report.exposure_checks.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                Exposure limits not populated for this evaluation.
              </p>
            ) : (
              <div className="mt-4 grid gap-4 md:grid-cols-3">
                {report.exposure_checks.map((ex) => {
                  const postVal = ex.post_deal_exposure_cr.unrounded_value ?? 0;
                  const utilPct = ex.utilization_pct.unrounded_value ?? 0;
                  const headroom = ex.headroom_cr.unrounded_value ?? 0;
                  const barWidth = Math.min(100, Math.max(0, utilPct));
                  const barColor =
                    ex.status === 'FAIL'
                      ? 'bg-rose-600'
                      : utilPct >= 80
                        ? 'bg-amber-500'
                        : 'bg-emerald-600';
                  return (
                    <div
                      key={ex.limit_name}
                      className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs tabular-nums"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold uppercase tracking-wide text-slate-900">
                          {ex.limit_name.replace(/_/g, ' ')}
                        </span>
                        <StatusBadge label={ex.status} />
                      </div>

                      <div className="mt-2.5 h-3 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className={`h-full transition-all ${barColor}`}
                          style={{ width: `${barWidth}%` }}
                        />
                      </div>

                      <div className="mt-2 flex items-center justify-between font-mono text-[11px]">
                        <span>
                          Post-Deal: <strong>₹{postVal.toFixed(2)} Cr</strong> / ₹
                          {ex.limit_cr.toFixed(0)} Cr
                        </span>
                        <span className="font-bold">{utilPct.toFixed(1)}%</span>
                      </div>

                      <div className="mt-1 flex items-center justify-between text-[11px] text-slate-600">
                        <span>
                          Existing ₹{ex.existing_cr.toFixed(1)} + Proposed ₹
                          {ex.proposed_cr.toFixed(1)}
                        </span>
                        <span
                          className={`font-semibold ${
                            headroom < 0 ? 'text-rose-700' : 'text-emerald-700'
                          }`}
                        >
                          Headroom: ₹{headroom.toFixed(2)} Cr
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
