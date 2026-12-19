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
  PolicyEvalReport,
  WorkbenchSummary,
} from '../types/drishti';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; system: string }>('/health'),

  listCases: () => request<CaseSummary[]>('/api/cases'),

  createCase: (name: string, issuer: string) =>
    request<CaseSummary>('/api/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, issuer }),
    }),

  getCase: (caseId: string) => request<CaseSummary>(`/api/cases/${caseId}`),

  getWorkbench: (caseId: string) =>
    request<WorkbenchSummary>(`/api/cases/${caseId}/workbench`),

  listDocuments: (caseId: string) =>
    request<DocumentItem[]>(`/api/cases/${caseId}/documents`),

  uploadDocument: (
    caseId: string,
    payload: {
      file: File;
      source_tier: number;
      source_owner?: string;
      confidentiality_level?: string;
      version_date?: string;
      retrieval_ts?: string;
      document_type?: string;
    },
  ) => {
    const fd = new FormData();
    fd.append('file', payload.file);
    fd.append('source_tier', String(payload.source_tier));
    if (payload.source_owner) fd.append('source_owner', payload.source_owner);
    if (payload.confidentiality_level) {
      fd.append('confidentiality_level', payload.confidentiality_level);
    }
    if (payload.version_date) fd.append('version_date', payload.version_date);
    if (payload.retrieval_ts) fd.append('retrieval_ts', payload.retrieval_ts);
    if (payload.document_type) fd.append('document_type', payload.document_type);
    return request<Record<string, unknown>>(`/api/cases/${caseId}/documents`, {
      method: 'POST',
      body: fd,
    });
  },

  loadTonboCase: (caseId: string) =>
    request<Array<Record<string, unknown>>>(`/api/cases/${caseId}/load-tonbo-case`, {
      method: 'POST',
    }),

  loadTonboFixture: (caseId: string) =>
    request<Array<Record<string, unknown>>>(`/api/cases/${caseId}/load-tonbo-fixture`, {
      method: 'POST',
    }),

  scanConflicts: (caseId: string) =>
    request<{ detected: number; new_exceptions: number; keys: string[] }>(
      `/api/cases/${caseId}/conflicts/scan`,
      { method: 'POST' },
    ),

  listFacts: (caseId: string) => request<FactItem[]>(`/api/cases/${caseId}/facts`),

  listClaims: (caseId: string, status?: string) =>
    request<ClaimItem[]>(
      status
        ? `/api/cases/${caseId}/claims?status=${encodeURIComponent(status)}`
        : `/api/cases/${caseId}/claims`,
    ),

  runPipeline: (
    caseId: string,
    config?: {
      llm_provider?: 'deterministic' | 'openai' | 'gemini' | 'groq' | 'anthropic';
      issue_mode?: 'MAINBOARD' | 'SME';
      is_tech_led?: boolean;
      seed_repairable_error?: boolean;
      seed_unrepairable_error?: boolean;
      forensic_data?: Record<string, unknown>;
    },
  ) =>
    request<PipelineRunResponse>(`/api/cases/${caseId}/pipeline/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config ?? { llm_provider: 'deterministic' }),
    }),

  getPipelineStatus: (caseId: string) =>
    request<PipelineStatusResponse>(`/api/cases/${caseId}/pipeline/status`),

  listDissent: (caseId: string) =>
    request<DissentItem[]>(`/api/cases/${caseId}/dissent`),

  getGraph: async (caseId: string): Promise<EntityGraphResponse | null> => {
    const res = await fetch(`/api/cases/${caseId}/graph`);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    return res.json() as Promise<EntityGraphResponse>;
  },

  evaluatePolicy: (caseId: string, body: Record<string, unknown>) =>
    request<PolicyEvalReport>(`/api/cases/${caseId}/policy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  listExceptions: (caseId: string) =>
    request<ExceptionItem[]>(`/api/cases/${caseId}/exceptions`),

  resolveException: (
    caseId: string,
    exceptionId: string,
    body: {
      reviewer: string;
      rationale: string;
      chosen_value?: string;
      old_value?: string;
      override_field?: string;
      override_target_type?: string;
      create_override?: boolean;
    },
  ) =>
    request<{
      id: string;
      case_id: string;
      status: string;
      resolution: string;
      resolved_by: string;
      version: number;
      override_id: string | null;
    }>(`/api/cases/${caseId}/exceptions/${exceptionId}/resolve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  listOverrides: (caseId: string) =>
    request<OverrideItem[]>(`/api/cases/${caseId}/overrides`),

  createOverride: (
    caseId: string,
    body: {
      target_type: string;
      target_id: string;
      field: string;
      old_value?: string;
      new_value?: string;
      reviewer: string;
      rationale: string;
    },
  ) =>
    request<{
      id: string;
      case_id: string;
      target_type: string;
      field: string;
      reviewer: string;
      rationale: string;
      version: number;
    }>(`/api/cases/${caseId}/overrides`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  listAudit: (caseId: string) =>
    request<AuditEventItem[]>(`/api/cases/${caseId}/audit`),

  generateDeliverables: (caseId: string) =>
    request<Record<string, unknown>>(`/api/cases/${caseId}/deliverables/generate`, {
      method: 'POST',
    }),

  signOff: (
    caseId: string,
    body: {
      reviewer: string;
      decision: 'APPROVED_FOR_COMMITTEE' | 'CONDITIONAL_HOLD' | 'DECLINED';
      rationale: string;
    },
  ) =>
    request<{
      case_id: string;
      status: string;
      version: number;
      reviewer: string;
      decision: string;
      audit_event_id: number;
    }>(`/api/cases/${caseId}/deliverables/sign-off`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  pageImageUrl: (docId: string, page: number, bbox?: [number, number, number, number] | null) => {
    const base = `/api/documents/${encodeURIComponent(docId)}/pages/${page}/image`;
    return bbox ? `${base}?bbox=${bbox.join(',')}` : base;
  },
};
