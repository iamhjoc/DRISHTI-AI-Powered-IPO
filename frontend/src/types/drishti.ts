export type ClaimStatus = 'DRAFT' | 'PENDING_AUDIT' | 'VERIFIED' | 'FAILED' | 'ESCALATED';
export type ClaimTag = 'EXTRACTED' | 'CALCULATED' | 'AI_SYNTHESIS';
export type PolicyResult = 'PASS' | 'FAIL' | 'CONDITIONAL' | 'MANUAL_REVIEW';
export type ExceptionCategory =
  | 'MISSING_FIELD'
  | 'SOURCE_CONFLICT'
  | 'STALE_SNAPSHOT'
  | 'LOW_CONFIDENCE_OCR'
  | 'POLICY_BREACH'
  | 'AUDIT_ESCALATION';

export interface CaseSummary {
  id: string;
  name: string;
  issuer: string;
  status: string;
  version: number;
  created_at?: string | null;
}

export interface DocumentItem {
  doc_id: string;
  filename: string;
  sha256: string;
  tier: number;
  source_owner: string | null;
  confidentiality_level: string;
  version_date?: string | null;
  ingestion_ts?: string | null;
  pages: number | null;
  retrieval_ts: string | null;
  ocr_pages?: number[];
  is_stale?: boolean;
  is_synthetic?: boolean;
}

export interface FactItem {
  id: string;
  doc_id?: string | null;
  field: string;
  value: unknown;
  unit: string | null;
  period: string | null;
  source_file: string;
  page_number: number | null;
  section_id?: string | null;
  raw_excerpt: string;
  bbox?: [number, number, number, number] | null;
  confidence: number;
  validation_status?: string;
  criticality?: string;
}

export interface Citation {
  source_file: string;
  page_number?: number | null;
  section_id?: string | null;
  raw_excerpt: string;
  unit?: string | null;
  period?: string | null;
  confidence_score: number;
  validation_status: string;
}

export interface CalcLineage {
  formula: string;
  inputs: Record<string, number>;
  unit?: string | null;
  period?: string | null;
  unrounded_value?: number | null;
  flags: string[];
}

export interface ClaimItem {
  id: string;
  case_id: string;
  owner_agent: string;
  statement: string;
  claim_type: ClaimTag;
  status: ClaimStatus;
  retry_count: number;
  failure_reason?: string | null;
  citations: Citation[];
  confidence: number;
  value?: unknown;
  unit?: string | null;
  period?: string | null;
  calc_lineage?: CalcLineage | null;
  scope?: string | null;
  metric_key?: string | null;
  created_at?: string | null;
}

export interface ExceptionItem {
  id: string;
  category: ExceptionCategory;
  severity: 'CRITICAL' | 'NON_CRITICAL';
  description: string;
  status: 'OPEN' | 'RESOLVED';
  details?: Record<string, unknown>;
  resolution?: string | null;
  resolved_by?: string | null;
  created_at?: string | null;
}

export interface DissentItem {
  id: string;
  topic: string;
  agent_a: string;
  view_a: string;
  agent_b: string;
  view_b: string;
  recorded_at: string;
}

export interface OverrideItem {
  id: string;
  target_type: string;
  target_id: string;
  field: string;
  old_value: string | null;
  new_value: string | null;
  reviewer: string;
  rationale: string;
  version: number;
  timestamp: string;
}

export interface AuditEventItem {
  id: number;
  ts: string;
  actor: string;
  event_type: string;
  entity_id: string | null;
  payload: Record<string, unknown>;
}

export interface EntityGraphNode {
  id: string;
  kind?: string;
  label?: string;
  [key: string]: unknown;
}

export interface EntityGraphEdge {
  source: string;
  target: string;
  relation?: string;
  evidence_type?: 'CITED_FACT' | 'LABELED_HYPOTHESIS';
  [key: string]: unknown;
}

export interface EntityAnomaly {
  rule: string;
  evidence_type: 'CITED_FACT' | 'LABELED_HYPOTHESIS';
  severity: string;
  detail: string;
}

export interface EntityGraphResponse {
  id: string;
  case_id: string;
  graph: {
    nodes: EntityGraphNode[];
    links?: EntityGraphEdge[];
    edges?: EntityGraphEdge[];
  };
  anomalies: EntityAnomaly[];
  created_at: string;
}

export interface CalcResult {
  metric: string;
  formula: string;
  inputs: Record<string, number>;
  unit: string;
  period: string;
  unrounded_value: number | null;
  flags: string[];
}

export interface PolicyRuleResult {
  rule_id: string;
  rule_number: number;
  title: string;
  clause_citation: string;
  status: PolicyResult;
  threshold_display: string;
  observed_display: string;
  ocr_gated: boolean;
  human_confirmed: boolean;
  reason: string;
  lineage?: CalcResult | null;
  flags: string[];
}

export interface ExposureCheckResult {
  limit_name: string;
  status: PolicyResult;
  existing_cr: number;
  proposed_cr: number;
  post_deal_exposure_cr: CalcResult;
  limit_cr: number;
  utilization_pct: CalcResult;
  headroom_cr: CalcResult;
  reason: string;
}

export interface PolicyEvalReport {
  overall_status: PolicyResult;
  rules: PolicyRuleResult[];
  exposure_checks: ExposureCheckResult[];
  manual_review_rules: string[];
  failed_rules: string[];
  conditional_rules: string[];
  summary_counts: Record<string, number>;
}

export interface PipelineStatusResponse {
  case_id: string;
  claims_summary: Record<ClaimStatus, number>;
  dissent_count: number;
  has_entity_graph: boolean;
}

export interface PipelineRunResponse {
  case_id: string;
  trace: string[];
  audit_rounds: number;
  claims_summary: Record<ClaimStatus, number>;
  policy_overall_status: PolicyResult | null;
  policy_report: PolicyEvalReport | null;
  financial_report: Record<string, unknown> | null;
  valuation_report: Record<string, unknown> | null;
  detective_summary: {
    nodes: number;
    edges: number;
    anomalies: EntityAnomaly[];
  };
  bear_summary: {
    claim_ids: string[];
    bear_price: number | null;
    ranked_risks: string[];
  } | null;
  dissent_ids: string[];
  deliverable_manifest: Record<string, unknown> | null;
}

export interface WorkbenchSummary {
  case_id: string;
  case_name: string;
  issuer: string;
  case_status: string;
  version: number;
  version_label: string;
  generated_at: string;
  is_synthetic_fixture: boolean;
  verified_claims_count: number;
  escalated_claims_count: number;
  open_exceptions_count: number;
  dissent_count: number;
  override_count: number;
  policy_overall_status: PolicyResult | null;
  unverified_claim_counts: Record<string, number>;
  missing_fields: string[];
  issue_params: Record<string, { value: unknown; provenance: string }>;
  anchor_info: {
    timing?: { value: unknown; provenance: string } | null;
    documents: DocumentItem[];
  };
  financial_report: Record<string, unknown> | null;
  valuation_report: Record<string, unknown> | null;
  policy_report: PolicyEvalReport | null;
  escalated_claims: Array<{
    id: string;
    owner_agent: string;
    statement: string;
    status: string;
    retry_count: number;
    failure_reason?: string | null;
    citations: Citation[];
  }>;
  deliverables: {
    excel: string;
    ic_note_docx: string;
    ic_note_pdf: string;
    exceptions_json: string;
    exceptions_xlsx: string;
    audit_json: string;
    audit_csv: string;
  };
}

export type TabId =
  | 'ingestion'
  | 'committee'
  | 'evidence'
  | 'policy'
  | 'exceptions'
  | 'deliverables';
