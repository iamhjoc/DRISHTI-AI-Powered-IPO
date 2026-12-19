import { useState } from 'react';
import {
  AlertTriangle,
  Bot,
  GitFork,
  MessageSquareWarning,
  Network,
  Play,
  ShieldAlert,
  Swords,
} from 'lucide-react';
import type {
  ClaimItem,
  DissentItem,
  EntityGraphResponse,
  PipelineRunResponse,
  PipelineStatusResponse,
} from '../../types/drishti';
import { StatusBadge, formatValue } from '../Badges';

interface CommitteeDebateTabProps {
  claims: ClaimItem[];
  dissents: DissentItem[];
  graphData: EntityGraphResponse | null;
  pipelineStatus: PipelineStatusResponse | null;
  lastRun: PipelineRunResponse | null;
  runningPipeline: boolean;
  onRunPipeline: (opts: {
    llm_provider: 'deterministic' | 'openai' | 'gemini' | 'groq' | 'anthropic';
    issue_mode: 'MAINBOARD' | 'SME';
    is_tech_led: boolean;
    seed_repairable_error: boolean;
    seed_unrepairable_error: boolean;
  }) => Promise<void>;
  onSelectClaim: (claim: ClaimItem) => void;
}

const PIPELINE_STAGES = [
  {
    stage: 'Stage A · Discovery & Extraction',
    agents: [
      { id: 'agent_01_discovery', name: 'Agent 01 · IPO Watchlist & Structure' },
      { id: 'agent_02_extractor', name: 'Agent 02 · SEBI / RHP Typed Extractor' },
    ],
  },
  {
    stage: 'Stage B/C · Parallel Analysis & External Signals',
    agents: [
      { id: 'agent_03_financial', name: 'Agent 03 · Financial Analyst (Python Math)' },
      { id: 'agent_04_valuation', name: 'Agent 04 · Valuation & Peer Multiples' },
      { id: 'agent_05_policy', name: 'Agent 05 · 7-Rule AU Policy Engine' },
      { id: 'agent_06_news', name: 'Agent 06 · News Digest (Contextual Only)' },
      { id: 'agent_08_sentiment', name: 'Agent 08 · Market/GMP (Contextual Only)' },
    ],
  },
  {
    stage: 'Stage D · Forensic Join & Red-Team Challenge',
    agents: [
      { id: 'agent_07_detective', name: 'Agent 07 · Detective Entity Graph' },
      { id: 'bear_challenger', name: 'Bear Agent · Red-Team Challenger' },
    ],
  },
  {
    stage: 'Layer 3 · Independent Audit Gate (Max 2 Retries)',
    agents: [
      { id: 'agent_09_auditor', name: 'Agent 09 · Blind 4-Check Auditor' },
      { id: 'committee_chair', name: 'Committee Chair · Verbatim Dissent Log' },
      { id: 'agent_10_builder', name: 'Agent 10 · Verified-Only Manifest' },
    ],
  },
];

export function CommitteeDebateTab({
  claims,
  dissents,
  graphData,
  pipelineStatus,
  lastRun,
  runningPipeline,
  onRunPipeline,
  onSelectClaim,
}: CommitteeDebateTabProps) {
  const [provider, setProvider] = useState<'deterministic' | 'openai' | 'gemini' | 'groq' | 'anthropic'>('deterministic');
  const [issueMode, setIssueMode] = useState<'MAINBOARD' | 'SME'>('MAINBOARD');
  const [isTechLed, setIsTechLed] = useState(false);
  const [seedRepairable, setSeedRepairable] = useState(false);
  const [seedUnrepairable, setSeedUnrepairable] = useState(false);

  const claimCounts = pipelineStatus?.claims_summary ?? {
    DRAFT: 0,
    PENDING_AUDIT: 0,
    VERIFIED: 0,
    FAILED: 0,
    ESCALATED: 0,
  };

  const claimsByAgent = new Map<string, ClaimItem[]>();
  for (const c of claims) {
    const list = claimsByAgent.get(c.owner_agent) ?? [];
    list.push(c);
    claimsByAgent.set(c.owner_agent, list);
  }

  const bearClaims = claims.filter((c) => c.owner_agent === 'bear_challenger');
  const contextualClaims = claims.filter((c) => c.scope === 'CONTEXTUAL_ONLY');

  // Lightweight deterministic radial SVG layout for the Entity Graph
  const nodes = graphData?.graph.nodes ?? [];
  const edges = graphData?.graph.links ?? graphData?.graph.edges ?? [];
  const svgW = 560;
  const svgH = 290;
  const cx = svgW / 2;
  const cy = svgH / 2;
  const posById = new Map<string, { x: number; y: number }>();
  nodes.forEach((n, idx) => {
    if (n.kind === 'Issuer' || idx === 0) {
      posById.set(n.id, { x: cx, y: cy });
    } else {
      const ringCount = Math.max(1, nodes.length - 1);
      const angle = ((idx - 1) / ringCount) * Math.PI * 2 - Math.PI / 2;
      posById.set(n.id, {
        x: cx + Math.cos(angle) * 195,
        y: cy + Math.sin(angle) * 112,
      });
    }
  });

  return (
    <div className="space-y-6">
      {/* Orchestrator Controls */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Layer 2 &amp; 3 · LangGraph 10-Agent Committee &amp; Independent Auditor Gate
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Parallel specialist analysis, contextual-only external signals, Bear Red-Team
              challenge, and blind Agent 09 verification (max 2 repair retries before escalation).
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="IPO Policy Mode"
              value={issueMode}
              onChange={(e) => setIssueMode(e.target.value as 'MAINBOARD' | 'SME')}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
            >
              <option value="MAINBOARD">Mainboard IPO Mode</option>
              <option value="SME">SME IPO Mode</option>
            </select>

            {issueMode === 'MAINBOARD' && (
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={isTechLed}
                  onChange={(e) => setIsTechLed(e.target.checked)}
                />
                Tech-Led (2y PAT)
              </label>
            )}

            <select
              aria-label="LLM Provider"
              value={provider}
              onChange={(e) => setProvider(e.target.value as typeof provider)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
            >
              <option value="deterministic">Deterministic Mode (Zero-Key Local)</option>
              <option value="gemini">Gemini (w/ Local Fallback)</option>
              <option value="openai">OpenAI (w/ Local Fallback)</option>
              <option value="groq">Groq (w/ Local Fallback)</option>
              <option value="anthropic">Anthropic (w/ Local Fallback)</option>
            </select>

            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={seedRepairable}
                onChange={(e) => setSeedRepairable(e.target.checked)}
              />
              Seed Repairable Defect
            </label>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={seedUnrepairable}
                onChange={(e) => setSeedUnrepairable(e.target.checked)}
              />
              Seed Escalation Defect
            </label>

            <button
              type="button"
              onClick={() =>
                void onRunPipeline({
                  llm_provider: provider,
                  issue_mode: issueMode,
                  is_tech_led: isTechLed,
                  seed_repairable_error: seedRepairable,
                  seed_unrepairable_error: seedUnrepairable,
                })
              }
              disabled={runningPipeline}
              className="inline-flex items-center gap-1.5 rounded bg-[#0f2744] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
            >
              <Play className="h-3.5 w-3.5 text-[#f3cb78]" />
              {runningPipeline ? 'Executing DAG...' : 'Execute Pipeline'}
            </button>
          </div>
        </div>

        {/* Claim Gate Counters */}
        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-5 tabular-nums">
          {(['VERIFIED', 'PENDING_AUDIT', 'FAILED', 'ESCALATED', 'DRAFT'] as const).map((st) => (
            <div key={st} className="rounded border border-slate-200 bg-slate-50 px-3 py-2">
              <div className="flex items-center justify-between">
                <StatusBadge label={st} />
                <span className="text-base font-bold text-slate-900">{claimCounts[st] ?? 0}</span>
              </div>
            </div>
          ))}
        </div>

        {lastRun && (
          <div className="mt-3 space-y-2">
            <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-700">
              <strong>Execution Trace ({lastRun.audit_rounds} audit round(s)):</strong>{' '}
              <span className="font-mono">{lastRun.trace.join(' → ')}</span>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-950">
              <span>
                <strong>Decision-Support Only (Zero Automated Approval):</strong>{' '}
                {lastRun.policy_report?.approval_routing?.routing_summary ??
                  'IPO Committee -> CFO (or any two IC members in CFO absence)'}
              </span>
              {lastRun.deliverable_manifest &&
                Array.isArray(lastRun.deliverable_manifest.unresolved_conflict_groups) &&
                lastRun.deliverable_manifest.unresolved_conflict_groups.length > 0 && (
                  <StatusBadge
                    label={`${lastRun.deliverable_manifest.unresolved_conflict_groups.length} UNRESOLVED CONFLICT GROUP(S)`}
                    tone="MANUAL_REVIEW"
                  />
                )}
            </div>
          </div>
        )}
      </div>

      {/* 4-Stage Pipeline Grid */}
      <div className="grid gap-4 lg:grid-cols-4">
        {PIPELINE_STAGES.map((grp) => (
          <div
            key={grp.stage}
            className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-2xs"
          >
            <h3 className="text-[11px] font-bold uppercase tracking-wider text-[#0f2744]">
              {grp.stage}
            </h3>
            <div className="mt-2.5 space-y-2">
              {grp.agents.map((ag) => {
                const agClaims = claimsByAgent.get(ag.id) ?? [];
                const verifiedN = agClaims.filter((c) => c.status === 'VERIFIED').length;
                const escN = agClaims.filter((c) => c.status === 'ESCALATED').length;
                const activeInTrace = lastRun?.trace.some((t) => t.startsWith(ag.id));
                return (
                  <div
                    key={ag.id}
                    className="rounded border border-slate-200 bg-slate-50 p-2.5 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                        <Bot className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                        {ag.name}
                      </span>
                      {activeInTrace && <StatusBadge label="RAN" tone="VERIFIED" />}
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-600 tabular-nums">
                      <span>Claims: {agClaims.length}</span>
                      {verifiedN > 0 && (
                        <span className="text-emerald-700 font-semibold">
                          {verifiedN} Verified
                        </span>
                      )}
                      {escN > 0 && (
                        <span className="text-rose-700 font-semibold">{escN} Escalated</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Bear Red-Team + Contextual Signals + Verbatim Dissent Log */}
      <div className="grid gap-4 lg:grid-cols-2">
        {/* Bear Challenge & Contextual Scope Guard */}
        <div className="space-y-4">
          <div className="rounded-lg border border-rose-200 bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between">
              <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-rose-950">
                <Swords className="h-4 w-4 text-rose-700" />
                Bear Agent (Red-Team Challenger)
              </h3>
              <StatusBadge label="CASH-RANKED RISKS" tone="ESCALATED" />
            </div>
            {bearClaims.length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">
                Run pipeline to generate Bear downside multiple/earnings shock &amp; cash-ranked
                risk challenges.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {bearClaims.map((bc) => (
                  <div
                    key={bc.id}
                    className="rounded border border-rose-200 bg-rose-50/50 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge label={bc.status} />
                        {bc.provenance_label && (
                          <StatusBadge label={bc.provenance_label} tone={bc.claim_type} />
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => onSelectClaim(bc)}
                        className="text-[11px] font-semibold text-[#0f2744] underline cursor-pointer"
                      >
                        Inspect Lineage &amp; Citation
                      </button>
                    </div>
                    <p className="mt-1.5 font-medium text-slate-900">{bc.statement}</p>
                    {bc.value &&
                    typeof bc.value === 'object' &&
                    Array.isArray((bc.value as { ranked_risks?: string[] }).ranked_risks) ? (
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] text-slate-700">
                        {(bc.value as { ranked_risks: string[] }).ranked_risks.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900">
                External Signals (Agents 06 &amp; 08)
              </h3>
              <StatusBadge label="CONTEXTUAL ONLY — NOT VALUATION PROOF" tone="CONTEXTUAL_ONLY" />
            </div>
            {contextualClaims.length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">
                No external news or sentiment claims generated yet.
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {contextualClaims.map((cc) => (
                  <div
                    key={cc.id}
                    className="rounded border border-slate-200 bg-slate-50 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-slate-700">
                        {cc.owner_agent}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {cc.provenance_label && (
                          <StatusBadge label={cc.provenance_label} tone={cc.claim_type} />
                        )}
                        <StatusBadge label={cc.status} />
                      </div>
                    </div>
                    <p className="mt-1 text-slate-800">{cc.statement}</p>
                    {cc.value !== undefined && cc.value !== null && (
                      <p className="mt-1 font-mono text-[11px] text-slate-600">
                        Signal payload: {formatValue(cc.value)}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Verbatim Committee Dissent Log */}
        <div className="rounded-lg border border-amber-200 bg-white p-4 shadow-2xs">
          <div className="flex items-center justify-between">
            <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <MessageSquareWarning className="h-4 w-4 text-amber-700" />
              Committee Chair · Verbatim Dissent Log
            </h3>
            <StatusBadge label={`${dissents.length} RECORDED · NEVER AVERAGED`} tone="MANUAL_REVIEW" />
          </div>
          <p className="mt-1 text-xs text-slate-600">
            Invariant 3: Genuine analytical disagreements between specialist agents are preserved
            verbatim for human IC Committee resolution.
          </p>

          {dissents.length === 0 ? (
            <div className="mt-4 rounded border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
              No dissent entries recorded yet. Execute the pipeline to surface valuation vs. Bear
              and sentiment vs. policy disagreements.
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              {dissents.map((d) => (
                <div
                  key={d.id}
                  className="rounded-md border border-amber-200 bg-amber-50/40 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{d.topic}</span>
                    <span className="font-mono text-[10px] text-slate-500">
                      {d.recorded_at.slice(0, 19)}
                    </span>
                  </div>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    <div className="rounded border border-slate-200 bg-white p-2.5">
                      <div className="font-mono text-[10px] font-bold uppercase text-sky-900">
                        {d.agent_a}
                      </div>
                      <p className="mt-1 text-slate-800">{d.view_a}</p>
                    </div>
                    <div className="rounded border border-rose-200 bg-white p-2.5">
                      <div className="font-mono text-[10px] font-bold uppercase text-rose-900">
                        {d.agent_b}
                      </div>
                      <p className="mt-1 text-slate-800">{d.view_b}</p>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Forensic Entity-Resolution Graph & Anomalies */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <Network className="h-4 w-4 text-[#0f2744]" />
              Agent 07 · Forensic Entity-Resolution Knowledge Graph
            </h3>
            <p className="mt-0.5 text-xs text-slate-600">
              Explicitly separates verified <span className="font-semibold">CITED_FACT</span> links
              from forensic <span className="font-semibold">LABELED_HYPOTHESIS</span> anomaly paths.
            </p>
          </div>
          {graphData && (
            <div className="flex items-center gap-2 text-xs">
              <StatusBadge label={`${nodes.length} NODES`} tone="CITED_FACT" />
              <StatusBadge label={`${edges.length} EDGES`} tone="CALCULATED_FACT" />
              <StatusBadge
                label={`${graphData.anomalies.length} ANOMALIES`}
                tone={graphData.anomalies.length > 0 ? 'LABELED_HYPOTHESIS' : 'VERIFIED'}
              />
            </div>
          )}
        </div>

        {!graphData ? (
          <div className="mt-4 rounded border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
            Entity graph not built yet. Run the pipeline to construct the networkx relationship
            graph and evaluate all 5 deterministic forensic anomaly rules.
          </div>
        ) : (
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="overflow-hidden rounded border border-slate-200 bg-slate-50 p-2">
              <svg
                viewBox={`0 0 ${svgW} ${svgH}`}
                className="h-72 w-full"
                role="img"
                aria-label="Entity resolution graph"
              >
                {edges.map((e, idx) => {
                  const p1 = posById.get(e.source);
                  const p2 = posById.get(e.target);
                  if (!p1 || !p2) return null;
                  const isHyp = e.evidence_type === 'LABELED_HYPOTHESIS';
                  return (
                    <g key={idx}>
                      <line
                        x1={p1.x}
                        y1={p1.y}
                        x2={p2.x}
                        y2={p2.y}
                        stroke={isHyp ? '#ea580c' : '#64748b'}
                        strokeWidth={isHyp ? 2 : 1.25}
                        strokeDasharray={isHyp ? '5 3' : undefined}
                      />
                    </g>
                  );
                })}
                {nodes.map((n) => {
                  const pos = posById.get(n.id);
                  if (!pos) return null;
                  const isIssuer = n.kind === 'Issuer';
                  return (
                    <g key={n.id} transform={`translate(${pos.x},${pos.y})`}>
                      <circle
                        r={isIssuer ? 22 : 14}
                        fill={isIssuer ? '#0f2744' : '#ffffff'}
                        stroke={isIssuer ? '#c28e2b' : '#334155'}
                        strokeWidth={2}
                      />
                      <text
                        y={isIssuer ? 34 : 25}
                        textAnchor="middle"
                        className="fill-slate-800 text-[9px] font-semibold"
                      >
                        {(n.label ?? n.id).slice(0, 22)}
                      </text>
                      <text
                        y={3}
                        textAnchor="middle"
                        className={`text-[8px] font-bold ${
                          isIssuer ? 'fill-white' : 'fill-slate-700'
                        }`}
                      >
                        {(n.kind ?? 'Entity').slice(0, 4).toUpperCase()}
                      </text>
                    </g>
                  );
                })}
              </svg>
              <div className="mt-1 flex items-center justify-center gap-4 text-[11px] text-slate-600">
                <span className="inline-flex items-center gap-1">
                  <span className="inline-block h-0.5 w-4 bg-slate-500" /> CITED_FACT edge
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-orange-600" />{' '}
                  LABELED_HYPOTHESIS edge
                </span>
              </div>
            </div>

            <div className="space-y-2.5">
              <h4 className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-700">
                <GitFork className="h-3.5 w-3.5" />
                Forensic Anomaly Signals ({graphData.anomalies.length})
              </h4>
              {graphData.anomalies.length === 0 ? (
                <div className="rounded border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900">
                  No forensic anomaly rules triggered on current entity inputs.
                </div>
              ) : (
                graphData.anomalies.map((anom, idx) => (
                  <div
                    key={idx}
                    className="rounded border border-slate-200 bg-slate-50 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 font-mono font-bold text-slate-900">
                        {anom.evidence_type === 'LABELED_HYPOTHESIS' ? (
                          <AlertTriangle className="h-3.5 w-3.5 text-orange-600" />
                        ) : (
                          <ShieldAlert className="h-3.5 w-3.5 text-sky-700" />
                        )}
                        {anom.rule}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <StatusBadge label={anom.evidence_type} tone={anom.evidence_type} />
                        <StatusBadge
                          label={anom.severity}
                          tone={anom.severity === 'HIGH' ? 'CRITICAL' : 'MANUAL_REVIEW'}
                        />
                      </div>
                    </div>
                    <p className="mt-1.5 text-slate-700">{anom.detail}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
