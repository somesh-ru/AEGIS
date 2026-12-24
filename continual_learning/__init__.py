"""Continual Learning Case Memory with FAISS (auto-fallback to exact NumPy cosine retrieval)."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import numpy as np

from ml_models import cosine_similarity, hashed_text_embedding

try:
    import faiss  # type: ignore

    HAS_FAISS = True
except Exception:  # pragma: no cover
    HAS_FAISS = False


class CaseMemoryStore:
    """Persists debugging episodes and retrieves similar historical failures as Bayesian priors."""

    def __init__(self, dim: int = 128) -> None:
        self.dim = dim
        self.backend = "faiss_flat_ip" if HAS_FAISS else "numpy_exact_cosine"
        self.cases: List[Dict[str, Any]] = []
        self._vectors: List[np.ndarray] = []
        self._faiss_index: Any = faiss.IndexFlatIP(dim) if HAS_FAISS else None

    def add_case(
        self,
        incident_id: str,
        bug_id: str,
        service: str,
        category: str,
        symptom_text: str,
        winning_hypothesis: str,
        patch_summary: str,
        verified: bool,
        regression_detected: bool,
        diagnosis_time_ms: float = 0.0,
    ) -> Dict[str, Any]:
        vec = hashed_text_embedding(f"{service} {category} {symptom_text}", dim=self.dim)
        record = {
            "id": f"case-{len(self.cases) + 1:04d}",
            "incident_id": incident_id,
            "bug_id": bug_id,
            "service": service,
            "category": category,
            "symptom_text": symptom_text,
            "winning_hypothesis": winning_hypothesis,
            "patch_summary": patch_summary,
            "verified": verified,
            "regression_detected": regression_detected,
            "diagnosis_time_ms": round(diagnosis_time_ms, 2),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.cases.append(record)
        self._vectors.append(vec)
        if HAS_FAISS and self._faiss_index is not None:  # pragma: no cover
            self._faiss_index.add(vec.reshape(1, -1).astype(np.float32))
        return record

    def search_similar(self, query_text: str, top_k: int = 3, min_similarity: float = 0.18) -> List[Dict[str, Any]]:
        if not self.cases:
            return []
        q = hashed_text_embedding(query_text, dim=self.dim)
        hits: List[Dict[str, Any]] = []
        if HAS_FAISS and self._faiss_index is not None:  # pragma: no cover
            k = min(top_k, len(self.cases))
            scores, idxs = self._faiss_index.search(q.reshape(1, -1).astype(np.float32), k)
            for score, idx in zip(scores[0], idxs[0]):
                if idx >= 0 and float(score) >= min_similarity:
                    row = dict(self.cases[int(idx)])
                    row["similarity"] = round(float(score), 4)
                    hits.append(row)
        else:
            scored = [
                (cosine_similarity(q, v), i) for i, v in enumerate(self._vectors)
            ]
            scored.sort(key=lambda pair: pair[0], reverse=True)
            for score, idx in scored[:top_k]:
                if score >= min_similarity:
                    row = dict(self.cases[idx])
                    row["similarity"] = round(float(score), 4)
                    hits.append(row)
        return hits

    def prior_boosts(self, query_text: str) -> Dict[str, float]:
        """Converts similar verified past cases into calibrated log-prior boosts."""
        matches = self.search_similar(query_text, top_k=4, min_similarity=0.22)
        boosts: Dict[str, float] = {}
        for m in matches:
            hyp = m["winning_hypothesis"]
            weight = float(m["similarity"]) * (1.2 if m["verified"] and not m["regression_detected"] else -0.35)
            boosts[hyp] = boosts.get(hyp, 0.0) + weight
        return boosts

    def clear(self) -> None:
        self.cases.clear()
        self._vectors.clear()
        if HAS_FAISS:  # pragma: no cover
            self._faiss_index = faiss.IndexFlatIP(self.dim)

    def stats(self) -> Dict[str, Any]:
        total = len(self.cases)
        verified = sum(1 for c in self.cases if c["verified"])
        regressed = sum(1 for c in self.cases if c["regression_detected"])
        return {
            "backend": self.backend,
            "total_cases": total,
            "verified_cases": verified,
            "regression_cases": regressed,
            "success_rate": round(verified / total, 4) if total > 0 else 0.0,
        }
