# AEGIS Benchmark Dataset

AEGIS evaluates on two reproducible sources:

1. **Controlled 5-Service Fault-Injection Corpus (`microservices/`)**
   - Real executable Python checkout requests across `api_gateway`, `auth_service`, `order_service`, `payment_service`, and `inventory_service`.
   - 6 toggleable production-like faults (`BUG-001` through `BUG-006`) covering timeout cascades, race conditions, null dereferences, memory leaks, connection pool exhaustion, and floating-point checksum drift.
   - Multi-modal telemetry collected per run: service latency, p95 latency, error rate, RSS memory, CPU%, pool utilization, structured logs, and OpenTelemetry-style spans.

2. **Publicly Available External Benchmarks (Recommended Extension)**
   - [SWE-bench Verified / Lite](https://www.swebench.com/) for repository-level patch synthesis evaluation.
   - [TrainTicket](https://github.com/FudanSELab/train-ticket) / [OpenRCA](https://github.com/microsoft/OpenRCA) for large-scale multi-service root-cause localization transfer studies.
