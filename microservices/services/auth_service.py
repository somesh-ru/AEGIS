"""Auth service module with toggleable unbounded cache leak (BUG-004)."""
from __future__ import annotations

import hashlib
import time
from collections import deque
from typing import Any, Deque, Dict, List


class AuthService:
    """Handles token verification and session audit logging."""

    MAX_AUDIT_ENTRIES = 128

    def __init__(self, bug_flags: Dict[str, bool] | None = None) -> None:
        self.bug_flags = bug_flags or {}
        self._audit_log: List[Dict[str, Any]] = []
        self._bounded_log: Deque[Dict[str, Any]] = deque(maxlen=self.MAX_AUDIT_ENTRIES)
        self._active_tokens: Dict[str, float] = {}

    def verify_token(self, user_id: str, token: str) -> Dict[str, Any]:
        started = time.perf_counter()
        digest = hashlib.sha256(f"{user_id}:{token}".encode("utf-8")).hexdigest()[:16]
        self._active_tokens[user_id] = time.time()
        self.record_session_audit(user_id=user_id, token_hash=digest, payload="x" * 2048)

        # Memory pressure simulates GC pause overhead as unbounded list grows.
        cache_size = self.audit_cache_size()
        gc_penalty_ms = min(220.0, max(0.0, (cache_size - self.MAX_AUDIT_ENTRIES) * 0.45))
        elapsed_ms = (time.perf_counter() - started) * 1000.0 + 4.5 + gc_penalty_ms
        return {
            "ok": True,
            "user_id": user_id,
            "token_hash": digest,
            "cache_size": cache_size,
            "memory_mb": self.estimated_memory_mb(),
            "latency_ms": round(elapsed_ms, 2),
        }

    def record_session_audit(self, user_id: str, token_hash: str, payload: str = "") -> int:
        entry = {
            "user_id": user_id,
            "token_hash": token_hash,
            "payload": payload,
            "ts": time.time(),
        }
        if self.bug_flags.get("BUG-004", False):
            # BUG-004: unbounded retention with no eviction/TTL policy.
            self._audit_log.append(entry)
            return len(self._audit_log)
        self._bounded_log.append(entry)
        return len(self._bounded_log)

    def audit_cache_size(self) -> int:
        if self.bug_flags.get("BUG-004", False):
            return len(self._audit_log)
        return len(self._bounded_log)

    def estimated_memory_mb(self) -> float:
        base_mb = 84.0
        if self.bug_flags.get("BUG-004", False):
            return round(base_mb + len(self._audit_log) * 0.92, 2)
        return round(base_mb + len(self._bounded_log) * 0.08, 2)

    def reset_state(self) -> None:
        self._audit_log.clear()
        self._bounded_log.clear()
        self._active_tokens.clear()
