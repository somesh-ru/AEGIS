"""Real ML Anomaly Detection: IsolationForest + Robust MAD Z-Score + EWMA Drift."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

import numpy as np
from sklearn.ensemble import IsolationForest

from microservices.catalog import CORE_SERVICES
from microservices.cluster import MicroserviceCluster


FEATURE_KEYS = ["latency_ms", "p95_latency_ms", "error_rate", "memory_mb", "cpu_pct", "pool_utilization"]


@dataclass
class AnomalyResult:
    service: str
    is_anomaly: bool
    anomaly_score: float  # [0, 1] fused score
    isolation_forest_score: float
    mad_z_score: float
    ewma_drift_score: float
    severity: str
    feature_contributions: Dict[str, float] = field(default_factory=dict)
    raw_metrics: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "is_anomaly": self.is_anomaly,
            "anomaly_score": round(self.anomaly_score, 4),
            "isolation_forest_score": round(self.isolation_forest_score, 4),
            "mad_z_score": round(self.mad_z_score, 3),
            "ewma_drift_score": round(self.ewma_drift_score, 4),
            "severity": self.severity,
            "feature_contributions": {k: round(v, 3) for k, v in self.feature_contributions.items()},
            "raw_metrics": self.raw_metrics,
        }


class AnomalyDetector:
    """Multi-model per-service telemetry anomaly detector calibrated on real healthy runs."""

    def __init__(self, contamination: float = 0.06, ewma_alpha: float = 0.35, seed: int = 42) -> None:
        self.contamination = contamination
        self.ewma_alpha = ewma_alpha
        self.seed = seed
        self._models: Dict[str, IsolationForest] = {}
        self._medians: Dict[str, np.ndarray] = {}
        self._mads: Dict[str, np.ndarray] = {}
        self._ewma_state: Dict[str, np.ndarray] = {}
        self._fitted = False

    def _vectorize(self, metrics: Dict[str, float]) -> np.ndarray:
        return np.array([float(metrics.get(k, 0.0)) for k in FEATURE_KEYS], dtype=np.float64)

    def fit_from_cluster(self, n_windows: int = 36) -> Dict[str, Any]:
        """Collects healthy baseline windows by actually running the microservice cluster."""
        cluster = MicroserviceCluster(bug_flags={}, seed=self.seed)
        samples: Dict[str, List[np.ndarray]] = {s: [] for s in CORE_SERVICES}
        for _ in range(n_windows):
            window = cluster.collect_window(n_requests=6)
            for svc in CORE_SERVICES:
                samples[svc].append(self._vectorize(window["services"][svc]))

        for svc, vecs in samples.items():
            mat = np.vstack(vecs)
            med = np.median(mat, axis=0)
            mad = np.maximum(np.median(np.abs(mat - med), axis=0), np.array([2.5, 4.0, 0.03, 3.0, 3.5, 0.04]))
            # Add tiny Gaussian jitter so constant healthy features (error_rate=0) remain well-conditioned.
            rng = np.random.default_rng(self.seed + hash(svc) % 1000)
            noisy = mat + rng.normal(0.0, mad * 0.08, size=mat.shape)
            iso = IsolationForest(
                n_estimators=100,
                contamination=self.contamination,
                random_state=self.seed,
            )
            iso.fit(noisy)
            self._models[svc] = iso
            self._medians[svc] = med
            self._mads[svc] = mad
            self._ewma_state[svc] = med.copy()

        self._fitted = True
        return {"services_fitted": list(CORE_SERVICES), "baseline_windows": n_windows, "features": FEATURE_KEYS}

    def score_service(self, service: str, metrics: Dict[str, float]) -> AnomalyResult:
        if not self._fitted:
            self.fit_from_cluster()
        if service not in self._models:
            return AnomalyResult(
                service=service,
                is_anomaly=False,
                anomaly_score=0.0,
                isolation_forest_score=0.0,
                mad_z_score=0.0,
                ewma_drift_score=0.0,
                severity="normal",
                raw_metrics=metrics,
            )

        x = self._vectorize(metrics)
        med = self._medians[service]
        mad = self._mads[service]

        # 1. IsolationForest score normalized to [0, 1]
        raw_df = float(self._models[service].decision_function(x.reshape(1, -1))[0])
        if_score = float(1.0 / (1.0 + np.exp(raw_df * 8.5)))

        # 2. Robust Modified Z-Score (Iglewicz & Hoaglin 0.6745 factor)
        z_vec = 0.6745 * np.abs(x - med) / mad
        # Ignore negative memory improvement if any; focus on upward pressure for resource metrics
        signed_delta = (x - med) / mad
        pos_z = np.maximum(0.0, 0.6745 * signed_delta)
        mad_z = float(np.max(pos_z))
        mad_norm = float(min(1.0, mad_z / 5.5))

        # 3. EWMA drift score
        prev = self._ewma_state[service]
        ewma = self.ewma_alpha * x + (1.0 - self.ewma_alpha) * prev
        self._ewma_state[service] = ewma
        ewma_rel = np.maximum(0.0, (ewma - med) / mad)
        ewma_score = float(min(1.0, np.mean(ewma_rel) / 3.0))

        # Weighted fusion
        fused = float(min(1.0, 0.40 * if_score + 0.42 * mad_norm + 0.18 * ewma_score))
        # Direct error rate or extreme pool/memory jump enforces sensitivity
        if metrics.get("error_rate", 0.0) >= 0.25:
            fused = max(fused, 0.82)
        if metrics.get("pool_utilization", 0.0) >= 0.88:
            fused = max(fused, 0.86)

        contributions = {
            k: float(round(pos_z[i], 3)) for i, k in enumerate(FEATURE_KEYS)
        }
        is_anomaly = fused >= 0.56 or mad_z >= 3.5 or metrics.get("error_rate", 0.0) >= 0.20

        if fused >= 0.82:
            severity = "critical"
        elif fused >= 0.68:
            severity = "high"
        elif fused >= 0.56:
            severity = "medium"
        else:
            severity = "normal"

        return AnomalyResult(
            service=service,
            is_anomaly=is_anomaly,
            anomaly_score=fused,
            isolation_forest_score=if_score,
            mad_z_score=mad_z,
            ewma_drift_score=ewma_score,
            severity=severity,
            feature_contributions=contributions,
            raw_metrics=metrics,
        )

    def score_window(self, window_services: Dict[str, Dict[str, float]]) -> Dict[str, AnomalyResult]:
        if not self._fitted:
            self.fit_from_cluster()
        return {svc: self.score_service(svc, metrics) for svc, metrics in window_services.items()}
