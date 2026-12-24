"""8-Agent Controlled Orchestration System sharing an Evidence Blackboard."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from anomaly_detection import AnomalyDetector
from code_repair import CodeRepairEngine
from continual_learning import CaseMemoryStore
from experimentation import ExperimentationEngine
from graph_engine import GraphRootCauseLocalizer
from microservices.catalog import get_bug_spec
from microservices.cluster import MicroserviceCluster
from root_cause_analysis import EGCADReasoningEngine, HypothesisState
from verification import VerificationEngine


@dataclass
class AgentEvent:
    step_index: int
    agent_name: str
    phase: str
    message: str
    duration_ms: float
    evidence: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_index": self.step_index,
            "agent_name": self.agent_name,
            "phase": self.phase,
            "message": self.message,
            "duration_ms": round(self.duration_ms, 2),
            "evidence": self.evidence,
            "timestamp": self.timestamp,
        }


class AegisOrchestrator:
    """Coordinates all 8 specialized agents through an Evidence-Guided Counterfactual loop."""

    def __init__(
        self,
        anomaly_detector: Optional[AnomalyDetector] = None,
        graph_localizer: Optional[GraphRootCauseLocalizer] = None,
        reasoning_engine: Optional[EGCADReasoningEngine] = None,
        experiment_engine: Optional[ExperimentationEngine] = None,
        repair_engine: Optional[CodeRepairEngine] = None,
        verification_engine: Optional[VerificationEngine] = None,
        case_memory: Optional[CaseMemoryStore] = None,
    ) -> None:
        self.anomaly_detector = anomaly_detector or AnomalyDetector()
        self.graph_localizer = graph_localizer or GraphRootCauseLocalizer()
        self.reasoning_engine = reasoning_engine or EGCADReasoningEngine()
        self.experiment_engine = experiment_engine or ExperimentationEngine()
        self.repair_engine = repair_engine or CodeRepairEngine()
        self.verification_engine = verification_engine or VerificationEngine()
        self.case_memory = case_memory or CaseMemoryStore()
        self._warmed = False

    def ensure_warm(self) -> None:
        if not self._warmed:
            self.anomaly_detector.fit_from_cluster(n_windows=24)
            self.graph_localizer.train(epochs=100, lr=0.09)
            self._warmed = True

    def investigate(
        self,
        bug_id: str,
        max_experiments: int = 3,
        use_graph: bool = True,
        use_experiments: bool = True,
        use_memory: bool = True,
        save_to_memory: bool = True,
    ) -> Dict[str, Any]:
        self.ensure_warm()
        spec = get_bug_spec(bug_id)
        if spec is None:
            raise ValueError(f"Unknown bug_id: {bug_id}")

        t_total = time.perf_counter()
        incident_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
        events: List[AgentEvent] = []
        active_flags = {bug_id: True}

        def record(agent: str, phase: str, msg: str, dur: float, ev: Dict[str, Any]) -> None:
            events.append(AgentEvent(len(events) + 1, agent, phase, msg, dur, ev))

        # --- Agent 1: Monitoring Agent ---
        t0 = time.perf_counter()
        cluster = MicroserviceCluster(bug_flags=active_flags, seed=42)
        warmup = 180 if bug_id == "BUG-004" else 0
        window = cluster.collect_window(n_requests=10, warmup_auth=warmup)
        anoms = self.anomaly_detector.score_window(window["services"])
        anom_scores = {k: v.anomaly_score for k, v in anoms.items()}
        flagged_services = [k for k, v in anoms.items() if v.is_anomaly]
        record(
            "Monitoring Agent",
            "detection",
            f"Captured {window['request_count']} live requests ({window['error_count']} errors); flagged services: {flagged_services or ['none']}.",
            (time.perf_counter() - t0) * 1000.0,
            {"flagged_services": flagged_services, "error_count": window["error_count"]},
        )

        # --- Agent 2: Log Analysis Agent ---
        t0 = time.perf_counter()
        error_logs = [l for l in window["logs"] if l.get("level") in ("ERROR", "WARN", "CRITICAL")]
        combined_log_text = " | ".join(f"{l['service']}: {l['message']}" for l in error_logs[:25])
        record(
            "Log Analysis Agent",
            "log_analysis",
            f"Extracted {len(error_logs)} anomalous log events across {len(set(l['service'] for l in error_logs))} services.",
            (time.perf_counter() - t0) * 1000.0,
            {"sample_logs": error_logs[:5]},
        )

        # --- Agent 3: Code Analysis Agent ---
        t0 = time.perf_counter()
        if use_graph:
            gnn_res = self.graph_localizer.localize(anom_scores, window["services"], window["logs"])
            gnn_score_map = {r["node_id"]: r["gnn_score"] for r in gnn_res["rankings"]}
            top_node = gnn_res["top_node"]
        else:
            gnn_res = {"backend": "disabled_non_graph_baseline", "top_node": flagged_services[0] if flagged_services else "api_gateway", "rankings": []}
            gnn_score_map = {}
            top_node = gnn_res["top_node"]
        record(
            "Code Analysis Agent",
            "graph_localization",
            f"Dependency graph engine ({gnn_res['backend']}) ranked '{top_node}' highest for root cause.",
            (time.perf_counter() - t0) * 1000.0,
            {"top_node": top_node, "backend": gnn_res["backend"], "top_3": gnn_res["rankings"][:3]},
        )

        # --- Agent 4: Root Cause Agent (Prior Generation + Continual Memory) ---
        t0 = time.perf_counter()
        similar_cases = self.case_memory.search_similar(f"{spec['service']} {combined_log_text}", top_k=3) if use_memory else []
        mem_boosts = self.case_memory.prior_boosts(f"{spec['service']} {combined_log_text}") if use_memory else {}
        hypotheses: List[HypothesisState] = self.reasoning_engine.generate_hypotheses(
            gnn_scores=gnn_score_map,
            log_text=combined_log_text,
            service_metrics=window["services"],
            memory_boosts=mem_boosts,
            use_graph_priors=use_graph,
            use_log_signals=True,
        )
        initial_assessment = self.reasoning_engine.assess_conclusion(hypotheses)
        record(
            "Root Cause Agent",
            "hypothesis_generation",
            f"Generated {len(hypotheses)} competing hypotheses (initial top={initial_assessment['winning_hypothesis'].key}, p={initial_assessment['confidence']:.2f}, U={initial_assessment['uncertainty_entropy']:.2f}).",
            (time.perf_counter() - t0) * 1000.0,
            {"similar_cases_retrieved": len(similar_cases), "initial_uncertainty": initial_assessment["uncertainty_entropy"]},
        )

        # --- Agent 5: Experimentation Agent (Counterfactual EIG Loop) ---
        executed_experiments: List[Dict[str, Any]] = []
        already_run: set[str] = set()
        total_exp_cost = 0.0
        if use_experiments:
            for exp_round in range(max_experiments):
                assessment = self.reasoning_engine.assess_conclusion(hypotheses)
                if exp_round >= 1 and not assessment["abstained"] and assessment["confidence"] >= 0.85:
                    break
                candidates = self.experiment_engine.rank_candidates(hypotheses, already_run)
                if not candidates:
                    break
                chosen = candidates[0]
                t0 = time.perf_counter()
                exp_res = self.experiment_engine.run_probe(chosen["probe_id"], active_flags, hypotheses)
                already_run.add(chosen["probe_id"])
                total_exp_cost += float(exp_res["cost"])
                entropy_stats = self.reasoning_engine.update_beliefs(
                    hypotheses=hypotheses,
                    likelihoods=exp_res["likelihoods"],
                    observation_summary=exp_res["observed_summary"],
                    positive_signal=exp_res["positive"],
                    target_keys=[exp_res["hypothesis_tested"]],
                )
                exp_res["post_entropy"] = entropy_stats["normalized_uncertainty"]
                exp_res["ranked_alternatives"] = candidates[:3]
                executed_experiments.append(exp_res)
                record(
                    "Experimentation Agent",
                    "counterfactual_experiment",
                    f"Executed {exp_res['probe_id']} (EIG={exp_res['expected_info_gain']:.3f}, outcome={exp_res['outcome']}): {exp_res['observed_summary']}",
                    (time.perf_counter() - t0) * 1000.0,
                    {"probe_id": exp_res["probe_id"], "outcome": exp_res["outcome"], "post_uncertainty": exp_res["post_entropy"]},
                )

        final_assessment = self.reasoning_engine.assess_conclusion(hypotheses)
        winner: HypothesisState = final_assessment["winning_hypothesis"]

        # --- Agent 6: Code Repair Agent ---
        t0 = time.perf_counter()
        patch = self.repair_engine.generate_patch(
            winner.key,
            evidence_summary="; ".join(winner.supporting_evidence[-2:]),
        )
        record(
            "Code Repair Agent",
            "code_repair",
            f"Synthesized patch via {patch['provider']} for {patch['target_file']} (AST security_passed={patch['security_passed']}). Production untouched.",
            (time.perf_counter() - t0) * 1000.0,
            {"target_file": patch["target_file"], "provider": patch["provider"], "security_passed": patch["security_passed"]},
        )

        # --- Agent 7: Verification Agent ---
        t0 = time.perf_counter()
        verification = self.verification_engine.verify_patch(
            bug_id=bug_id,
            target_file=patch["target_file"],
            patched_code=patch["patched_code"],
            security_passed=patch["security_passed"],
        )
        record(
            "Verification Agent",
            "verification",
            f"Sandbox ({verification['sandbox_mode']}) verified={verification['verified']} "
            f"(unit={verification['unit_tests_passed']}/{verification['unit_tests_total']}, "
            f"regression={verification['regression_passed']}/{verification['regression_total']}, "
            f"reliability={verification['reliability_score']:.2f}).",
            (time.perf_counter() - t0) * 1000.0,
            {"sandbox_mode": verification["sandbox_mode"], "verified": verification["verified"], "reliability": verification["reliability_score"]},
        )

        diagnosis_time_ms = round((time.perf_counter() - t_total) * 1000.0, 2)
        root_cause_correct = winner.key == spec["expected_hypothesis_key"]

        # --- Continual Learning Memory Update ---
        if save_to_memory:
            self.case_memory.add_case(
                incident_id=incident_id,
                bug_id=bug_id,
                service=winner.service,
                category=winner.category,
                symptom_text=combined_log_text or " ".join(spec["symptoms"]),
                winning_hypothesis=winner.key,
                patch_summary=patch["summary"],
                verified=bool(verification["verified"]),
                regression_detected=bool(verification["regression_detected"]),
                diagnosis_time_ms=diagnosis_time_ms,
            )

        # --- Agent 8: Reporting Agent ---
        t0 = time.perf_counter()
        report_md = self._build_markdown_report(
            incident_id=incident_id,
            spec=spec,
            winner=winner,
            assessment=final_assessment,
            experiments=executed_experiments,
            patch=patch,
            verification=verification,
            gnn_backend=gnn_res["backend"],
            memory_hits=similar_cases,
            diagnosis_time_ms=diagnosis_time_ms,
        )
        record(
            "Reporting Agent",
            "reporting",
            f"Generated technical post-mortem report for {incident_id} (root_cause_match={root_cause_correct}).",
            (time.perf_counter() - t0) * 1000.0,
            {"report_length": len(report_md)},
        )

        graph_payload = self.graph_localizer.get_graph_payload(
            anomaly_scores=anom_scores,
            gnn_scores=gnn_score_map,
            root_cause_node=winner.root_node,
        )

        return {
            "incident_id": incident_id,
            "bug_id": bug_id,
            "title": spec["title"],
            "service": spec["service"],
            "severity": spec["severity"],
            "category": spec["category"],
            "status": "verified_fix_ready" if verification["verified"] else "repair_rejected",
            "diagnosis_time_ms": diagnosis_time_ms,
            "root_cause_node": winner.root_node,
            "expected_root_cause_node": spec["root_cause_node"],
            "winning_hypothesis_key": winner.key,
            "root_cause_correct": root_cause_correct,
            "confidence": final_assessment["confidence"],
            "uncertainty_entropy": final_assessment["uncertainty_entropy"],
            "abstained": final_assessment["abstained"],
            "verdict": final_assessment["verdict"],
            "experiment_count": len(executed_experiments),
            "experiment_cost": round(total_exp_cost, 3),
            "anomalies": [a.to_dict() for a in anoms.values()],
            "gnn_localization": gnn_res,
            "graph": graph_payload,
            "logs": error_logs[:25],
            "spans": window["spans"][:25],
            "hypotheses": [h.to_dict(is_selected=(h.key == winner.key)) for h in final_assessment["ranked_hypotheses"]],
            "experiments": executed_experiments,
            "patch": patch,
            "verification": verification,
            "similar_cases": similar_cases,
            "agent_events": [e.to_dict() for e in events],
            "report_markdown": report_md,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    def _build_markdown_report(
        self,
        incident_id: str,
        spec: Dict[str, Any],
        winner: HypothesisState,
        assessment: Dict[str, Any],
        experiments: List[Dict[str, Any]],
        patch: Dict[str, Any],
        verification: Dict[str, Any],
        gnn_backend: str,
        memory_hits: List[Dict[str, Any]],
        diagnosis_time_ms: float,
    ) -> str:
        exp_lines = "\n".join(
            f"- **{e['probe_id']}** (EIG `{e['expected_info_gain']:.4f}`, cost `{e['cost']}`, risk `{e['risk_score']}`): **{e['outcome'].upper()}** — {e['observed_summary']}"
            for e in experiments
        ) or "- No experiments executed (ablation mode)."
        mem_lines = "\n".join(
            f"- `{m['incident_id']}` ({m['bug_id']}, sim=`{m['similarity']:.3f}`): {m['winning_hypothesis']}"
            for m in memory_hits
        ) or "- No prior similar incidents retrieved."
        return f"""# AEGIS Autonomous Investigation Report — {incident_id}

## Executive Summary
- **Target Incident**: `{spec['bug_id']}` — {spec['title']}
- **Severity**: `{spec['severity'].upper()}`
- **Localized Root Cause Node**: `{winner.root_node}` (`{winner.service}`)
- **Winning Hypothesis**: `{winner.key}` — {winner.title}
- **Calibrated Posterior Confidence**: `{assessment['confidence']:.2%}`
- **Normalized Epistemic Uncertainty**: `{assessment['uncertainty_entropy']:.4f}`
- **Abstention Triggered**: `{assessment['abstained']}`
- **Diagnosis Time**: `{diagnosis_time_ms:.1f} ms`
- **Localization Engine**: `{gnn_backend}`
- **Verification Sandbox**: `{verification['sandbox_mode']}`

## Evidence-Guided Counterfactual Reasoning
{assessment['verdict']}

### Executed Probes
{exp_lines}

### Continual Memory Matches
{mem_lines}

## Autonomous Code Repair
- **Target File**: `{patch['target_file']}` (Production modified: `False`)
- **Provider**: `{patch['provider']}`
- **Summary**: {patch['summary']}
- **Rationale**: {patch['rationale']}
- **AST Security Gate**: `{'PASSED' if patch['security_passed'] else 'REJECTED'}`

```diff
{patch['unified_diff'].strip()}
```

## Verification Proof
- **Status**: `{'VERIFIED' if verification['verified'] else 'REJECTED'}`
- **Unit Tests**: `{verification['unit_tests_passed']}/{verification['unit_tests_total']}`
- **Regression Tests**: `{verification['regression_passed']}/{verification['regression_total']}`
- **Regression Detected**: `{verification['regression_detected']}`
- **Repair Reliability Score**: `{verification['reliability_score']:.2%}`

```text
{verification['test_output']}
```
"""
