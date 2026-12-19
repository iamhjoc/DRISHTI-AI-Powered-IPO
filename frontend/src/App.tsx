import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Rocket, X } from 'lucide-react';
import { api } from './api/client';
import { TabNav } from './components/TabNav';
import { TopBar } from './components/TopBar';
import { CaseIngestionTab } from './components/tabs/CaseIngestionTab';
import { CommitteeDebateTab } from './components/tabs/CommitteeDebateTab';
import { DeliverablesAuditTab } from './components/tabs/DeliverablesAuditTab';
import { EvidenceInspectorTab } from './components/tabs/EvidenceInspectorTab';
import { ExceptionsOverrideTab } from './components/tabs/ExceptionsOverrideTab';
import { PolicyMatrixTab } from './components/tabs/PolicyMatrixTab';
import type {
  AuditEventItem,
  CaseSummary,
  ClaimItem,
  DissentItem,
  DocumentItem,
  EntityGraphResponse,
  ExceptionItem,
  FactItem,
  OverrideItem,
  PipelineRunResponse,
  PipelineStatusResponse,
  TabId,
  WorkbenchSummary,
} from './types/drishti';

export default function App() {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('ingestion');
  const [rbacMasked, setRbacMasked] = useState<boolean>(true);

  const [workbench, setWorkbench] = useState<WorkbenchSummary | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [facts, setFacts] = useState<FactItem[]>([]);
  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [exceptions, setExceptions] = useState<ExceptionItem[]>([]);
  const [dissents, setDissents] = useState<DissentItem[]>([]);
  const [overrides, setOverrides] = useState<OverrideItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [graphData, setGraphData] = useState<EntityGraphResponse | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<PipelineStatusResponse | null>(null);
  const [lastRun, setLastRun] = useState<PipelineRunResponse | null>(null);

  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedDocPage, setSelectedDocPage] = useState<number | null>(null);

  const [loading, setLoading] = useState<boolean>(false);
  const [runningPipeline, setRunningPipeline] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadCaseData = useCallback(async (caseId: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [
        wb,
        docs,
        fct,
        clm,
        exc,
        dis,
        ovr,
        aud,
        grp,
        pst,
      ] = await Promise.all([
        api.getWorkbench(caseId),
        api.listDocuments(caseId),
        api.listFacts(caseId),
        api.listClaims(caseId),
        api.listExceptions(caseId),
        api.listDissent(caseId),
        api.listOverrides(caseId),
        api.listAudit(caseId),
        api.getGraph(caseId),
        api.getPipelineStatus(caseId),
      ]);
      setWorkbench(wb);
      setDocuments(docs);
      setFacts(fct);
      setClaims(clm);
      setExceptions(exc);
      setDissents(dis);
      setOverrides(ovr);
      setAuditEvents(aud);
      setGraphData(grp);
      setPipelineStatus(pst);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshCases = useCallback(async (selectId?: string) => {
    try {
      const list = await api.listCases();
      setCases(list);
      const target = selectId ?? (list.length > 0 ? list[0].id : null);
      if (target) {
        setActiveCaseId(target);
        await loadCaseData(target);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  }, [loadCaseData]);

  useEffect(() => {
    void refreshCases();
  }, [refreshCases]);

  async function handleSelectCase(caseId: string) {
    setActiveCaseId(caseId);
    setLastRun(null);
    setSelectedClaimId(null);
    setSelectedDocId(null);
    await loadCaseData(caseId);
  }

  async function handleCreateCase(name: string, issuer: string) {
    const created = await api.createCase(name, issuer);
    setLastRun(null);
    await refreshCases(created.id);
    setActiveTab('ingestion');
  }

  async function handleBootstrapDemo() {
    setLoading(true);
    setErrorMsg(null);
    try {
      const created = await api.createCase(
        'Tonbo Imaging India Limited — Mainboard IPO',
        'Tonbo Imaging India Limited',
      );
      await api.loadTonboCase(created.id);
      await api.scanConflicts(created.id);
      await refreshCases(created.id);
      setActiveTab('ingestion');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleRunPipeline(opts?: {
    llm_provider?: 'deterministic' | 'openai' | 'gemini' | 'groq' | 'anthropic';
    issue_mode?: 'MAINBOARD' | 'SME';
    is_tech_led?: boolean;
    seed_repairable_error?: boolean;
    seed_unrepairable_error?: boolean;
  }) {
    if (!activeCaseId) return;
    setRunningPipeline(true);
    setErrorMsg(null);
    try {
      const res = await api.runPipeline(activeCaseId, {
        llm_provider: opts?.llm_provider ?? 'deterministic',
        issue_mode: opts?.issue_mode ?? 'MAINBOARD',
        is_tech_led: opts?.is_tech_led ?? false,
        seed_repairable_error: opts?.seed_repairable_error ?? false,
        seed_unrepairable_error: opts?.seed_unrepairable_error ?? false,
      });
      setLastRun(res);
      await loadCaseData(activeCaseId);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setRunningPipeline(false);
    }
  }

  const openExceptionsCount = exceptions.filter((e) => e.status === 'OPEN').length;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <TopBar
        cases={cases}
        activeCaseId={activeCaseId}
        workbench={workbench}
        rbacMasked={rbacMasked}
        onToggleRbac={() => setRbacMasked((v) => !v)}
        onSelectCase={(id) => void handleSelectCase(id)}
        onCreateCase={handleCreateCase}
        onRunPipeline={() => handleRunPipeline()}
        onRefresh={() => (activeCaseId ? loadCaseData(activeCaseId) : refreshCases())}
        runningPipeline={runningPipeline}
        loading={loading}
      />

      {activeCaseId && (
        <TabNav
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          docsCount={documents.length}
          dissentCount={dissents.length}
          claimsCount={claims.length}
          openExceptionsCount={openExceptionsCount}
          policyStatus={workbench?.policy_overall_status ?? null}
        />
      )}

      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">
        {errorMsg && (
          <div
            role="alert"
            className="mb-4 flex items-center justify-between gap-3 rounded-md border border-rose-300 bg-rose-50 px-4 py-2.5 text-xs text-rose-900"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-700" />
              <span>{errorMsg}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              aria-label="Dismiss error"
              className="text-rose-700 hover:text-rose-950 cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {!activeCaseId ? (
          <div className="mx-auto max-w-xl rounded-lg border border-slate-200 bg-white p-8 text-center shadow-2xs">
            <h1 className="text-lg font-bold text-slate-900">
              Welcome to DRISHTI — AU Bank DCM Workbench
            </h1>
            <p className="mt-2 text-xs text-slate-600">
              No IPO case files exist yet in the local database. Initialize the clean Tonbo Imaging
              Mainboard IPO case from authorized Six-Tier sources or create a custom case above.
            </p>
            <button
              type="button"
              onClick={() => void handleBootstrapDemo()}
              disabled={loading}
              className="mt-5 inline-flex items-center gap-2 rounded bg-[#0f2744] px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
            >
              <Rocket className="h-4 w-4 text-[#f3cb78]" />
              {loading
                ? 'Ingesting Authorized Six-Tier Sources...'
                : 'Initialize Clean Tonbo Mainboard Case (Six-Tier Sources)'}
            </button>
          </div>
        ) : (
          <>
            {activeTab === 'ingestion' && (
              <div role="tabpanel" aria-labelledby="tab-ingestion">
                <CaseIngestionTab
                  caseId={activeCaseId}
                  documents={documents}
                  facts={facts}
                  exceptions={exceptions}
                  rbacMasked={rbacMasked}
                  onLoadTonboCase={async () => {
                    const res = await api.loadTonboCase(activeCaseId);
                    await api.scanConflicts(activeCaseId);
                    await loadCaseData(activeCaseId);
                    return res;
                  }}
                  onScanConflicts={async () => {
                    await api.scanConflicts(activeCaseId);
                    await loadCaseData(activeCaseId);
                  }}
                  onUploadDocument={async (payload) => {
                    const res = await api.uploadDocument(activeCaseId, payload);
                    await api.scanConflicts(activeCaseId);
                    await loadCaseData(activeCaseId);
                    return res;
                  }}
                  onInspectDocument={(doc) => {
                    setSelectedDocId(doc.doc_id);
                    setSelectedDocPage(null);
                    setActiveTab('evidence');
                  }}
                />
              </div>
            )}

            {activeTab === 'committee' && (
              <div role="tabpanel" aria-labelledby="tab-committee">
                <CommitteeDebateTab
                  claims={claims}
                  dissents={dissents}
                  graphData={graphData}
                  pipelineStatus={pipelineStatus}
                  lastRun={lastRun}
                  runningPipeline={runningPipeline}
                  onRunPipeline={(opts) => handleRunPipeline(opts)}
                  onSelectClaim={(c) => {
                    setSelectedDocId(null);
                    setSelectedClaimId(c.id);
                    setActiveTab('evidence');
                  }}
                />
              </div>
            )}

            {activeTab === 'evidence' && (
              <div role="tabpanel" aria-labelledby="tab-evidence">
                <EvidenceInspectorTab
                  workbench={workbench}
                  claims={claims}
                  facts={facts}
                  documents={documents}
                  rbacMasked={rbacMasked}
                  selectedClaimId={selectedClaimId}
                  selectedDocId={selectedDocId}
                  initialPage={selectedDocPage}
                  onSelectClaimId={setSelectedClaimId}
                  onSelectDocId={(id) => {
                    setSelectedDocPage(null);
                    setSelectedDocId(id);
                  }}
                />
              </div>
            )}

            {activeTab === 'policy' && (
              <div role="tabpanel" aria-labelledby="tab-policy">
                <PolicyMatrixTab
                  workbench={workbench}
                  documents={documents}
                  onConfirmOcrPolicy={async ({ ruleId, docId, reviewer, rationale }) => {
                    await api.createOverride(activeCaseId, {
                      target_type: 'policy_threshold',
                      target_id: docId,
                      field: ruleId,
                      old_value: 'OCR_UNCONFIRMED',
                      new_value: 'CONFIRMED',
                      reviewer,
                      rationale,
                    });
                    await loadCaseData(activeCaseId);
                    await refreshCases(activeCaseId);
                  }}
                  onEvaluatePolicy={(req) => api.evaluatePolicy(activeCaseId, req)}
                />
              </div>
            )}

            {activeTab === 'exceptions' && (
              <div role="tabpanel" aria-labelledby="tab-exceptions">
                <ExceptionsOverrideTab
                  workbench={workbench}
                  exceptions={exceptions}
                  overrides={overrides}
                  documents={documents}
                  onInspectDocPage={(docId, page) => {
                    setSelectedDocId(docId);
                    setSelectedDocPage(page);
                    setActiveTab('evidence');
                  }}
                  onResolveException={async ({
                    exceptionId,
                    reviewer,
                    rationale,
                    chosen_value,
                    old_value,
                    override_field,
                    override_target_type,
                    create_override,
                  }) => {
                    await api.resolveException(activeCaseId, exceptionId, {
                      reviewer,
                      rationale,
                      chosen_value,
                      old_value,
                      override_field,
                      override_target_type,
                      create_override,
                    });
                    await loadCaseData(activeCaseId);
                    await refreshCases(activeCaseId);
                  }}
                  onCreateOverride={async (payload) => {
                    await api.createOverride(activeCaseId, payload);
                    await loadCaseData(activeCaseId);
                    await refreshCases(activeCaseId);
                  }}
                  onRegenerateDeliverables={async () => {
                    await api.generateDeliverables(activeCaseId);
                    await loadCaseData(activeCaseId);
                  }}
                />
              </div>
            )}

            {activeTab === 'deliverables' && (
              <div role="tabpanel" aria-labelledby="tab-deliverables">
                <DeliverablesAuditTab
                  caseId={activeCaseId}
                  workbench={workbench}
                  auditEvents={auditEvents}
                  onGenerateDeliverables={async () => {
                    await api.generateDeliverables(activeCaseId);
                    await loadCaseData(activeCaseId);
                  }}
                  onSignOff={async (payload) => {
                    await api.signOff(activeCaseId, payload);
                    await loadCaseData(activeCaseId);
                    await refreshCases(activeCaseId);
                  }}
                />
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
