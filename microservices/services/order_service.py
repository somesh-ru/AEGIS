"""Order service with toggleable null discount crash (BUG-003) and float drift (BUG-006)."""
from __future__ import annotations

import time
from decimal import Decimal
from typing import Any, Dict, List, Optional


class OrderService:
    """Validates checkout totals, checksums, and coordinates order creation."""

    def __init__(self, bug_flags: Dict[str, bool] | None = None) -> None:
        self.bug_flags = bug_flags or {}
        self.orders_written = 0
        self.rollbacks = 0

    def compute_order_total(self, subtotal: float, discount: Optional[Dict[str, Any]] = None) -> float:
        if self.bug_flags.get("BUG-003", False):
            # BUG-003: crashes with TypeError when discount is None.
            percent = discount["percent"]  # type: ignore[index]
        else:
            percent = discount.get("percent", 0.0) if discount else 0.0
        return round(float(subtotal) * (1.0 - float(percent) / 100.0), 2)

    def verify_ledger_checksum(self, line_items: List[float], expected_total: float) -> Dict[str, Any]:
        if self.bug_flags.get("BUG-006", False):
            # BUG-006: strict IEEE-754 float equality fails on 0.1 + 0.2 == 0.3.
            computed = sum(line_items)
            matches = computed == expected_total
            return {
                "matches": matches,
                "computed": computed,
                "expected": expected_total,
                "mode": "binary_float",
                "error": (
                    None
                    if matches
                    else f"ChecksumMismatchError: sum={computed!r} expected={expected_total!r}"
                ),
            }

        computed_dec = sum((Decimal(str(x)) for x in line_items), Decimal("0.00"))
        expected_dec = Decimal(str(expected_total))
        matches = computed_dec == expected_dec
        return {
            "matches": matches,
            "computed": float(computed_dec),
            "expected": float(expected_dec),
            "mode": "decimal_exact",
            "error": (
                None
                if matches
                else f"ChecksumMismatchError: sum={computed_dec} expected={expected_dec}"
            ),
        }

    def create_order(
        self,
        order_id: str,
        line_items: List[float],
        expected_total: float,
        discount: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        started = time.perf_counter()
        try:
            total = self.compute_order_total(sum(line_items), discount=discount)
        except TypeError as exc:
            self.rollbacks += 1
            return {
                "ok": False,
                "status_code": 500,
                "error": f"TypeError: {exc}",
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 34.0, 2),
            }

        checksum = self.verify_ledger_checksum(line_items, expected_total)
        if not checksum["matches"]:
            self.rollbacks += 1
            return {
                "ok": False,
                "status_code": 409,
                "error": checksum["error"],
                "latency_ms": round((time.perf_counter() - started) * 1000.0 + 26.0, 2),
            }

        self.orders_written += 1
        return {
            "ok": True,
            "status_code": 200,
            "order_id": order_id,
            "total": total,
            "checksum": checksum,
            "latency_ms": round((time.perf_counter() - started) * 1000.0 + 14.0, 2),
        }
