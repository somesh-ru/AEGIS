"""AEGIS unit and integration tests covering every core AI and repair module."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from agents import AegisOrchestrator
from anomaly_detection import AnomalyDetector
from backend.main import app
from code_repair import CodeRepairEngine, scan_patch_security
from continual_learning import CaseMemoryStore
from graph_engine import GraphRootCauseLocalizer
from microservices.catalog import BUG_CATALOG
from microservices.cluster import MicroserviceCluster


def test_microservice_bug_reproduction() -> None:
    # BUG-003 null discount reproduces TypeError when enabled
    c_bug = MicroserviceCluster(bug_flags={"BUG-003": True})
    res = c_bug.execute_checkout(guest=True)
    assert not res.ok
    assert "TypeError" in (res.error or "")

    # Healthy cluster passes
    c_ok = MicroserviceCluster(bug_flags={})
    res_ok = c_ok.execute_checkout(guest=True)
    assert res_ok.ok


def test_anomaly_detector_detects_faulty_window() -> None:
    det = AnomalyDetector(seed=42)
    det.fit_from_cluster(n_windows=20)

    faulty = MicroserviceCluster(bug_flags={"BUG-001": True}, seed=7)
    window = faulty.collect_window(n_requests=8)
    scores = det.score_window(window["services"])
    assert any(s.is_anomaly for s in scores.values())


def test_gnn_localizer_trains_and_ranks() -> None:
    gnn = GraphRootCauseLocalizer(seed=42)
    metrics = gnn.train(epochs=80, lr=0.09)
    assert metrics["samples"] == len(BUG_CATALOG) * 4
    assert metrics["final_loss"] >= 0.0
    assert metrics["train_accuracy"] >= 0.5


def test_security_scanner_blocks_unsafe_patch() -> None:
    safe, findings = scan_patch_security("def f(x):\n    return x + 1\n")
    assert safe and not findings

    unsafe, u_findings = scan_patch_security("import os\ndef f(x):\n    return eval(x)\n")
    assert not unsafe and len(u_findings) >= 1


def test_full_end_to_end_orchestrator_all_bugs() -> None:
    orch = AegisOrchestrator()
    orch.ensure_warm()
    for bug in BUG_CATALOG:
        inc = orch.investigate(bug_id=bug["bug_id"], max_experiments=3, save_to_memory=True)
        assert inc["root_cause_correct"], f"Failed RCA for {bug['bug_id']}: got {inc['winning_hypothesis_key']}"
        assert inc["verification"]["verified"], f"Failed verification for {bug['bug_id']}"
        assert not inc["verification"]["regression_detected"]
        assert inc["patch"]["production_modified"] is False
        assert len(inc["agent_events"]) >= 7


def test_continual_memory_similarity_search() -> None:
    mem = CaseMemoryStore()
    mem.add_case(
        incident_id="INC-TEST1",
        bug_id="BUG-001",
        service="payment_service",
        category="timeout_cascade",
        symptom_text="GatewayTimeout 504 payment_service retry storm",
        winning_hypothesis="payment_timeout_mismatch",
        patch_summary="Increase timeout to 250ms",
        verified=True,
        regression_detected=False,
    )
    hits = mem.search_similar("payment_service 504 timeout retry", top_k=2)
    assert len(hits) == 1
    assert hits[0]["bug_id"] == "BUG-001"


def test_code_repair_does_not_mutate_production() -> None:
    engine = CodeRepairEngine()
    target = ROOT / "microservices/services/order_service.py"
    before = target.read_text(encoding="utf-8")
    patch = engine.generate_patch("order_null_discount")
    after = target.read_text(encoding="utf-8")
    assert before == after
    assert patch["security_passed"] is True
    assert "--- a/" in patch["unified_diff"]


def test_fastapi_endpoints() -> None:
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    caps = client.get("/api/system/capabilities").json()
    assert len(caps["agents"]) == 8
    bugs = client.get("/api/bugs").json()
    assert len(bugs["bugs"]) == 6
    inv = client.post("/api/investigate", json={"bug_id": "BUG-002", "max_experiments": 3})
    assert inv.status_code == 200
    body = inv.json()
    assert body["winning_hypothesis_key"] == "inventory_missing_lock"
    assert body["verification"]["verified"] is True
