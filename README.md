<div align="center">

<img src="docs/assets/frogent-mark.svg" alt="FROGENT frog logo" width="88" />

# FROGENT

### An End-to-End Full-Process Drug Design Multi-Agent System

[![Web Platform](https://img.shields.io/badge/Live%20Web%20Platform-frogent.szuaddg.com-2ea44f?style=for-the-badge)](https://frogent.szuaddg.com)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab?style=for-the-badge&logo=python&logoColor=white)](requirements.txt)
[![MCP](https://img.shields.io/badge/Protocol-MCP%20Tools-6f42c1?style=for-the-badge)](mcp/)
[![Benchmarks](https://img.shields.io/badge/Benchmarks-8%20Tasks%20%C2%B7%2012%20LLMs-0969da?style=for-the-badge)](evaluation/)
[![Long-Horizon](https://img.shields.io/badge/Long--Horizon-2%20Campaigns%20%C2%B7%2018--22%20Stages-d97706?style=for-the-badge)](docs/case-studies/README.md)

<p>
  <a href="https://arxiv.org/abs/2508.10760">Paper</a> &bull;
  <a href="#-end-to-end-workflow">Workflow</a> &bull;
  <a href="#-architecture--active-tool-space">Architecture</a> &bull;
  <a href="#-eight-task-benchmark-evaluation">Benchmarks</a> &bull;
  <a href="#-instrumented-long-horizon-campaigns">Long-Horizon Campaigns</a> &bull;
  <a href="#-installation--quick-start">Quick Start</a> &bull;
  <a href="#-verification--reproducibility">Verification</a> &bull;
  <a href="#citation">Citation</a>
</p>

</div>

---

**FROGENT** (**F**ull-p**ro**cess dru**g** d**e**sign multi-age**nt** system) is an open-source, training-free, model-agnostic multi-agent framework and publicly accessible web platform ([https://frogent.szuaddg.com](https://frogent.szuaddg.com)) for computational drug discovery. Built on a typed **Global Context**, schema-gated evidence admission, and standardized **Model Context Protocol (MCP)** wrappers, FROGENT coordinates **8 drug-discovery stages** across small-molecule and peptide modalities—unifying **10 biomedical data resources** and **15 executable scientific tools** from open-ended therapeutic goals to falsifiable experimental plans.

---

## 🔄 End-to-End Workflow

<div align="center">
  <img src="docs/assets/frogent-workflow-overview.png" alt="FROGENT Four-Stage Multi-Agent Workflow" width="100%" />
  <br />
  <sub><b>FROGENT four-stage orchestration pipeline:</b> (1) goal decomposition &amp; typed Global Context, (2) literature/database target discovery &amp; pocket-conditioned hit generation, (3) closed-loop molecule optimization &amp; retrosynthesis repair, and (4) 15 MCP tool wrappers with a fail-closed Evidence Gate.</sub>
</div>

<br />

### Key Innovations
- **Training-Free, Model-Agnostic Harness:** Specializes agents purely at inference time through role contracts, typed schemas, evidence admission, and MCP tool permissions—improving the eight-task macro score across **all 12 evaluated frontier and open-weight LLMs** under a controlled frozen-evidence protocol.
- **Typed Global Context & Fail-Closed Evidence Admission:** Every specialist returns a structured stage record carrying provider/version metadata, persistent identifiers, immutable artifact IDs, provenance citations, and uncertainty. Conflicting claims are retained simultaneously as *contested* and revoked only upon versioned counter-evidence.
- **Sustained Multi-Hour Long-Horizon Orchestration:** Demonstrated across **18–22 interdependent stages** running continuously for **2.51–5.53 hours**, logging **451–1,574 outer tool-start events** across **51–52 distinct tool interfaces** and reconciling **4,485 remote `qvina` docking calls**, with automatic calibration-failure rejection and forward reaction-graph synthesis repair.

---

## 🧩 Architecture & Active Tool Space

| Agent | Role | Active Resources & Executable MCP Providers | Structured Stage Outputs |
| :---: | :--- | :--- | :--- |
| **O**<br />`Orchestrate` | Constrained SOP planning, delegation, budget control, and synthesis | Typed **Global Context**, schema/provenance Evidence Gate, retry/fallback & closed-loop feedback control | Task graph, delegated specs, conflict/revocation log, cited final synthesis |
| **R**<br />`Retrieve` | Literature, database, and building-block evidence reconciliation | **10 resources:** PubMed/Europe PMC, bioRxiv, arXiv, UniProt, Open Targets, RCSB PDB, operational DrugBank, E-TSN, Enamine Building Blocks, configured Tavily search | Source-bound evidence records, normalized IDs, quoted passages, preprint tags |
| **F**<br />`Forge` | Binding-site detection, candidate generation/editing, interaction profiling, and retrosynthesis | **7 executable tools:** P2Rank, SAFE, TargetDiff, DiffSBDD, Pocket2Mol, DirectMultiStep, PLIP *(plus RDKit inspection)* | Coordinate-bearing small molecules, peptide variants, typed PLIP contacts, candidate synthesis trees |
| **G**<br />`Gauge` | Quantitative scoring, docking, and structural validation | **8 executable tools:** RDKit, ADMET-AI, QVina/Vina *(with native rigid-cofactor retention)*, rDock v24.03.192 (MCP), ADCP, licensed MDockPeP2, ESMFold, AlphaFold 3 *(plus sandboxed Python)* | Descriptors, ADMET range audits, docked poses, structural comparisons, reallocation feedback |

### Evidence-Gated Coordination Loop

```mermaid
flowchart LR
    U(["User Therapeutic Goal"]) --> O["Orchestrate Agent (O)<br/>SOP &amp; Task Graph"]
    O --> R["Retrieve Agent (R)<br/>10 Bio-Data &amp; Web Sources"]
    O --> F["Forge Agent (F)<br/>7 Gen., Interaction &amp; Retro. Tools"]
    O --> G["Gauge Agent (G)<br/>8 Eval. &amp; Struct. Tools"]

    R & F & G --> GATE{"Schema &amp; Provenance<br/>Evidence Gate"}
    GATE -->|"Malformed / Missing Artifact"| RETRY["Bounded Retry (<=1)<br/>or Fail-Closed Reject"]
    RETRY -.-> O
    GATE -->|"Valid Stage Record"| GC[("Typed Global Context (C)<br/>Artifacts · Citations · Contested Log")]
    GC -->|"Feedback Reallocation /<br/>Synthesis Repair"| O
    GC -->|"Admitted Records Only"| OUT(["Audited Solution &amp;<br/>Falsifiable Experimental Plan"])
```

---

## 📊 Eight-Task Benchmark Evaluation

<div align="center">
  <img src="docs/assets/frogent-benchmark-protocol-ab.png" alt="FROGENT Eight-Task Benchmark Evaluation across Protocol A and Protocol B" width="100%" />
  <br />
  <sub><b>Protocol A (a–c) &amp; Protocol B (d–f):</b> Paired frozen one-pass evaluation across 12 base models (159 equal-task case units), Protocol A &rarr; Protocol B task-selected endpoint trajectory under GPT-5.6 Sol, and comparison against stateless direct LLMs and external agent adaptations (CLADD, Prompt-to-Pill, Robin).</sub>
</div>

<br />

- **Protocol A (Controlled 12-Model Paired Frozen Panel, panels a–c):** FROGENT increased the equal-task macro mean from **0.3714** to **0.4660** (**+0.0946** absolute gain on the 0–1 scale; 95% cluster-bootstrap CI `0.0678–0.1201`), improving **12/12** evaluated models (`+0.0467` to `+0.1895`).
- **Protocol B (Task-Selected Endpoint Comparison, panels d–f):** FROGENT is the only evaluated system covering **8/8** pipeline tasks, with cell-by-cell provenance transparently disclosed (`r02` deterministic structured-record binding for T2–T3; `GPT-5.6 Sol / high` chemistry-MCP runs using RDKit/frozen evidence for T4, T5, T7 alongside `Sol / high` external adaptations; paired Protocol A carried for T1, T6, T8). Live ADMET-AI, AutoDock Vina, PLIP XML, DirectMultiStep, rDock (MCP), and 3D generator executions are audited separately in component-level panels.
- **Closed-Loop Forge–Gauge Budget Allocation:** Under a strictly matched budget of 1,500 generation attempts across 15 pocket–seed cells, one Forge–Gauge feedback reallocation round improved valid rate by **+0.260** (`15/15` positive; Wilcoxon *p* = `6.10e-5`) and top-50 score by **+0.066** (*p* = `0.0020`) over uniform single-pass allocation.

<details>
<summary><b>Click to expand the 8-task benchmark overview &amp; frozen scoring contracts</b></summary>

| # | Benchmark Task | Source / Cases | Frozen 0–1 Metric | Key Evaluation Boundary |
| :-: | :--- | :--- | :--- | :--- |
| **T1** | Foundational biomedical knowledge | Exposed Q&A (20) | Normalized exact match | Exposed items; exact match without LLM judge |
| **T2** | Known-drug retrieval | UniProt / DrugBank (20) | Top-5 DrugBank ID hit rate | Top-5 deduplicated IDs only; SMILES unscored |
| **T3** | Known-target retrieval | Open Targets / UniProtKB (20) | Case-level exact set $F_1$ | Exact normalized string match without alias remapping |
| **T4** | Molecular properties | QED + 4 ADMET endpoints (20) | Equal-weight 5-endpoint composite | Native regression/classification metrics audited separately |
| **T5** | Virtual screening | DAVIS kinase panels (19 valid) | Exact top-1 SMILES hit rate | 1 source row retained as `null`; ABL1 Vina affinity audited separately |
| **T6** | Binding mechanism | RCSB PDB complexes (20) | Exact 5-field interaction count match | 12-complex typed PLIP XML audit fails closed on metal/water identities |
| **T7** | Molecular design | CrossDocked pockets (20) | 2D validity, uniqueness, QED, SA easiness | 3D pocket/clash, novelty &amp; 6-seed stability audited across 90 jobs |
| **T8** | Retrosynthesis planning | USPTO-50k / PaRoutes-style (20) | $(B_i + \mathrm{recall}_i)/2$ | Parse errors score 0; unmatched routes not judged chemically invalid |

</details>

---

## 🧬 Instrumented Long-Horizon Campaigns

Beyond unit benchmarks, we archived two fully instrumented multi-hour prospective discovery campaigns with per-call tool traces, stage ledgers, verified candidate structures, self-calibration rejections, and falsification protocols (see [docs/case-studies/README.md](docs/case-studies/README.md)):

| Campaign | Starting Goal | Stages &amp; Wall Time | Instrumented Tool Telemetry | Key Self-Corrections &amp; Deliverables | Artifacts |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Campaign 1: Cartilage Regeneration**<br />`cartilage-wish-20261215` | Unconstrained adult knee OA cartilage-regeneration wish *(target, modality &amp; ligand unspecified)* | **22 stages**<br />2.51 h (`9,035.8 s`)<br />`4,985.2 s` child CPU | **451 outer** / **852 total** events (`841` ok, `11` failed retained, `0` unclosed) across **52 tools** | Rejected bulk OA *HPGD* overexpression via 3 GEO cohorts; calibrated $\text{NAD}^+$-retained HPGD (9PFL/9PFM, 6/6 < 2 Å); audited 1,077 poses, 228 ADMET outputs (9 excluded), 72 transport scenarios &amp; 45 routes (2 precursor repairs) &rarr; **4 probes + 12-donor explant plan** | [Index](docs/case-studies/README.md) · [Report](docs/case-studies/cartilage-wish-20261215.md) · [Protocol](evaluation/long_horizon/cartilage-wish.json) · [Outputs](runtime/long_horizon/cartilage-wish-20261215/final/) |
| **Campaign 2: Selective BRD4-BD1 Design**<br />`brd4-bd1-20261214` | Selective BRD4-BD1 (6SWN/6SWQ) optimization vs. BD2 (6SWP/6SWO) | **18 stages**<br />5.53 h (`19,897.0 s`)<br />`8,290.1 s` child CPU | **1,574 outer** events (`1,558` ok, `16` failed retained, `0` unclosed) across **51 tools** + **4,485 remote `qvina` calls** | Auto-revoked docking affinity/selectivity inference after GSK046 (~10 Å shift) &amp; $(S)$/$(R)$-JQ1 inversion; verified 1,323 3D poses, 150 PLIP runs, 288 ADMET outputs (17 excluded) &amp; 78 routes (10 precursor repairs) &rarr; **5 designs + 6 matched controls** | [Index](docs/case-studies/README.md) · [Report](docs/case-studies/brd4-bd1-20261214.md) · [Protocol](evaluation/long_horizon/brd4-bd1.json) · [Outputs](runtime/long_horizon/brd4-bd1-20261214/final/) |

### Visual Evidence Gallery (Campaign 1: `cartilage-wish-20261215`)

<table>
  <tr>
    <td align="center" width="50%">
      <img src="runtime/long_horizon/cartilage-wish-20261215/figures/target-expression.png" alt="GEO Human Cartilage Differential Expression Re-Analysis" width="100%" />
      <br />
      <sub><b>Independent GEO Transcriptomics Audit:</b> Covariate-adjusted GSE114007 (<i>n</i>=38) &amp; donor-paired GSE57218 (33 pairs) rejecting unqualified bulk <i>HPGD</i> overexpression.</sub>
    </td>
    <td align="center" width="50%">
      <img src="runtime/long_horizon/cartilage-wish-20261215/figures/native-redocking.png" alt="NAD+-Retained Native Redocking Calibration" width="100%" />
      <br />
      <sub><b>Native Rigid-Cofactor Calibration:</b> Explicit NAD<sup>+</sup>-retained redocking on PDB 9PFL &amp; 9PFM (6/6 seeds &lt; 2 &Aring; heavy-atom RMSD).</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="runtime/long_horizon/cartilage-wish-20261215/figures/exposure-scenarios.png" alt="Cartilage Reaction-Diffusion-Binding-Clearance Scenarios" width="100%" />
      <br />
      <sub><b>Quantitative Dosing Falsification:</b> 72 equal-dose reaction–diffusion–binding–clearance simulations in thin (0.07 mm) vs. thick (2 mm) cartilage.</sub>
    </td>
    <td align="center" width="50%">
      <img src="runtime/long_horizon/cartilage-wish-20261215/candidates/round2-identity-grid.png" alt="Verified Round 2 HPGD Probe Structures" width="100%" />
      <br />
      <sub><b>Stereochemistry-Verified Round 2 Probes:</b> Explicit chemical forms audited via canonical SMILES, InChIKey, and 3D coordinate stereo-reconstruction.</sub>
    </td>
  </tr>
</table>

---

## 📂 Repository Structure

```text
FROGENT/
├── agent/              # Core agent runtime (app, core, research, design, molecular, docking, llm, evaluation)
│   └── docking/        # Dynamic Vina/PLIP adapters, microstates, pose validation & native rigid-cofactor retention
├── skills/             # Executable research skills (including open-ended target discovery)
├── mcp/                # Standardized MCP servers (chemistry_mcp, structured_retrieval_mcp, TrioWorkspace, rdock_mcp_server)
├── app/                # Flask web platform, 3D viewer, SSE streaming & Markdown/PDF/OOXML Word export
├── evaluation/         # Eight-task benchmark suite, exposed case packs & long-horizon campaign protocols
├── scripts/            # Web launcher, regression checks, repository audit & long-horizon execution/audit scripts
├── tests/              # Unit, workflow, safety-contract, chemical-identity & rigid-cofactor regression tests
├── docs/               # Architecture, harness, model policy, manuscript ledger, visual assets & case studies
└── runtime/            # Local environments/caches (gitignored) + curated benchmark & long-horizon audit artifacts
```

Plugin manifests reside at the repository root (`.codex-plugin/`, `.mcp.json`, and `.app.json`). The Git tree excludes credentials, licensed binaries, model weights, runtime databases, bulky third-party downloads, and generated user data. The [December 2026 Communications Biology revision](https://github.com/SZU-ADDG/FROGENT/releases/tag/commsbio-revision-20261219) includes the property prediction weights as a release asset.

---

## 🚀 Installation & Quick Start

FROGENT requires **Python 3.12+** (and **Node.js** for OOXML Word report export).

```bash
# 1. Clone the repository
git clone https://github.com/SZU-ADDG/FROGENT.git
cd FROGENT

# 2. Install Python and Node dependencies
python3 -m pip install -r requirements.txt
npm ci --ignore-scripts

# 3. Configure local provider credentials (only for external services you plan to call)
cp .env.example .env

# 4. Launch the local FROGENT web server
python3 scripts/run_app.py
```

> **Note:** An OpenAI API key is **not** required to run the credential-free core harness, regression tests, or frozen benchmark replay. Configure only the credentials needed by your chosen external providers, or try the hosted web platform directly at [https://frogent.szuaddg.com](https://frogent.szuaddg.com).

---

## ✅ Verification & Reproducibility

Run the credential-free regression suite, exact frozen evaluation replay, and repository boundary audit:

```bash
python3 scripts/check.py
python3 scripts/audit_repository.py
```

- `scripts/check.py` verifies frontend JavaScript syntax, executes the unit and workflow test suite under `tests/` (cleanly skipping optional chemistry-binary tests when `rdkit`/`meeko`/`gemmi`/local Vina are not installed), and replays the committed frozen evaluation manifest (`evaluation/cases/research-eval-v1.manifest.json`).
- `scripts/audit_repository.py` validates the repository directory structure, tracked `runtime/` boundaries, 10 MiB per-file limit, module size cap (<= 260 lines), and absence of symlinks or retired snapshot paths.

The [eight-task regression inputs](evaluation/benchmarks/data/eight-task/) cover all 160 cases. A fresh clone includes the two comparison protocols, four score summaries and the recorded Robin resources used by these checks. To check prompt construction and comparison data offline, run the following commands from the repository root after installing the project dependencies.

```bash
python3 -m unittest discover -s tests -p 'test_clean_ten_model_panel.py'
python3 -m unittest discover -s tests -p 'test_external_current_model_adaptations.py'
python3 -m unittest discover -s tests -p 'test_networked_three_seed_comparison.py'
```

These checks use the published model inputs and recorded aggregate results. Rescoring new predictions requires the separate reference answers.

The ADMET metric tests run independently of model inference. The exposed 20-case property rerun used **ADMET-AI 2.0.1**. To reproduce that version, download the [official wheel mirrored on GitHub](https://github.com/SZU-ADDG/FROGENT/releases/download/commsbio-revision-20261219/admet_ai-2.0.1-py3-none-any.whl) and run `python3 -m pip install ./admet_ai-2.0.1-py3-none-any.whl`. It includes five classification and five regression checkpoints. The wheel matches the [PyPI distribution](https://pypi.org/project/admet-ai/2.0.1/#files) and retains the [upstream MIT license](https://github.com/SZU-ADDG/FROGENT/releases/download/commsbio-revision-20261219/ADMET-AI-LICENSE.txt). Other providers may require separate access or credentials.

The two rigid-cofactor integration tests use AutoDock Vina 1.2.7 at `runtime/tools/vina/1.2.7/vina` and the Meeko executables `mk_prepare_ligand.py` and `mk_prepare_receptor.py` under `runtime/long_horizon/brd4-bd1-20261214/venv/bin/`. These local tools are excluded from Git. The adapter import test runs with Python site packages disabled.

---

## 📚 Documentation

| Topic | Document |
| :--- | :--- |
| System architecture &amp; module boundaries | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Agent harness, Global Context &amp; Evidence Gate | [docs/HARNESS.md](docs/HARNESS.md) |
| Literature intelligence &amp; provenance retrieval | [docs/LITERATURE_INTELLIGENCE.md](docs/LITERATURE_INTELLIGENCE.md) |
| Qualitative scientific judgment &amp; hypothesis ranking | [docs/QUALITATIVE_JUDGMENT.md](docs/QUALITATIVE_JUDGMENT.md) |
| Model roles &amp; benchmark isolation policy | [docs/MODEL_POLICY.md](docs/MODEL_POLICY.md) |
| Evaluation protocols &amp; scoring contracts | [docs/EVALUATION.md](docs/EVALUATION.md) |
| Instrumented long-horizon discovery campaigns | [docs/case-studies/README.md](docs/case-studies/README.md) |

---

## Citation

If you use FROGENT, its benchmarks, or its case studies in your research, please cite our paper.

Qihua Pan, Dong Xu, Qianwei Yang, Jenna Xinyi Yao, Sisi Yuan, Zexuan Zhu, Jianqiang Li, and Junkai Ji. **[FROGENT: An End-to-End Full-process Drug Design Multi-Agent System](https://arxiv.org/abs/2508.10760)**. arXiv:2508.10760v2 (2026). [DOI](https://doi.org/10.48550/arXiv.2508.10760)

```bibtex
@misc{pan2026frogent,
  title         = {{FROGENT}: An End-to-End Full-process Drug Design Multi-Agent System},
  author        = {Pan, Qihua and Xu, Dong and Yang, Qianwei and Yao, Jenna Xinyi and
                   Yuan, Sisi and Zhu, Zexuan and Li, Jianqiang and Ji, Junkai},
  year          = {2026},
  eprint        = {2508.10760},
  archivePrefix = {arXiv},
  primaryClass  = {q-bio.BM},
  doi           = {10.48550/arXiv.2508.10760},
  url           = {https://arxiv.org/abs/2508.10760}
}
```
