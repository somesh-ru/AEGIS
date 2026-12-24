"""Information-theoretic counterfactual experiment selector and real isolated probe runner."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from microservices.cluster import MicroserviceCluster
from ml_models import shannon_entropy
from root_cause_analysis import HypothesisState


@dataclass
class ProbeSpec:
    probe_id: str
    title: str
    target_service: str
    target_hypothesis: str
    cost: float  # normalized compute/latency cost
    risk_score: float  # [0, 1] safety risk score (<=0.45 allowed)
    description: str
    runner: Callable[[MicroserviceCluster], Dict[str, Any]]


def _probe_timeout_relaxation(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: raise timeout budget on isolated payment instance and compare 504 rate."""
    base = cluster.payments.charge_payment("probe-t1", 45.0, gateway_latency_ms=52.0, retry_count=2)
    relaxed = cluster.payments.charge_payment(
        "probe-t2", 45.0, gateway_latency_ms=52.0, timeout_budget_ms=250.0, retry_count=0
    )
    resolved_by_relax = (base.get("status_code") == 504) and bool(relaxed.get("ok"))
    return {
        "positive": resolved_by_relax,
        "summary": (
            f"Timeout probe: baseline={base.get('status_code')} ({base.get('latency_ms')}ms) -> "
            f"relaxed={relaxed.get('status_code')} ({relaxed.get('latency_ms')}ms)"
        ),
        "metrics": {"baseline_status": base.get("status_code"), "relaxed_status": relaxed.get("status_code"), "delta_ms": round(float(base.get("latency_ms", 0)) - float(relaxed.get("latency_ms", 0)), 2)},
    }


def _probe_pool_error_cycle(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: send transient declined cards to isolated payment service and track pool leak."""
    cluster.payments.reset_pool()
    for i in range(6):
        cluster.payments.acquire_and_write_ledger(f"probe-pool-{i}", 19.0, simulate_card_error=True)
    util = cluster.payments.pool_utilization()
    leaked = cluster.payments.leaked_connections
    positive = leaked > 0 or util >= 0.5
    return {
        "positive": positive,
        "summary": f"Pool leak probe: after 6 transient card errors, leaked={leaked}, pool_utilization={util * 100:.0f}%",
        "metrics": {"leaked_connections": leaked, "pool_utilization": util},
    }


def _probe_inventory_concurrency(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: run real 10-thread reservation burst against isolated inventory service."""
    res = cluster.inventory.run_concurrency_probe(initial_stock=4, workers=10)
    return {
        "positive": bool(res["oversold"]),
        "summary": (
            f"Concurrency probe: stock=4, workers=10, accepted={res['accepted']}, "
            f"final_stock={res['final_stock']}, oversold={res['oversold']}"
        ),
        "metrics": res,
    }


def _probe_null_discount(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: compare guest checkout (discount=None) vs explicit coupon object."""
    none_failed = False
    try:
        cluster.orders.compute_order_total(100.0, discount=None)
    except TypeError:
        none_failed = True
    with_coupon = cluster.orders.compute_order_total(100.0, discount={"percent": 10.0})
    return {
        "positive": none_failed,
        "summary": f"Null discount probe: discount=None crashed={none_failed}, with_coupon_total={with_coupon}",
        "metrics": {"none_crashed": none_failed, "with_coupon_total": with_coupon},
    }


def _probe_ledger_checksum(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: compare exact Decimal-equivalent case (0.1 + 0.2 == 0.3) against integer sum."""
    frac = cluster.orders.verify_ledger_checksum([0.1, 0.2], 0.3)
    exact = cluster.orders.verify_ledger_checksum([1.0, 2.0], 3.0)
    positive = (not frac["matches"]) and bool(exact["matches"])
    return {
        "positive": positive,
        "summary": f"Checksum probe: 0.1+0.2==0.3 -> {frac['matches']} (mode={frac['mode']}), 1+2==3 -> {exact['matches']}",
        "metrics": {"fractional_match": frac["matches"], "integer_match": exact["matches"], "mode": frac["mode"]},
    }


def _probe_auth_memory_growth(cluster: MicroserviceCluster) -> Dict[str, Any]:
    """Counterfactual: issue 220 auth verifications and measure audit cache growth & RSS delta."""
    cluster.auth.reset_state()
    mem_before = cluster.auth.estimated_memory_mb()
    for i in range(220):
        cluster.auth.verify_token(f"probe-u-{i}", f"tok-{i}")
    mem_after = cluster.auth.estimated_memory_mb()
    size_after = cluster.auth.audit_cache_size()
    growth = round(mem_after - mem_before, 2)
    positive = size_after > cluster.auth.MAX_AUDIT_ENTRIES and growth > 50.0
    return {
        "positive": positive,
        "summary": f"Memory retention probe: 220 tokens -> cache_size={size_after} (cap={cluster.auth.MAX_AUDIT_ENTRIES}), growth=+{growth}MB",
        "metrics": {"cache_size": size_after, "memory_growth_mb": growth, "cap": cluster.auth.MAX_AUDIT_ENTRIES},
    }


PROBE_REGISTRY: List[ProbeSpec] = [
    ProbeSpec(
        probe_id="EXP-TIMEOUT-RELAX",
        title="Counterfactual Timeout Relaxation Replay",
        target_service="payment_service",
        target_hypothesis="payment_timeout_mismatch",
        cost=1.1,
        risk_score=0.12,
        description="Replays checkout against an isolated payment instance with timeout raised from 20ms to 250ms.",
        runner=_probe_timeout_relaxation,
    ),
    ProbeSpec(
        probe_id="EXP-POOL-CYCLE",
        title="Transient Error Pool Retention Probe",
        target_service="payment_service",
        target_hypothesis="payment_pool_leak",
        cost=1.0,
        risk_score=0.15,
        description="Triggers 6 declined authorizations in isolation to check whether DB connections return to payment_pool.",
        runner=_probe_pool_error_cycle,
    ),
    ProbeSpec(
        probe_id="EXP-INV-RACE",
        title="Bounded Concurrency Reservation Stress",
        target_service="inventory_service",
        target_hypothesis="inventory_missing_lock",
        cost=1.35,
        risk_score=0.18,
        description="Executes 10 concurrent reservations against SKU-PROBE (stock=4) to verify atomicity.",
        runner=_probe_inventory_concurrency,
    ),
    ProbeSpec(
        probe_id="EXP-NULL-DISCOUNT",
        title="Guest Checkout Null-Payload Counterfactual",
        target_service="order_service",
        target_hypothesis="order_null_discount",
        cost=0.7,
        risk_score=0.05,
        description="Compares compute_order_total(discount=None) against an explicit coupon object.",
        runner=_probe_null_discount,
    ),
    ProbeSpec(
        probe_id="EXP-FLOAT-CHECKSUM",
        title="Fractional Ledger Checksum Invariant Test",
        target_service="order_service",
        target_hypothesis="order_float_precision",
        cost=0.75,
        risk_score=0.04,
        description="Tests verify_ledger_checksum([0.1, 0.2], 0.3) vs integer totals.",
        runner=_probe_ledger_checksum,
    ),
    ProbeSpec(
        probe_id="EXP-AUTH-MEMGROW",
        title="Session Cache Cardinality & RSS Slope Probe",
        target_service="auth_service",
        target_hypothesis="auth_unbounded_cache",
        cost=1.4,
        risk_score=0.10,
        description="Streams 220 isolated token checks to verify bounded eviction vs monotonic growth.",
        runner=_probe_auth_memory_growth,
    ),
]


def _likelihood_model(probe: ProbeSpec, hypotheses: List[HypothesisState], outcome_positive: bool) -> Dict[str, float]:
    likes: Dict[str, float] = {}
    for h in hypotheses:
        if h.key == probe.target_hypothesis:
            likes[h.key] = 0.92 if outcome_positive else 0.06
        else:
            likes[h.key] = 0.08 if outcome_positive else 0.32
    return likes


def compute_expected_information_gain(
    probe: ProbeSpec,
    hypotheses: List[HypothesisState],
    lambda_cost: float = 0.6,
    lambda_risk: float = 1.4,
) -> Dict[str, float]:
    """Computes EIG(e) = H(P) - E_o[H(P | e, o)] and safety-weighted utility."""
    probs = [h.posterior_prob for h in hypotheses]
    h_prior = shannon_entropy(probs)

    p_pos_given_h = _likelihood_model(probe, hypotheses, True)
    p_neg_given_h = _likelihood_model(probe, hypotheses, False)

    p_pos = sum(p * p_pos_given_h[h.key] for h, p in zip(hypotheses, probs))
    p_neg = max(1e-9, 1.0 - p_pos)

    post_pos = [(p * p_pos_given_h[h.key]) / max(1e-9, p_pos) for h, p in zip(hypotheses, probs)]
    post_neg = [(p * p_neg_given_h[h.key]) / p_neg for h, p in zip(hypotheses, probs)]

    expected_post_h = p_pos * shannon_entropy(post_pos) + p_neg * shannon_entropy(post_neg)
    eig = max(0.0, h_prior - expected_post_h)
    denom = max(0.15, lambda_cost * probe.cost + lambda_risk * probe.risk_score)
    utility = eig / denom
    return {
        "eig": round(eig, 5),
        "p_positive": round(p_pos, 4),
        "cost": probe.cost,
        "risk_score": probe.risk_score,
        "selection_score": round(utility, 5),
    }


class ExperimentationEngine:
    """Selects safe, maximally informative probes and executes them in isolation."""

    def __init__(self, max_risk: float = 0.45) -> None:
        self.max_risk = max_risk

    def rank_candidates(
        self,
        hypotheses: List[HypothesisState],
        already_run: set[str],
    ) -> List[Dict[str, Any]]:
        ranked = []
        for probe in PROBE_REGISTRY:
            if probe.probe_id in already_run or probe.risk_score > self.max_risk:
                continue
            metrics = compute_expected_information_gain(probe, hypotheses)
            ranked.append(
                {
                    "probe_id": probe.probe_id,
                    "title": probe.title,
                    "target_service": probe.target_service,
                    "target_hypothesis": probe.target_hypothesis,
                    **metrics,
                }
            )
        ranked.sort(key=lambda r: r["selection_score"], reverse=True)
        return ranked

    def run_probe(
        self,
        probe_id: str,
        active_bug_flags: Dict[str, bool],
        hypotheses: List[HypothesisState],
    ) -> Dict[str, Any]:
        spec = next((p for p in PROBE_REGISTRY if p.probe_id == probe_id), None)
        if spec is None:
            raise ValueError(f"Unknown probe_id: {probe_id}")

        t0 = time.perf_counter()
        eig_info = compute_expected_information_gain(spec, hypotheses)
        # Always run against a fresh isolated instance — never mutates live cluster state.
        isolated_cluster = MicroserviceCluster(bug_flags=dict(active_bug_flags), seed=77)
        result = spec.runner(isolated_cluster)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        likelihoods = _likelihood_model(spec, hypotheses, bool(result["positive"]))

        return {
            "probe_id": spec.probe_id,
            "title": spec.title,
            "target_service": spec.target_service,
            "hypothesis_tested": spec.target_hypothesis,
            "expected_info_gain": eig_info["eig"],
            "cost": spec.cost,
            "risk_score": spec.risk_score,
            "selection_score": eig_info["selection_score"],
            "outcome": "confirmed" if result["positive"] else "refuted",
            "positive": bool(result["positive"]),
            "observed_summary": result["summary"],
            "raw_metrics": result["metrics"],
            "likelihoods": likelihoods,
            "duration_ms": duration_ms,
        }
