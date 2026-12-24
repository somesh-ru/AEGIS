"""API Gateway service orchestrating auth, order, inventory, and payment calls."""
from __future__ import annotations

import time
from typing import Dict


class ApiGateway:
    """Entry gateway implementing retry amplification under downstream timeouts."""

    def __init__(self, bug_flags: Dict[str, bool] | None = None) -> None:
        self.bug_flags = bug_flags or {}

    def max_retries(self) -> int:
        return 3 if self.bug_flags.get("BUG-001", False) else 1

    def route_checkout(self, start_time: float, downstream_ok: bool, downstream_latency_ms: float) -> Dict[str, object]:
        elapsed = (time.perf_counter() - start_time) * 1000.0 + downstream_latency_ms + 7.5
        if not downstream_ok and self.bug_flags.get("BUG-001", False):
            # Gateway retries amplify tail latency during timeout storms.
            elapsed += 65.0 * self.max_retries()
        return {
            "gateway_ok": downstream_ok,
            "gateway_latency_ms": round(elapsed, 2),
            "retry_policy_count": self.max_retries(),
        }
