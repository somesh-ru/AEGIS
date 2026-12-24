export type ViewId =
  | 'overview'
  | 'monitoring'
  | 'anomalies'
  | 'graph'
  | 'rca'
  | 'agents'
  | 'hypotheses'
  | 'repair'
  | 'testing'
  | 'history'
  | 'analytics'
  | 'reports'

export interface BugSpec {
  bug_id: string
  title: string
  service: string
  root_cause_node: string
  affected_nodes: string[]
  category: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  target_file: string
  function_name: string
  description: string
  expected_hypothesis_key: string
  symptoms: string[]
}

export interface Capabilities {
  gnn_backend: string
  vector_memory_backend: string
  sandbox_mode: string
  llm_provider: string
  anomaly_models: string[]
  agents: string[]
  services: string[]
  database_mode: string
  innovation: string
}

export interface ServiceMetric {
  latency_ms: number
  p95_latency_ms: number
  error_rate: number
  memory_mb: number
  cpu_pct: number
  pool_utilization: number
  rps: number
}

export interface AnomalyItem {
  service: string
  is_anomaly: boolean
  anomaly_score: number
  isolation_forest_score: number
  mad_z_score: number
  ewma_drift_score: number
  severity: string
  feature_contributions: Record<string, number>
  raw_metrics: ServiceMetric
}

export interface TelemetryTick {
  timestamp: string
  active_bugs: string[]
  request_count: number
  error_count: number
  services: Record<string, ServiceMetric>
  anomalies: Record<string, AnomalyItem>
  logs: Array<{ service: string; level: string; message: string; trace_id: string }>
  spans: Array<{ trace_id: string; service: string; operation: string; duration_ms: number; status: string }>
}

export interface GraphNode {
  id: string
  label: string
  type: 'api' | 'service' | 'cache' | 'database'
  tier: number
  file: string
  anomaly_score: number
  gnn_score: number
  is_root_cause: boolean
}

export interface GraphEdge {
  source: string
  target: string
  kind: string
  weight: number
  propagating: boolean
}

export interface GraphPayload {
  nodes: GraphNode[]
  edges: GraphEdge[]
  backend: string
  rankings?: Array<{
    node_id: string
    label: string
    type: string
    gnn_score: number
    raw_logit: number
    anomaly_feature: number
    log_error_ratio: number
    outbound_causal_diff: number
  }>
  loss_history?: number[]
}

export interface Hypothesis {
  key: string
  service: string
  root_node: string
  category: string
  title: string
  description: string
  target_file: string
  bug_id: string
  prior_prob: number
  posterior_prob: number
  supporting_evidence: string[]
  contradicting_evidence: string[]
  prob_history: number[]
  is_selected: boolean
}

export interface ExperimentRecord {
  probe_id: string
  title: string
  target_service: string
  hypothesis_tested: string
  expected_info_gain: number
  cost: number
  risk_score: number
  selection_score: number
  outcome: 'confirmed' | 'refuted'
  positive: boolean
  observed_summary: string
  raw_metrics: Record<string, unknown>
  post_entropy: number
  duration_ms: number
  ranked_alternatives?: Array<{
    probe_id: string
    eig: number
    cost: number
    risk_score: number
    selection_score: number
  }>
}

export interface PatchRecord {
  hypothesis_key: string
  target_file: string
  provider: string
  summary: string
  rationale: string
  original_code: string
  patched_code: string
  unified_diff: string
  security_passed: boolean
  security_findings: string[]
  production_modified: boolean
}

export interface VerificationRecord {
  sandbox_mode: string
  verified: boolean
  regression_detected: boolean
  unit_tests_passed: number
  unit_tests_total: number
  regression_passed: number
  regression_total: number
  reliability_score: number
  results: Array<{ name: string; kind: string; passed: boolean; detail: string }>
  test_output: string
  duration_ms: number
}

export interface AgentEvent {
  step_index: number
  agent_name: string
  phase: string
  message: string
  duration_ms: number
  evidence: Record<string, unknown>
  timestamp: string
}

export interface IncidentDetail {
  incident_id: string
  bug_id: string
  title: string
  service: string
  severity: string
  category: string
  status: string
  diagnosis_time_ms: number
  root_cause_node: string
  expected_root_cause_node: string
  winning_hypothesis_key: string
  root_cause_correct: boolean
  confidence: number
  uncertainty_entropy: number
  abstained: boolean
  verdict: string
  experiment_count: number
  experiment_cost: number
  anomalies: AnomalyItem[]
  gnn_localization: {
    backend: string
    top_node: string
    rankings: Array<{
      node_id: string
      label: string
      type: string
      gnn_score: number
      anomaly_feature: number
      log_error_ratio: number
      outbound_causal_diff: number
    }>
    loss_history: number[]
  }
  graph: GraphPayload
  logs: Array<{ service: string; level: string; message: string; trace_id: string }>
  spans: Array<{ trace_id: string; service: string; operation: string; duration_ms: number; status: string }>
  hypotheses: Hypothesis[]
  experiments: ExperimentRecord[]
  patch: PatchRecord
  verification: VerificationRecord
  similar_cases: CaseRecord[]
  agent_events: AgentEvent[]
  report_markdown: string
  timestamp: string
}

export interface IncidentSummary {
  incident_id: string
  bug_id: string
  title: string
  service: string
  severity: string
  status: string
  root_cause_node: string
  winning_hypothesis_key: string
  root_cause_correct: boolean
  confidence: number
  uncertainty_entropy: number
  abstained: boolean
  diagnosis_time_ms: number
  experiment_count: number
  verified: boolean
  regression_detected: boolean
  timestamp: string
}

export interface CaseRecord {
  id: string
  incident_id: string
  bug_id: string
  service: string
  category: string
  symptom_text: string
  winning_hypothesis: string
  patch_summary: string
  verified: boolean
  regression_detected: boolean
  diagnosis_time_ms: number
  created_at: string
  similarity?: number
}

export interface BenchmarkSystem {
  system: string
  config: { use_graph: boolean; use_experiments: boolean; use_memory: boolean }
  rca_accuracy: number
  repair_success_rate: number
  regression_rate: number
  abstention_rate: number
  avg_confidence: number
  avg_uncertainty: number
  avg_reliability: number
  avg_diagnosis_time_ms: number
  avg_experiments: number
  avg_experiment_cost: number
  per_case: Array<{
    bug_id: string
    category: string
    root_cause_correct: boolean
    repair_verified: boolean
    regression_detected: boolean
    confidence: number
    uncertainty_entropy: number
    experiment_count: number
    diagnosis_time_ms: number
  }>
}

export interface BenchmarkData {
  generated_at: string
  total_runtime_s: number
  gnn_training: {
    backend: string
    epochs: number
    samples: number
    final_loss: number
    train_accuracy: number
  }
  anomaly_detection: {
    tp: number
    fp: number
    tn: number
    fn: number
    precision: number
    recall: number
    f1: number
    healthy_windows: number
    faulty_windows: number
  }
  bugs_evaluated: number
  systems: BenchmarkSystem[]
  notes: string
}

export interface MetricsSummary {
  total_incidents: number
  verified_repairs: number
  rca_accuracy_live: number
  avg_diagnosis_time_ms: number
  avg_confidence: number
  avg_uncertainty: number
  active_anomalies: number
  active_bugs: string[]
  memory_cases: number
  gnn_backend: string
  sandbox_mode: string
}
