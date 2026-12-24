"""Evidence-Guided Counterfactual Autonomous Debugging (EGCAD) Reasoning Engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ml_models import normalized_entropy, shannon_entropy, softmax


HYPOTHESIS_LIBRARY: List[Dict[str, Any]] = [
    {
        "key": "payment_timeout_mismatch",
        "service": "payment_service",
        "root_node": "payment_service",
        "category": "timeout_cascade",
        "title": "Aggressive payment timeout triggers gateway retry storm",
        "description": "payment_service timeout_budget_ms (20ms) is smaller than downstream latency (~50ms), causing 504s amplified by api_gateway retries.",
        "keywords": ["timeout", "504", "gatewaytimeout", "retries", "retry", "latency"],
        "target_file": "microservices/services/payment_service.py",
        "bug_id": "BUG-001",
    },
    {
        "key": "payment_pool_leak",
        "service": "payment_service",
        "root_node": "payment_pool",
        "category": "resource_leak",
        "title": "DB connection leaked on card error path exhausts payment_pool",
        "description": "Connection release is missing a finally guard, so transient validation failures drain payment_pool to 100%.",
        "keywords": ["pool", "poolexhausted", "503", "connection", "leaked", "carddeclined"],
        "target_file": "microservices/services/payment_service.py",
        "bug_id": "BUG-005",
    },
    {
        "key": "inventory_missing_lock",
        "service": "inventory_service",
        "root_node": "inventory_service",
        "category": "race_condition",
        "title": "Non-atomic stock decrement enables concurrent oversell",
        "description": "reserve_stock checks and decrements stock without acquiring threading.Lock(), causing negative stock under parallel load.",
        "keywords": ["negative stock", "integrityerror", "concurrent", "race", "oversell", "inventory"],
        "target_file": "microservices/services/inventory_service.py",
        "bug_id": "BUG-002",
    },
    {
        "key": "order_null_discount",
        "service": "order_service",
        "root_node": "order_service",
        "category": "null_dereference",
        "title": "Unguarded None discount crashes guest checkout",
        "description": "compute_order_total indexes discount['percent'] without checking for None on guest checkouts.",
        "keywords": ["nonetype", "typeerror", "subscriptable", "discount", "500"],
        "target_file": "microservices/services/order_service.py",
        "bug_id": "BUG-003",
    },
    {
        "key": "order_float_precision",
        "service": "order_service",
        "root_node": "orders_db",
        "category": "precision_mismatch",
        "title": "IEEE-754 float sum drifts from ledger checksum",
        "description": "verify_ledger_checksum uses binary float equality instead of Decimal, rejecting valid totals such as 0.1 + 0.2.",
        "keywords": ["checksum", "0.30000000000000004", "409", "mismatch", "ledger", "float"],
        "target_file": "microservices/services/order_service.py",
        "bug_id": "BUG-006",
    },
    {
        "key": "auth_unbounded_cache",
        "service": "auth_service",
        "root_node": "session_cache",
        "category": "memory_leak",
        "title": "Unbounded session audit cache leaks memory & triggers GC stalls",
        "description": "record_session_audit appends raw token payloads to an uncapped list without TTL/LRU eviction.",
        "keywords": ["session_cache", "cardinality", "memory_mb", "exceeding cap", "auth_service", "leak"],
        "target_file": "microservices/services/auth_service.py",
        "bug_id": "BUG-004",
    },
]


@dataclass
class HypothesisState:
    key: str
    service: str
    root_node: str
    category: str
    title: str
    description: str
    target_file: str
    bug_id: str
    prior_prob: float
    posterior_prob: float
    supporting_evidence: List[str] = field(default_factory=list)
    contradicting_evidence: List[str] = field(default_factory=list)
    prob_history: List[float] = field(default_factory=list)

    def to_dict(self, is_selected: bool = False) -> Dict[str, Any]:
        return {
            "key": self.key,
            "service": self.service,
            "root_node": self.root_node,
            "category": self.category,
            "title": self.title,
            "description": self.description,
            "target_file": self.target_file,
            "bug_id": self.bug_id,
            "prior_prob": round(self.prior_prob, 4),
            "posterior_prob": round(self.posterior_prob, 4),
            "supporting_evidence": list(self.supporting_evidence),
            "contradicting_evidence": list(self.contradicting_evidence),
            "prob_history": [round(p, 4) for p in self.prob_history],
            "is_selected": is_selected,
        }


class EGCADReasoningEngine:
    """Maintains calibrated Bayesian beliefs over competing root-cause hypotheses."""

    def __init__(self, uncertainty_threshold: float = 0.45, min_confidence: float = 0.65) -> None:
        self.uncertainty_threshold = uncertainty_threshold
        self.min_confidence = min_confidence

    def generate_hypotheses(
        self,
        gnn_scores: Dict[str, float],
        log_text: str,
        service_metrics: Dict[str, Dict[str, float]],
        memory_boosts: Optional[Dict[str, float]] = None,
        use_graph_priors: bool = True,
        use_log_signals: bool = True,
    ) -> List[HypothesisState]:
        lower_log = log_text.lower()
        boosts = memory_boosts or {}
        logits: List[float] = []
        evidence_per_hyp: List[List[str]] = []

        for spec in HYPOTHESIS_LIBRARY:
            logit = 0.0
            evidence: List[str] = []

            if use_graph_priors:
                g_score = float(gnn_scores.get(spec["root_node"], 0.0))
                s_score = float(gnn_scores.get(spec["service"], 0.0))
                combined_g = max(g_score, s_score * 0.85)
                logit += combined_g * 2.8
                if combined_g >= 0.16:
                    evidence.append(f"GNN localized {spec['root_node']} (p={combined_g:.2f})")

            if use_log_signals:
                kw_hits = [kw for kw in spec["keywords"] if kw in lower_log]
                if kw_hits:
                    logit += min(2.4, len(kw_hits) * 0.72)
                    evidence.append(f"Log signature matched: {', '.join(kw_hits[:3])}")

            # Weak telemetry hints
            m = service_metrics.get(spec["service"], {})
            if spec["key"] == "auth_unbounded_cache" and m.get("memory_mb", 0.0) > 140.0:
                logit += 1.2
                evidence.append(f"auth_service memory elevated ({m['memory_mb']:.1f} MB)")
            if spec["key"] == "payment_pool_leak" and m.get("pool_utilization", 0.0) >= 0.75:
                logit += 1.3
                evidence.append(f"payment_pool utilization high ({m['pool_utilization'] * 100:.0f}%)")
            if spec["key"] == "payment_timeout_mismatch" and m.get("latency_ms", 0.0) > 180.0:
                logit += 0.9
                evidence.append(f"payment_service latency spike ({m['latency_ms']:.1f} ms)")

            # Continual learning prior transfer
            if spec["key"] in boosts:
                b = float(boosts[spec["key"]])
                logit += b * 1.1
                evidence.append(f"Continual memory prior boost ({b:+.2f})")

            logits.append(logit)
            evidence_per_hyp.append(evidence)

        priors = softmax(logits, temperature=1.35)
        states: List[HypothesisState] = []
        for spec, p, ev in zip(HYPOTHESIS_LIBRARY, priors, evidence_per_hyp):
            states.append(
                HypothesisState(
                    key=spec["key"],
                    service=spec["service"],
                    root_node=spec["root_node"],
                    category=spec["category"],
                    title=spec["title"],
                    description=spec["description"],
                    target_file=spec["target_file"],
                    bug_id=spec["bug_id"],
                    prior_prob=p,
                    posterior_prob=p,
                    supporting_evidence=ev,
                    prob_history=[p],
                )
            )
        return states

    def update_beliefs(
        self,
        hypotheses: List[HypothesisState],
        likelihoods: Dict[str, float],
        observation_summary: str,
        positive_signal: bool,
        target_keys: List[str],
    ) -> Dict[str, float]:
        """Applies exact Bayes' rule across competing hypotheses and appends evidence ledger."""
        raw: List[float] = []
        for h in hypotheses:
            like = max(0.02, float(likelihoods.get(h.key, 0.25)))
            raw.append(h.posterior_prob * like)

        denom = sum(raw)
        if denom <= 0:
            denom = 1.0
        for h, unnorm in zip(hypotheses, raw):
            new_p = unnorm / denom
            h.posterior_prob = new_p
            h.prob_history.append(new_p)
            if h.key in target_keys:
                if positive_signal:
                    h.supporting_evidence.append(observation_summary)
                else:
                    h.contradicting_evidence.append(observation_summary)

        probs = [h.posterior_prob for h in hypotheses]
        return {
            "entropy_nats": round(shannon_entropy(probs), 4),
            "normalized_uncertainty": round(normalized_entropy(probs), 4),
        }

    def assess_conclusion(self, hypotheses: List[HypothesisState]) -> Dict[str, Any]:
        ranked = sorted(hypotheses, key=lambda h: h.posterior_prob, reverse=True)
        winner = ranked[0]
        probs = [h.posterior_prob for h in hypotheses]
        u = normalized_entropy(probs)
        abstained = (u > self.uncertainty_threshold) or (winner.posterior_prob < self.min_confidence)
        return {
            "winning_hypothesis": winner,
            "ranked_hypotheses": ranked,
            "confidence": round(winner.posterior_prob, 4),
            "uncertainty_entropy": round(u, 4),
            "abstained": abstained,
            "verdict": (
                "Insufficient evidence — abstaining from definitive claim until additional probes run."
                if abstained
                else f"Evidence-confirmed root cause: {winner.title} (p={winner.posterior_prob:.2f}, U={u:.2f})."
            ),
        }
