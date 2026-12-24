# AEGIS System Architecture & Database Schema

## 1. High-Level Architecture

```mermaid
flowchart LR
    subgraph Testbed["Microservice Testbed (5 Services)"]
        GW["api_gateway"] --> ORD["order_service"]
        GW --> AUTH["auth_service"]
        ORD --> PAY["payment_service"]
        ORD --> INV["inventory_service"]
        PAY --> AUTH
    end

    subgraph Telemetry["Observability & ML"]
        MON["Monitoring Agent"] --> ANOM["Anomaly Detection\n(IsolationForest + MAD + EWMA)"]
        MON --> GRAPH["Dependency Graph Engine\n(PyG GCN / NumPy GCN)"]
        LOG["Log Analysis Agent"] --> BB["Shared Evidence Blackboard"]
    end

    subgraph Reasoning["EGCAD Multi-Agent Orchestrator"]
        CODE["Code Analysis Agent"] --> BB
        ANOM --> BB
        GRAPH --> RCA["Root Cause Agent"]
        RCA --> EXP["Experimentation Agent\n(EIG Counterfactual Probes)"]
        EXP <--> Testbed
        EXP --> RCA
        RCA --> REP["Code Repair Agent\n(Modular LLM / AST Repair)"]
        REP --> VER["Verification Agent\n(Docker / Isolated Subprocess)"]
        VER --> RPT["Reporting Agent"]
    end

    subgraph Memory["Persistence & Continual Learning"]
        DB["SQLite / PostgreSQL"]
        VEC["FAISS / Cosine Index"]
    end

    RPT --> DB
    RPT --> VEC
    VEC --> RCA
    DB --> API["FastAPI REST API"]
    API --> UI["React + TypeScript Research Dashboard"]
```

## 2. Database Schema (SQLAlchemy / PostgreSQL & SQLite Compatible)

- **`incidents`**: `id`, `bug_id`, `service`, `title`, `severity`, `status`, `detected_at`, `resolved_at`, `diagnosis_time_ms`, `experiment_count`, `experiment_cost`, `root_cause_node`, `winning_hypothesis_id`, `confidence`, `uncertainty_entropy`, `abstained`, `repair_status`, `regression_detected`
- **`telemetry_samples`**: `id`, `timestamp`, `service`, `latency_ms`, `p95_latency_ms`, `error_rate`, `memory_mb`, `cpu_pct`, `rps`, `pool_utilization`, `anomaly_score`, `is_anomaly`, `active_bug_id`
- **`agent_events`**: `id`, `incident_id`, `step_index`, `agent_name`, `phase`, `message`, `evidence_json`, `duration_ms`, `timestamp`
- **`hypotheses`**: `id`, `incident_id`, `hypothesis_key`, `service`, `category`, `title`, `description`, `prior_prob`, `posterior_prob`, `supporting_evidence_json`, `contradicting_evidence_json`, `prob_history_json`, `is_selected`
- **`experiments`**: `id`, `incident_id`, `probe_id`, `target_service`, `hypothesis_tested`, `expected_info_gain`, `cost`, `risk_score`, `selection_score`, `outcome`, `observed_summary`, `raw_metrics_json`, `duration_ms`, `timestamp`
- **`patches`**: `id`, `incident_id`, `target_file`, `provider`, `summary`, `rationale`, `unified_diff`, `original_code`, `patched_code`, `security_passed`, `security_findings_json`, `reliability_score`, `sandbox_mode`, `unit_tests_passed`, `unit_tests_total`, `regression_passed`, `regression_total`, `test_output`, `status`
- **`case_memory`**: `id`, `incident_id`, `bug_id`, `service`, `category`, `symptom_text`, `embedding_json`, `winning_hypothesis`, `patch_summary`, `outcome`, `verified`, `regression_detected`, `created_at`
- **`benchmark_runs`**: `id`, `run_name`, `created_at`, `config_json`, `summary_json`, `per_case_json`

## 3. Security & Guardrails
1. **Never modifies production code**: All patches execute inside a temporary directory copy or ephemeral Docker container.
2. **AST static safety scanner**: Rejects patches introducing `eval`, `exec`, `__import__`, `os.system`, `subprocess(..., shell=True)`, or unapproved filesystem/network access.
3. **Bounded counterfactual probes**: Only pre-registered, read-safe or isolated-instance probes may run (`risk_score <= 0.45`).
4. **Epistemic abstention**: Refuses to claim high certainty when normalized entropy exceeds `0.45`.
5. **Modular LLM interface**: API keys loaded exclusively via environment variables; zero secrets committed to source.
