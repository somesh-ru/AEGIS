# AEGIS Empirical Evaluation Report

- **Generated At**: `2026-12-24T18:34:30Z`
- **GNN Backend**: `numpy_gcn` (train accuracy: `83.33%`, final loss: `0.5113`)
- **Anomaly Detection (18 healthy + 18 faulty windows)**: Precision `100.00%`, Recall `100.00%`, F1 `100.00%`
- **Bugs Evaluated**: `6` real injectable microservice faults

## System Comparison

| System | RCA Accuracy | Repair Rate | Regression Rate | Avg Confidence | Avg Uncertainty | Avg Probes | Exp Cost | Diagnosis (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **EGCAD (Full)** | 100.0% | 100.0% | 0.0% | 0.99 | 0.049 | 1.00 | 1.05 | 2597.1 |
| **EGCAD w/o Memory** | 100.0% | 100.0% | 0.0% | 0.98 | 0.081 | 1.33 | 1.29 | 1609.6 |
| **Non-Graph Baseline** | 100.0% | 100.0% | 0.0% | 0.89 | 0.254 | 1.33 | 1.25 | 1383.2 |
| **No-Experiment Baseline** | 100.0% | 100.0% | 0.0% | 0.78 | 0.453 | 0.00 | 0.00 | 1427.2 |
| **Non-Agentic Heuristic** | 100.0% | 100.0% | 0.0% | 0.57 | 0.725 | 0.00 | 0.00 | 1379.9 |
