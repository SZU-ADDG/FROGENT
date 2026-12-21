# FROGENT Manuscript Revision Plan & Evidence Index (`COMMSBIO-26-4686-T`)

This document summarizes the manuscript revision structure and points to the versioned evidence ledgers tracked in this repository. All detailed reviewer responses, claim-to-provider mappings, and reproducible evaluation protocols are maintained under [`docs/manuscript/`](docs/manuscript/) and [`docs/case-studies/`](docs/case-studies/).

## Revision Readiness & Core Principles

- **Status:** Revision package complete and aligned with the *Communications Biology* manuscript and Supplementary Information.
- **Training-free specialization:** FROGENT performs no task-specific parameter fine-tuning on its underlying language models; specialization arises purely at inference time through role contracts, typed schemas, evidence admission gates, project-scoped Global Context, and MCP tool permissions.
- **Protocol transparency:** Protocol A (12-model paired frozen one-pass evidence-conditioned panel) and Protocol B (task-selected FROGENT endpoints compared alongside external agent adaptations under GPT-5.6 Sol) are separated explicitly with cell-by-cell provenance, frozen status, and reasoning-effort settings.
- **Evidence boundaries:** All eight benchmarks are disclosed as exposed evaluations for controlled within-panel comparison and error localization rather than hidden held-out generalization tests; unmeasured metrics (such as closed-provider tokens and cloud energy) remain explicitly marked `not_measured`.

## Key Revision Workstreams

1. **Novelty & Long-Horizon Endurance:**
   - Added a six-dimension architectural comparison against OriGene, ChatDrug, ChemCrow, CLADD, Robin, and Prompt-to-Pill (Supplementary Table 9).
   - Added two fully instrumented multi-hour prospective discovery campaigns in [`docs/case-studies/README.md`](docs/case-studies/README.md):
     - `cartilage-wish-20261215` (22 stages, 2.51 h, 451 outer / 852 total tool events across 52 tool interfaces);
     - `brd4-bd1-20261214` (18 stages, 5.53 h, 1,574 outer tool events across 51 tool interfaces + 4,485 reconciled remote `qvina` backend calls).
2. **Public Access & International Documentation:**
   - Restored the public web platform URL (`https://frogent.szuaddg.com`) across the manuscript and documentation.
   - Standardized the repository README, architecture/harness documentation, and case-study guides into English.
3. **Protocol Reconciliation & Vertical Restructuring:**
   - Unified the conceptual workflow, Protocol A, Protocol A→B transition, and Protocol B comparisons into Figure 2 with cell-by-cell reconciliation (Supplementary Table 6).
   - Structured the manuscript and Supplementary Information vertically: operational architecture → full closed-form specifications of Benchmarks 1–8 → comparative results → case-study supporting audits → reproducibility, safety, failure localization, and provider inventory.
4. **Structural Attribution & Ablation Verification:**
   - Separated the independent ABL1–imatinib (PDB: 1IEP/STI) seven-pose Vina redocking/relaxation sensitivity check from Case Study 3 (CAII, PDB: 3K34) and documented exact raw Vina-docked pose provenance.
   - Confirmed worker-matched three-worker configurations across both arms of the Global Context ablation (vs. one-worker Retrieve- and Gauge-removal contrasts).

## Linked Manuscript Evidence Ledgers

- [`docs/manuscript/revision-evidence-ledger.md`](docs/manuscript/revision-evidence-ledger.md)
- [`docs/manuscript/provider-claim-matrix.md`](docs/manuscript/provider-claim-matrix.md)
- [`docs/manuscript/paired-model-frogent-benchmark-protocol.md`](docs/manuscript/paired-model-frogent-benchmark-protocol.md)
- [`docs/manuscript/clean-ten-model-benchmark-protocol.md`](docs/manuscript/clean-ten-model-benchmark-protocol.md)
- [`docs/manuscript/response-to-reviewers.md`](docs/manuscript/response-to-reviewers.md)
- [`docs/manuscript/submission-checklist.md`](docs/manuscript/submission-checklist.md)
- [`docs/case-studies/README.md`](docs/case-studies/README.md)
