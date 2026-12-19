# FROGENT: An End-to-End Full-Process Drug Design Multi-Agent System

[![Web Platform](https://img.shields.io/badge/Web%20Platform-frogent.szuaddg.com-2ea44f)](https://frogent.szuaddg.com)

**FROGENT** (**F**ull-p**ro**cess dru**g** d**e**sign multi-age**nt** system) is an open-source, training-free, model-agnostic multi-agent framework and publicly accessible web platform for computational drug discovery. Built around a typed **Global Context**, schema-gated evidence admission, and standardized **Model Context Protocol (MCP)** tool interfaces, FROGENT coordinates eight computational drug-discovery stages spanning open-ended target discovery, structured retrieval, small-molecule and peptide design, structural/ADMET evaluation, and multistep retrosynthesis planning.

- **Public Web Server:** [https://frogent.szuaddg.com](https://frogent.szuaddg.com)
- **Repository:** [https://github.com/SZU-ADDG/FROGENT](https://github.com/SZU-ADDG/FROGENT)

---

## Core Architecture & Capabilities

FROGENT specializes four collaborating agents strictly at inference time via role contracts, typed input/output schemas, fail-closed admission gates, and MCP tool permissions (no task-specific parameter fine-tuning):

- **Orchestrate Agent (`O`)**: Decomposes user goals into structured task graphs under standard operating procedures (SOPs), manages the project-scoped typed **Global Context**, enforces schema/provenance admission (retaining conflicts as contested, revoking only on versioned counter-evidence), and coordinates closed-loop refinement and human oversight.
- **Retrieve Agent (`R`)**: Queries 10 biomedical literature, structured database, and web resources—PubMed/Europe PMC, bioRxiv, arXiv, UniProt, Open Targets, RCSB PDB, operational DrugBank, E-TSN, Enamine Building Blocks, and configured Tavily search—preserving persistent identifiers, quoted support, and preprint/peer-reviewed separation.
- **Forge Agent (`F`)**: Executes 6 active generative and synthesis-planning providers—P2Rank (binding-site detection), SAFE (fragment-based editing), TargetDiff, DiffSBDD, and Pocket2Mol (3D structure-based generation), and DirectMultiStep (multistep retrosynthesis)—alongside RDKit and PLIP inspection utilities.
- **Gauge Agent (`G`)**: Executes 9 active evaluation and structural-analysis providers—RDKit (deterministic physicochemical descriptors and chemical-identity checks), ADMET-AI (learned ADMET endpoints), QVina/Vina (small-molecule docking with native rigid-cofactor retention), rDock v24.03.192 via MCP (RNA–ligand docking), PLIP (typed non-covalent interaction profiling), ADCP and licensed MDockPeP2 (peptide docking), ESMFold and AlphaFold 3 (peptide/complex structure prediction), and sandboxed Python execution.
- **Agent Harness & MCP Control Plane**: Unified context management, tool budgets, event logging, evidence gating, cross-session memory, checkpoint/resume, and read-only TrioWorkspace integration.

---

## Instrumented Long-Horizon Discovery Campaigns

To demonstrate sustained multi-hour, multi-stage orchestration beyond unit benchmarks, this repository archives the protocols, execution/audit scripts, regression tests, reports, and curated artifacts for two fully instrumented prospective discovery campaigns (reported in Supplementary Section 3.3 and Supplementary Figures 2–4 of the manuscript; see [docs/case-studies/README.md](docs/case-studies/README.md)):

| Campaign | Scope | Stages & Runtime | Logged Tool Events | Artifacts & Report |
|---|---|---:|---|---|
| **Campaign 1: Open-Ended Cartilage Regeneration** (`cartilage-wish-20261215`) | Unconstrained clinical wish for adult knee OA cartilage regeneration (target, modality, and ligand unspecified) → GEO transcriptomics re-analysis (GSE114007, GSE57218, GSE104782), $\text{NAD}^+$-retained HPGD docking calibration (PDB 9PFL/9PFM), 72 cartilage transport scenarios, and 45 graph-audited synthesis routes | 22 stages, 2.51 h (`9,035.8 s`) | 451 outer / 852 total tool-start events across 52 tool interfaces | [Case Index](docs/case-studies/README.md), [Report](docs/case-studies/cartilage-wish-20261215.md), [Protocol](evaluation/long_horizon/cartilage-wish.json), [Curated Artifacts](runtime/long_horizon/cartilage-wish-20261215/final/) |
| **Campaign 2: Selective BRD4-BD1 Design** (`brd4-bd1-20261214`) | Selective BRD4-BD1 (PDB 6SWN/6SWQ) optimization vs. BD2 (PDB 6SWP/6SWO) → automatic docking-inference revocation after GSK046 and $(S)$/$(R)$-JQ1 calibration failures, 1,323 stereochemistry-verified poses, 288 physical-range-audited ADMET outputs, and 10 graph-repaired synthesis precursors across 78 routes | 18 stages, 5.53 h (`19,897.0 s`) | 1,574 outer tool-start events across 51 tool interfaces + 4,485 reconciled remote `qvina` backend calls | [Case Index](docs/case-studies/README.md), [Report](docs/case-studies/brd4-bd1-20261214.md), [Protocol](evaluation/long_horizon/brd4-bd1.json), [Curated Artifacts](runtime/long_horizon/brd4-bd1-20261214/final/) |

---

## Repository Structure

| Path | Responsibility |
|---|---|
| `agent/` | Core agent runtime organized by `app`, `core`, `research`, `design`, `molecular`, `docking` (including rigid-cofactor retention), `llm`, and `evaluation` |
| `skills/` | Executable research skills (including open-ended target discovery in `skills/discover-target/`) |
| `mcp/` | Standardized MCP servers (`chemistry_mcp`, `structured_retrieval_mcp`) and TrioWorkspace control-plane adapters |
| `app/` | Flask web application, HTML templates, static assets, and Markdown/PDF/OOXML Word report export |
| `evaluation/` | Eight-task benchmark code, exposed case packs, qualitative judgment suites, and long-horizon campaign protocols (`evaluation/long_horizon/`) |
| `scripts/` | Application launcher, regression check (`check.py`), repository audit (`audit_repository.py`), and long-horizon execution/audit scripts |
| `tests/` | Unit, workflow, safety-contract, chemical-identity, rigid-cofactor, and failure-recovery regression tests |
| `docs/` | Architecture, harness, retrieval, model policy, manuscript evidence ledger, and archived long-horizon case studies (`docs/case-studies/`) |
| `runtime/` | Local environments, caches, and tool binaries (ignored by Git), alongside versioned curated benchmark (`runtime/evaluation/`) and long-horizon campaign (`runtime/long_horizon/`) audit artifacts |

Plugin manifests reside at the repository root (`.codex-plugin/`, `.mcp.json`, and `.app.json`). Credentials, licensed third-party software, model weights, runtime databases, bulky raw third-party downloads, and user conversation data are excluded from this repository.

---

## Installation & Quick Start

FROGENT requires **Python 3.12+** (and **Node.js** for OOXML Word report export).

1. **Clone the repository and install dependencies:**
   ```bash
   git clone https://github.com/SZU-ADDG/FROGENT.git
   cd FROGENT
   python3 -m pip install -r requirements.txt
   npm ci --ignore-scripts
   ```

2. **Configure environment variables:**
   Copy `.env.example` to a local `.env` file and populate only the API keys or endpoints required by the external providers you intend to call:
   ```bash
   cp .env.example .env
   ```
   *(An OpenAI API key is not required for local core/harness verification or non-OpenAI provider runs; configure only the credentials needed by your chosen providers.)*

3. **Launch the local web platform:**
   ```bash
   python3 scripts/run_app.py
   ```
   The Flask web server exposes login, owner-scoped sessions and file attachments, Markdown/PDF/Word report export, 3D coordinate viewing, and SSE streaming backed by the `agent/` orchestration runtime.

---

## Verification & Reproducibility

Run the credential-free regression suite, exact frozen evaluation replay, and repository boundary audit:

```bash
python3 scripts/check.py
python3 scripts/audit_repository.py
```

- `scripts/check.py` verifies JavaScript syntax, executes the unit and workflow regression test suite under `tests/`, and replays the committed frozen evaluation manifest (`evaluation/cases/research-eval-v1.manifest.json`). Tests requiring optional local chemistry binaries (`rdkit`, `meeko`, `gemmi`, or local Vina) skip cleanly when those optional dependencies are absent.
- `scripts/audit_repository.py` validates the top-level repository layout, tracked `runtime/` boundaries, 10 MiB per-file limit, module size cap (<=260 lines), and absence of symlinks or retired snapshot references.

---

## Documentation

- System architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Agent harness & evidence admission: [docs/HARNESS.md](docs/HARNESS.md)
- Literature intelligence & retrieval: [docs/LITERATURE_INTELLIGENCE.md](docs/LITERATURE_INTELLIGENCE.md)
- Qualitative scientific judgment: [docs/QUALITATIVE_JUDGMENT.md](docs/QUALITATIVE_JUDGMENT.md)
- Model roles & benchmark isolation policy: [docs/MODEL_POLICY.md](docs/MODEL_POLICY.md)
- Evaluation protocols: [docs/EVALUATION.md](docs/EVALUATION.md)
- Instrumented long-horizon discovery campaigns: [docs/case-studies/README.md](docs/case-studies/README.md)

---

## Version Control Guidelines

- Develop new features and maintenance updates on dedicated feature branches;
- Keep coherent capability blocks as atomic commits;
- Keep local environments, caches, credentials, and raw third-party downloads outside Git; track only source code, configuration templates, tests, documentation, and curated reproducible evidence ledgers.
