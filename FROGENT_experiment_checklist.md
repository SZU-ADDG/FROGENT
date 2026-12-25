# FROGENT Experiment & Evidence Verification Checklist

This checklist indexes the completed computational experiments, component audits, reproducibility gates, and archived long-horizon discovery campaigns supporting the FROGENT *Communications Biology* manuscript. All evidence ledgers and versioned protocols are stored in [`docs/manuscript/`](docs/manuscript/), [`evaluation/`](evaluation/), [`runtime/evaluation/`](runtime/evaluation/), and [`runtime/long_horizon/`](runtime/long_horizon/).

## 1. Eight-Task Benchmark Suite (Protocol A & Protocol B)

- [x] **Protocol A — 12-Model Paired Frozen One-Pass Panel:** 12 diverse base language models evaluated across all 8 benchmarks (96 model–task cells, 159 equal-task case units); mean macro gain `+0.0946` (95% cluster-bootstrap CI `0.0678–0.1201`), positive on 12/12 models.
- [x] **Protocol B — Task-Selected Endpoint Comparison vs. External Adaptations:** Frozen public commits of CLADD (`a7ee2e5`), Prompt-to-Pill (`817e177`), and Robin (`4a5cce3`) adapted to GPT-5.6 Sol (`high`) and compared against documented task-selected FROGENT endpoints (`r02` deterministic provider-record binding for T2–T3; `Sol/high` chemistry-MCP runs with RDKit/frozen evidence for T4, T5, T7; paired Protocol A carried for T1, T6, T8).
- [x] **Component-Level Provider Validations:**
  - RDKit v2026.03.3 QED exact parity (`20/20`) and standalone ADMET-AI v2.0.1 native regression/classification metrics;
  - Independent 10-ligand ABL1 AutoDock Vina MCP invocation parity (`10/10`) and DAVIS affinity rank correlation ($\rho=0.115, p=0.751$);
  - Independent 12-complex PLIP XML MCP adapter audit (`12/12` raw parity, `8/12` typed end-to-end with fail-closed rejection on unsupported metal/water identity classes);
  - Independent ABL1–imatinib (PDB: 1IEP/STI) seven-pose Vina relaxation and redocking sensitivity audit (explicitly separated from Case Study 3 / CAII 3K34);
  - DirectMultiStep *flash*/*explorer* retrosynthesis audit (`40/40` non-empty, target-rooted, parse-valid trees);
  - rDock v24.03.192 MCP integration (`mcp/rdock_mcp_server.py`) implemented and verified on the built-in `1YET` reference check (quantitative RNA–ligand benchmark accuracy remains outside current scope).

## 2. Structure-Based 3D Generation, Allocation & Peptide Verification

- [x] **Six-Seed 3D Generator Stability & Novelty:** 90/90 completed jobs across TargetDiff, DiffSBDD, and Pocket2Mol (5 CrossDocked pockets × 6 seeds; 9,767 parseable molecules audited against same-pocket ligands, ChEMBL 37 actives, and CrossDocked training proxy).
- [x] **Matched-Budget Forge–Gauge Allocation:** 15 pocket–seed cells × 1,500 fixed attempts; one feedback-allocation round improved valid rate by `+0.260` (`15/15` positive, Wilcoxon $p=6.10\times 10^{-5}$) and top-50 score by `+0.066` ($p=0.0020$) over uniform single-pass allocation.
- [x] **GLP1R Peptide Verification:** PDB 4ZGM / semaglutide sequence cross-check, ADCP (`9/9` reference runs), direct licensed MDockPeP2 (`3/3` complexes: 3GBQ, 1CKB, 1ABO), and ESMFold vs. AlphaFold 3 cross-provider audit.

## 3. Instrumented Multi-Hour Long-Horizon Campaigns

- [x] **Campaign 1 (`cartilage-wish-20261215`):** 22 stages over `9,035.8 s` (2.51 h), 451 outer / 852 total tool events across 52 tool interfaces, 3 public human GEO cohorts, $\text{NAD}^+$-retained HPGD docking calibration (PDB 9PFL/9PFM), 1,077 stereochemistry-verified poses, 72 cartilage transport scenarios, and 45 graph-audited routes ([report](docs/case-studies/cartilage-wish-20261215.md)).
- [x] **Campaign 2 (`brd4-bd1-20261214`):** 18 stages over `19,897.0 s` (5.53 h), 1,574 outer tool events across 51 tool interfaces + 4,485 reconciled remote `qvina` backend calls, automatic calibration-failure inference revocation, 1,323 stereochemistry-verified poses, 288 range-audited ADMET outputs, and 10 repaired synthesis precursors ([report](docs/case-studies/brd4-bd1-20261214.md)).

## 4. Software Reproducibility, Safety & Repository Hygiene

- [x] **Credential-Free Clean-Install Gate:** Python 3.12 + Node (`npm ci --ignore-scripts`), frozen evaluation replay (`scripts/check.py`), and 23/23 software-safety contract cases passing.
- [x] **Repository Boundary Audit:** `python3 scripts/audit_repository.py` passes (`<= 260` lines per `agent/` & `app/` module, `< 10 MiB` per tracked file, zero symlinks, zero credentials).
