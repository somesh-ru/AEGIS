"""AEGIS FastAPI Backend — connects real ML, GNN, EGCAD agents, sandbox, and memory to the dashboard."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import AegisOrchestrator
from anomaly_detection import AnomalyDetector
from code_repair import ModularLLMProvider
from continual_learning import CaseMemoryStore
from experiments.run_benchmarks import run_all_benchmarks
from graph_engine import GraphRootCauseLocalizer
from microservices.catalog import BUG_CATALOG, CORE_SERVICES, get_bug_spec
from microservices.cluster import MicroserviceCluster
from verification import detect_sandbox_mode

app = FastAPI(
    title="AEGIS Autonomous AI Debugging API",
    version="1.0.0",
    description="Evidence-Guided Counterfactual Autonomous Debugging (EGCAD) platform API.",
)

origins = os.getenv("AEGIS_CORS_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if "*" in origins else origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class InvestigateRequest(BaseModel):
    bug_id: str = Field(..., description="Injectable bug ID (e.g. BUG-001)")
    max_experiments: int = Field(3, ge=0, le=6)
    use_graph: bool = True
    use_experiments: bool = True
    use_memory: bool = True


# Runtime state (fast in-process initialization with lazy model warmup)
class RuntimeState:
    def __init__(self) -> None:
        self.anomaly_detector = AnomalyDetector(seed=42)
        self.graph_localizer = GraphRootCauseLocalizer(seed=42)
        self.case_memory = CaseMemoryStore()
        self.llm_provider = ModularLLMProvider()
        self.orchestrator = AegisOrchestrator(
            anomaly_detector=self.anomaly_detector,
            graph_localizer=self.graph_localizer,
            case_memory=self.case_memory,
        )
        self.active_bug_flags: Dict[str, bool] = {}
        self.live_cluster = MicroserviceCluster(bug_flags={}, seed=101)
        self.telemetry_history: List[Dict[str, Any]] = []
        self.incidents: List[Dict[str, Any]] = []
        self.incidents_by_id: Dict[str, Dict[str, Any]] = {}
        self.last_window: Optional[Dict[str, Any]] = None
        self._initialized = False

    def ensure_initialized(self) -> None:
        if self._initialized:
            return
        self.orchestrator.ensure_warm()
        # Seed 8 real healthy telemetry ticks so charts render real measured values immediately.
        for _ in range(8):
            self.record_telemetry_tick()
        # Pre-run 2 real incidents into memory/history so dashboard opens with authentic verified data.
        for seed_bug in ("BUG-001", "BUG-003"):
            inc = self.orchestrator.investigate(bug_id=seed_bug, max_experiments=2, save_to_memory=True)
            self._store_incident(inc)
        self._initialized = True

    def _store_incident(self, inc: Dict[str, Any]) -> None:
        self.incidents.insert(0, inc)
        self.incidents_by_id[inc["incident_id"]] = inc
        if len(self.incidents) > 40:
            dropped = self.incidents.pop()
            self.incidents_by_id.pop(dropped["incident_id"], None)

    def record_telemetry_tick(self) -> Dict[str, Any]:
        self.live_cluster.set_bug_flags(self.active_bug_flags)
        warmup = 160 if self.active_bug_flags.get("BUG-004") else 0
        window = self.live_cluster.collect_window(n_requests=6, warmup_auth=warmup)
        anoms = self.anomaly_detector.score_window(window["services"])
        tick = {
            "timestamp": time.strftime("%H:%M:%S", time.gmtime()),
            "active_bugs": [k for k, v in self.active_bug_flags.items() if v],
            "request_count": window["request_count"],
            "error_count": window["error_count"],
            "services": window["services"],
            "anomalies": {k: v.to_dict() for k, v in anoms.items()},
            "logs": window["logs"][-20:],
            "spans": window["spans"][-15:],
        }
        self.last_window = tick
        self.telemetry_history.append(tick)
        if len(self.telemetry_history) > 30:
            self.telemetry_history.pop(0)
        return tick


state = RuntimeState()


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "aegis-backend", "version": "1.0.0"}


@app.get("/api/system/capabilities")
def capabilities() -> Dict[str, Any]:
    state.ensure_initialized()
    return {
        "gnn_backend": state.graph_localizer.backend,
        "vector_memory_backend": state.case_memory.backend,
        "sandbox_mode": detect_sandbox_mode(),
        "llm_provider": state.llm_provider.active_provider(),
        "anomaly_models": ["IsolationForest", "Robust MAD Z-Score", "EWMA Drift"],
        "agents": [
            "Monitoring Agent",
            "Log Analysis Agent",
            "Code Analysis Agent",
            "Root Cause Agent",
            "Experimentation Agent",
            "Code Repair Agent",
            "Verification Agent",
            "Reporting Agent",
        ],
        "services": CORE_SERVICES,
        "database_mode": "postgresql" if os.getenv("AEGIS_DATABASE_URL", "").startswith("postgres") else "in_memory_sqlite_ready",
        "innovation": "Evidence-Guided Counterfactual Autonomous Debugging (EGCAD)",
    }


@app.get("/api/bugs")
def list_bugs() -> Dict[str, Any]:
    return {
        "bugs": BUG_CATALOG,
        "active_bugs": [k for k, v in state.active_bug_flags.items() if v],
    }


@app.get("/api/telemetry/live")
def live_telemetry() -> Dict[str, Any]:
    state.ensure_initialized()
    latest = state.record_telemetry_tick()
    return {
        "latest": latest,
        "history": state.telemetry_history,
        "active_bugs": [k for k, v in state.active_bug_flags.items() if v],
    }


@app.post("/api/telemetry/inject/{bug_id}")
def inject_bug(bug_id: str) -> Dict[str, Any]:
    state.ensure_initialized()
    spec = get_bug_spec(bug_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown bug_id: {bug_id}")
    state.active_bug_flags = {bug_id: True}
    latest = state.record_telemetry_tick()
    return {"injected": bug_id, "bug": spec, "latest": latest}


@app.post("/api/telemetry/clear")
def clear_bugs() -> Dict[str, Any]:
    state.ensure_initialized()
    state.active_bug_flags = {}
    latest = state.record_telemetry_tick()
    return {"active_bugs": [], "latest": latest}


@app.get("/api/graph")
def dependency_graph() -> Dict[str, Any]:
    state.ensure_initialized()
    tick = state.last_window or state.record_telemetry_tick()
    anom_map = {k: v["anomaly_score"] for k, v in tick["anomalies"].items()}
    gnn_res = state.graph_localizer.localize(anom_map, tick["services"], tick["logs"])
    gnn_scores = {r["node_id"]: r["gnn_score"] for r in gnn_res["rankings"]}
    payload = state.graph_localizer.get_graph_payload(
        anomaly_scores=anom_map,
        gnn_scores=gnn_scores,
        root_cause_node=gnn_res["top_node"] if any(v >= 0.56 for v in anom_map.values()) else None,
    )
    payload["rankings"] = gnn_res["rankings"]
    payload["loss_history"] = gnn_res["loss_history"]
    return payload


@app.post("/api/investigate")
def investigate(req: InvestigateRequest) -> Dict[str, Any]:
    state.ensure_initialized()
    if get_bug_spec(req.bug_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown bug_id: {req.bug_id}")
    state.active_bug_flags = {req.bug_id: True}
    state.record_telemetry_tick()
    inc = state.orchestrator.investigate(
        bug_id=req.bug_id,
        max_experiments=req.max_experiments,
        use_graph=req.use_graph,
        use_experiments=req.use_experiments,
        use_memory=req.use_memory,
        save_to_memory=True,
    )
    state._store_incident(inc)
    return inc


@app.get("/api/incidents")
def list_incidents() -> Dict[str, Any]:
    state.ensure_initialized()
    summaries = [
        {
            "incident_id": i["incident_id"],
            "bug_id": i["bug_id"],
            "title": i["title"],
            "service": i["service"],
            "severity": i["severity"],
            "status": i["status"],
            "root_cause_node": i["root_cause_node"],
            "winning_hypothesis_key": i["winning_hypothesis_key"],
            "root_cause_correct": i["root_cause_correct"],
            "confidence": i["confidence"],
            "uncertainty_entropy": i["uncertainty_entropy"],
            "abstained": i["abstained"],
            "diagnosis_time_ms": i["diagnosis_time_ms"],
            "experiment_count": i["experiment_count"],
            "verified": i["verification"]["verified"],
            "regression_detected": i["verification"]["regression_detected"],
            "timestamp": i["timestamp"],
        }
        for i in state.incidents
    ]
    return {"incidents": summaries, "total": len(summaries)}


@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str) -> Dict[str, Any]:
    state.ensure_initialized()
    inc = state.incidents_by_id.get(incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail=f"Incident not found: {incident_id}")
    return inc


@app.get("/api/history")
def debugging_history() -> Dict[str, Any]:
    state.ensure_initialized()
    return {
        "stats": state.case_memory.stats(),
        "cases": list(reversed(state.case_memory.cases)),
    }


@app.get("/api/history/search")
def search_history(q: str = Query(..., min_length=2), top_k: int = Query(5, ge=1, le=10)) -> Dict[str, Any]:
    state.ensure_initialized()
    return {
        "query": q,
        "backend": state.case_memory.backend,
        "matches": state.case_memory.search_similar(q, top_k=top_k, min_similarity=0.05),
    }


@app.get("/api/benchmarks")
def get_benchmarks() -> Dict[str, Any]:
    eval_path = ROOT / "research" / "evaluation_results.json"
    if eval_path.exists():
        return json.loads(eval_path.read_text(encoding="utf-8"))
    return run_all_benchmarks()


@app.post("/api/benchmarks/run")
def trigger_benchmarks() -> Dict[str, Any]:
    state.ensure_initialized()
    return run_all_benchmarks()


@app.get("/api/metrics/summary")
def metrics_summary() -> Dict[str, Any]:
    state.ensure_initialized()
    total = len(state.incidents)
    verified = sum(1 for i in state.incidents if i["verification"]["verified"])
    correct = sum(1 for i in state.incidents if i["root_cause_correct"])
    avg_diag = sum(i["diagnosis_time_ms"] for i in state.incidents) / max(1, total)
    avg_conf = sum(i["confidence"] for i in state.incidents) / max(1, total)
    avg_unc = sum(i["uncertainty_entropy"] for i in state.incidents) / max(1, total)
    tick = state.last_window or {}
    anomalies_now = sum(1 for a in tick.get("anomalies", {}).values() if a.get("is_anomaly"))
    return {
        "total_incidents": total,
        "verified_repairs": verified,
        "rca_accuracy_live": round(correct / max(1, total), 4),
        "avg_diagnosis_time_ms": round(avg_diag, 1),
        "avg_confidence": round(avg_conf, 4),
        "avg_uncertainty": round(avg_unc, 4),
        "active_anomalies": anomalies_now,
        "active_bugs": [k for k, v in state.active_bug_flags.items() if v],
        "memory_cases": len(state.case_memory.cases),
        "gnn_backend": state.graph_localizer.backend,
        "sandbox_mode": detect_sandbox_mode(),
    }
