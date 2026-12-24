"""Isolated Patch Verification Engine (Docker container when available, temp subprocess fallback)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def detect_sandbox_mode() -> str:
    requested = os.getenv("AEGIS_SANDBOX_MODE", "auto").lower()
    if requested == "subprocess":
        return "isolated_subprocess"
    if shutil.which("docker") is not None:
        try:
            proc = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0:
                return "docker_container"
        except Exception:
            pass
    return "isolated_subprocess"


VERIFICATION_HARNESS = r"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from microservices.cluster import MicroserviceCluster

bug_id = sys.argv[1]
results = []

def check(name, kind, fn):
    try:
        ok, detail = fn()
        results.append({"name": name, "kind": kind, "passed": bool(ok), "detail": str(detail)})
    except Exception as exc:
        results.append({"name": name, "kind": kind, "passed": False, "detail": f"{type(exc).__name__}: {exc}"})

# 1. Target bug reproduction tests (must PASS after patch)
if bug_id == "BUG-001":
    c = MicroserviceCluster(bug_flags={"BUG-001": True}, seed=11)
    def t_timeout():
        r = c.payments.charge_payment("ver-1", 40.0, gateway_latency_ms=52.0, retry_count=2)
        return bool(r.get("ok")) and r.get("status_code") == 200, f"status={r.get('status_code')} lat={r.get('latency_ms')}"
    check("payment_charge_within_budget", "unit", t_timeout)
elif bug_id == "BUG-002":
    c = MicroserviceCluster(bug_flags={"BUG-002": True}, seed=11)
    def t_race():
        res = c.inventory.run_concurrency_probe(initial_stock=5, workers=12)
        return (not res["oversold"]) and res["final_stock"] == 0, str(res)
    check("inventory_concurrent_atomicity", "unit", t_race)
elif bug_id == "BUG-003":
    c = MicroserviceCluster(bug_flags={"BUG-003": True}, seed=11)
    def t_null():
        total = c.orders.compute_order_total(120.0, discount=None)
        return total == 120.0, f"total={total}"
    check("order_guest_null_discount", "unit", t_null)
elif bug_id == "BUG-004":
    c = MicroserviceCluster(bug_flags={"BUG-004": True}, seed=11)
    def t_mem():
        for i in range(250):
            c.auth.verify_token(f"u-{i}", f"t-{i}")
        size = c.auth.audit_cache_size()
        return size <= c.auth.MAX_AUDIT_ENTRIES, f"cache_size={size} cap={c.auth.MAX_AUDIT_ENTRIES}"
    check("auth_audit_cache_bounded", "unit", t_mem)
elif bug_id == "BUG-005":
    c = MicroserviceCluster(bug_flags={"BUG-005": True}, seed=11)
    def t_pool():
        for i in range(10):
            c.payments.acquire_and_write_ledger(f"p-{i}", 25.0, simulate_card_error=True)
        return c.payments.pool_utilization() == 0.0 and c.payments.leaked_connections == 0, f"util={c.payments.pool_utilization()} leaked={c.payments.leaked_connections}"
    check("payment_pool_releases_on_error", "unit", t_pool)
elif bug_id == "BUG-006":
    c = MicroserviceCluster(bug_flags={"BUG-006": True}, seed=11)
    def t_float():
        chk = c.orders.verify_ledger_checksum([0.1, 0.2], 0.3)
        return bool(chk["matches"]), str(chk)
    check("order_decimal_ledger_checksum", "unit", t_float)

# 2. Full cross-service regression suite (must all PASS)
clean = MicroserviceCluster(bug_flags={bug_id: True}, seed=19)
check("reg_auth_valid_token", "regression", lambda: (bool(clean.auth.verify_token("reg-u", "reg-t")["ok"]), "ok"))
check("reg_order_with_coupon", "regression", lambda: (clean.orders.compute_order_total(200.0, {"percent": 15.0}) == 170.0, "total=170.0"))
check("reg_order_integer_checksum", "regression", lambda: (bool(clean.orders.verify_ledger_checksum([10.0, 15.0], 25.0)["matches"]), "ok"))
check("reg_inventory_single_reserve", "regression", lambda: (bool(clean.inventory.reserve_stock("SKU-STD", 2)["ok"]), "ok"))
check("reg_payment_valid_charge", "regression", lambda: (bool(clean.payments.acquire_and_write_ledger("reg-ord", 99.0, False)["ok"]), "ok"))

print(json.dumps({"results": results}))
"""


class VerificationEngine:
    """Runs candidate patches in an isolated temporary workspace or Docker container."""

    def __init__(self) -> None:
        self.sandbox_mode = detect_sandbox_mode()

    def verify_patch(self, bug_id: str, target_file: str, patched_code: str, security_passed: bool) -> Dict[str, Any]:
        started = time.perf_counter()
        if not security_passed:
            return {
                "sandbox_mode": self.sandbox_mode,
                "verified": False,
                "regression_detected": False,
                "unit_tests_passed": 0,
                "unit_tests_total": 1,
                "regression_passed": 0,
                "regression_total": 5,
                "reliability_score": 0.0,
                "results": [{"name": "ast_security_gate", "kind": "security", "passed": False, "detail": "Blocked unsafe code"}],
                "test_output": "REJECTED: Patch failed static AST security scan before sandbox execution.",
                "duration_ms": round((time.perf_counter() - started) * 1000.0, 2),
            }

        with tempfile.TemporaryDirectory(prefix="aegis_sandbox_") as tmpdir:
            tmp_path = Path(tmpdir)
            shutil.copytree(
                PROJECT_ROOT / "microservices",
                tmp_path / "microservices",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            patched_target = tmp_path / target_file
            patched_target.write_text(patched_code, encoding="utf-8")

            harness_path = tmp_path / "_aegis_verify.py"
            harness_path.write_text(VERIFICATION_HARNESS, encoding="utf-8")

            if self.sandbox_mode == "docker_container":
                image = os.getenv("AEGIS_SANDBOX_IMAGE", "python:3.11-slim")
                cmd = [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--memory",
                    "256m",
                    "-v",
                    f"{tmp_path}:/sandbox:ro",
                    "-w",
                    "/sandbox",
                    image,
                    "python",
                    "_aegis_verify.py",
                    bug_id,
                ]
            else:
                cmd = [sys.executable, str(harness_path), bug_id]

            timeout_s = int(os.getenv("AEGIS_SANDBOX_TIMEOUT_SECONDS", "20"))
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=str(tmp_path),
                timeout=timeout_s,
                env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"},
            )

            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            if proc.returncode != 0:
                return {
                    "sandbox_mode": self.sandbox_mode,
                    "verified": False,
                    "regression_detected": True,
                    "unit_tests_passed": 0,
                    "unit_tests_total": 1,
                    "regression_passed": 0,
                    "regression_total": 5,
                    "reliability_score": 0.0,
                    "results": [],
                    "test_output": f"Sandbox execution failed (rc={proc.returncode}): {proc.stderr or proc.stdout}",
                    "duration_ms": duration_ms,
                }

            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            results = payload["results"]
            unit = [r for r in results if r["kind"] == "unit"]
            reg = [r for r in results if r["kind"] == "regression"]
            unit_pass = sum(1 for r in unit if r["passed"])
            reg_pass = sum(1 for r in reg if r["passed"])
            regression_detected = reg_pass < len(reg)
            verified = (unit_pass == len(unit)) and (not regression_detected) and len(unit) > 0

            # Reliability score combines unit success, regression preservation, and security clearance.
            reliability = (
                0.50 * (unit_pass / max(1, len(unit)))
                + 0.35 * (reg_pass / max(1, len(reg)))
                + 0.15 * (1.0 if security_passed else 0.0)
            )
            output_lines = [
                f"[AEGIS Sandbox: {self.sandbox_mode}] target={bug_id} file={target_file}",
                *[
                    f"{'PASS' if r['passed'] else 'FAIL'} [{r['kind']}] {r['name']} — {r['detail']}"
                    for r in results
                ],
                f"SUMMARY: unit={unit_pass}/{len(unit)} regression={reg_pass}/{len(reg)} verified={verified}",
            ]
            return {
                "sandbox_mode": self.sandbox_mode,
                "verified": verified,
                "regression_detected": regression_detected,
                "unit_tests_passed": unit_pass,
                "unit_tests_total": len(unit),
                "regression_passed": reg_pass,
                "regression_total": len(reg),
                "reliability_score": round(reliability, 4),
                "results": results,
                "test_output": "\n".join(output_lines),
                "duration_ms": duration_ms,
            }
