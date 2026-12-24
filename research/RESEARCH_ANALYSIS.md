# AEGIS Research Landscape & Gap Analysis

## 1. Related Work Survey

AEGIS builds on three converging research streams while explicitly distinguishing prior techniques from its original contribution.

### 1.1 Autonomous LLM Software Debugging & Repair
| System | Year | Key Technique | Strengths | Key Limitation |
|---|---|---|---|---|
| **SWE-agent** (Yang et al.) | 2024 | Agent-Computer Interface (ACI) terminal loop | Flexible interactive editing & testing | High token cost; no causal graph or calibrated uncertainty; prone to loop drift |
| **AutoCodeRover** (Zhang et al.) | 2024 | AST search + Spectrum-Based Fault Localization (SBFL) | Structural class/method retrieval; lower cost | Relies on static test spectra; limited runtime telemetry/microservice diagnosis |
| **Agentless** (Xia et al.) | 2024–2025 | Deterministic 3-stage pipeline (localize → repair → validate) | Strong cost-efficiency on SWE-bench Lite/Verified | No active counterfactual experimentation or online anomaly detection |

### 1.2 Microservice Root Cause Analysis (AIOps)
| System | Year | Key Technique | Strengths | Key Limitation |
|---|---|---|---|---|
| **RUN** (Lin et al., AAAI) | 2024 | Neural Granger causal discovery + Personalized PageRank | Captures temporal causality beyond static call graphs | Stops at ranking root-cause service; does not test hypotheses or generate fixes |
| **AlertRCA** (Tsinghua NetMan) | 2024 | Alert2Vec + CPGAT + DAGNN | Scales to alert storms with causal attention | Requires dense alert streams; no code-level patch synthesis |
| **CHASE** (arXiv) | 2025 | Causal hypergraphs over multimodal telemetry | Models higher-order multi-service interactions | Localization-only; lacks closed-loop experimental verification |
| **ASE 2024 Survey** | 2024 | Evaluation of 9 causal discovery & 21 RCA methods | Showed synthetic assumptions over-inflate scores | Calls for hybrid temporal-structural + empirical verification loops |

### 1.3 Graph-Augmented Multi-Agent Repair (2025–2026)
Emerging literature combines dependency/causal graphs with LLM agents to narrow search spaces. However, most prototypes still suffer from three open gaps:
1. **Uncalibrated confidence**: Agents propose a single root cause or patch without quantifying epistemic uncertainty or tracking contradicting evidence.
2. **Passive reasoning**: Hypotheses are rarely tested with *safe, discriminative experiments* chosen by expected information gain before modifying code.
3. **Disconnected verification & memory**: Prior repairs are not systematically retrieved as Bayesian priors, and reliability/regression risk are rarely evaluated against non-graph and non-agentic baselines.

---

## 2. Original Research Contribution

### Evidence-Guided Counterfactual Autonomous Debugging (EGCAD)

EGCAD closes the loop between **multimodal AIOps localization**, **causal Bayesian experimentation**, and **sandbox-verified repair**:

1. **Graph-Informed Hypothesis Priors**
   - Uses a 2-layer Graph Convolutional Network (PyTorch Geometric locally; exact NumPy matrix-equivalent runtime for slim serverless deployments) over the runtime dependency graph `G = (V, E)` to score candidate faulty nodes from normalized latency, error rate, memory drift, queue/pool pressure, log entropy, and cascade topology features.
   - Maps top-localized components and log/trace signatures to a competing hypothesis set `H = {h_1, ..., h_k}` with calibrated priors `P_0(h_i)`.

2. **Information-Theoretic Experiment Selection**
   - For each safe, reversible counterfactual probe `e` in `E_safe` (e.g., bounded timeout replay, concurrency race probe, null-payload check, pool-release stress probe, memory retention snapshot, decimal checksum test), EGCAD computes Expected Information Gain (EIG):
     ```
     EIG(e) = H(P) - sum_o P(o | e) * H(P(. | e, o))
     ```
   - Selects the probe maximizing cost- and risk-adjusted gain:
     ```
     e* = argmax_{e in E_safe} EIG(e) / (lambda_cost * cost(e) + lambda_risk * risk(e))
     ```

3. **Bayesian Belief Update & Epistemic Abstention**
   - Executes `e*` against an isolated instance of the target service module (never mutating production).
   - Updates `P(h_i | e*, o) proportional to P(o | h_i, e*) * P(h_i)` and records every supporting/contradicting observation in a shared blackboard ledger.
   - Computes normalized Shannon entropy `U(P) = H(P) / log(|H|)`. The engine explicitly flags **insufficient evidence** when `U(P) > 0.45` or `max_i P(h_i) < 0.65`.

4. **Safety-Gated Counterfactual Repair & Continual Priors**
   - Synthesizes minimal candidate patches via a modular provider interface (LLM APIs when configured, or deterministic AST repair transforms when running offline/locally).
   - Scans every candidate patch with an AST safety gate (blocks `eval`, `exec`, `os.system`, arbitrary network/file escape, or unsafe imports).
   - Verifies each patch in an isolated Docker container when Docker is available (or a strict temporary-directory subprocess sandbox when Docker is absent), executing both **bug-reproduction** and **full regression** suites.
   - Persists completed episodes as dense feature/TF-IDF embeddings (FAISS locally; exact NumPy cosine retrieval fallback) to inform future priors, and quantitatively evaluates whether continual memory improves localization accuracy and diagnostic latency.

---

## 3. Attribution: Existing Techniques vs. EGCAD Contributions

| Component | Existing Technique Reused | Original EGCAD Contribution |
|---|---|---|
| Anomaly Detection | Isolation Forest (Liu et al., 2008), MAD Z-Score, EWMA | Multi-signal fused anomaly vector tied directly to graph node features |
| Graph Localization | 2-layer GCN (Kipf & Welling, 2017) / PyTorch Geometric | Dual-backend GCN trained on fault-propagation cascades + cascade ratio features |
| Hypothesis Ranking | Bayesian posterior updating & Shannon entropy | Competing-hypothesis ledger with explicit contradicting evidence & abstention gate |
| Experimentation | Optimal experimental design (EIG) | Safety-weighted EIG probe selection over live isolated microservice counterfactuals |
| Code Repair | AST parsing & unified diffs / modular LLM providers | Evidence-conditioned patch ranking + repair reliability score |
| Memory | Vector similarity search (FAISS / cosine) | Continual prior transfer with measured ablation (with vs. without memory) |
