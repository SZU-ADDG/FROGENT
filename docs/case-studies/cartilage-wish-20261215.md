# From an Open-Ended Cartilage-Regeneration Wish to Target Discovery and Experimental Decisions

Campaign `cartilage-wish-20261215` started from an unconstrained clinical wish: *"regenerate durable load-bearing articular cartilage in damaged joints while minimizing repeated injections."* No target, modality, or chemical scaffold was specified upfront. The workflow scoped the problem to adult knee osteoarthritis (OA) with residual cartilage, prioritized known HPGD tool inhibitor R-SW209415 to test whether local reversible inhibition preserves load-bearing matrix improvements after drug washout, retained recombinant FGF18 as an independent clinical-structure comparator, and delivered four prioritized exploratory probes across two design rounds.

## Execution Telemetry & Accounting

Recorded execution began at `2026-12-15T04:43:22.462774+00:00`, completed the scientific branch at `2026-12-15T07:12:08.357425+00:00`, and finalized at `2026-12-15T07:13:58.251096+00:00`, spanning **9,035.788 s (2.510 h)** of continuous retrieval, transcriptomic re-analysis, adapter upgrades, structural/ADMET verification, transport modeling, and synthesis auditing with zero artificial waits or duplicate padding.

| Audited Metric | Observed Value |
|---|---:|
| Outer recorded tool-start events | 451 |
| Total tool-start events including nested layers | 852 |
| Total completed / failed / unclosed calls | 841 / 11 / 0 |
| Distinct logged tool names | 52 |
| Public human GEO cohorts / deeply compared targets | 3 / 6 |
| New designed chemical forms / unique connectivities | 12 / 11 |
| Completed Vina runs / stereochemistry-verified poses | 120 / 1,077 |
| PLIP interaction analyses | 24 |
| ADMET forms × endpoints | 19 × 12 = 228 |
| Physically out-of-range ADMET outputs excluded | 9 |
| Equal-total-dose cartilage transport scenarios | 72 |
| Retrosynthesis proposals / step occurrences / unique transformations | 45 / 114 / 48 |
| Forward graph-verified step occurrences / repaired precursor errors | 83 / 2 |

Completed outer calls consumed **30.253 s** of self CPU and **4,985.222 s** of child-process CPU (summed at the outer layer only to avoid nested double-counting). Peak observed single-process RSS was **1,052,049,408 bytes (1.05 GB)** and peak child RSS was **868,007,936 bytes**.

Two specialist literature readers ran under `gpt-6-luna` (`reasoning_effort=max`): the target reader logged 37 known web calls (14 searches), and the clinical-translation reader logged a 69-event snapshot at 05:53:18 UTC plus 4 follow-up web checks. These partial counts are reported separately from the main recorder. LLM tokens, monetary costs, remote GPU/CPU hours, and system energy remain `not_measured`. Full telemetry is archived in [resource-statistics.json](../../runtime/long_horizon/cartilage-wish-20261215/final/resource-statistics.json) and [tool-calls.csv](../../runtime/long_horizon/cartilage-wish-20261215/final/tool-calls.csv).

## Target Discovery & Counter-Evidence

Screening 6,171 Open Targets OA associations surfaced mixed disease-risk, developmental, pain, and therapeutic signals; provider rank was never used directly as a regeneration ranking. Six prioritized targets—**HPGD, FGF18, ALDH1A2, GDF5, ADAMTS5, and CLK2**—were evaluated by adult causal falsifiability. FGF18 has human structural MRI precedent and higher clinical maturity, while HPGD was selected for the highest-information first mechanistic falsification test.

HPGD prioritization derives from adult murine perturbation and 7-day human OA explant enzymatic, matrix, and stiffness readouts ([Singla et al., Science](https://pubmed.ncbi.nlm.nih.gov/41308124/)). Independent re-analysis of three public human GEO cohorts rejected bulk human OA *HPGD* overexpression as a standalone premise:
- **GSE114007** (18 normal vs. 20 OA, adjusted for age, sex, and platform): $\Delta = 0.713\ \log_2(\text{CPM}+0.5)$, 95% CI `0.005–1.420`, Benjamini–Hochberg $q = 0.131$ (poor age overlap and pseudocount sensitivity).
- **GSE57218** (33 matched within-joint pairs): $\Delta = -0.034$ VST/RSN units, 95% CI `-0.087–0.019`, $q = 0.260$ (mixed joint types).
- **GSE104782** (1,464 accepted OA cells, no healthy controls): *HPGD* detected in only `8/1,464` cells.

Derived cohort tables and statistical checks are stored in [transcriptomics/](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics). Counter-evidence retained explicitly includes human biallelic *HPGD*-loss primary hypertrophic osteoarthropathy ([Uppal et al., Nat. Genet. 2008](https://pubmed.ncbi.nlm.nih.gov/18500342/)), a conflicting 2024 non-selective inhibitor abstract ([Alsabri et al., 2024](https://doi.org/10.1016/j.jacl.2024.04.109)), and Phase II/III clinical non-replication across comparator OA pathways. FGF18/sprifermin 2-year and 5-year FORWARD data ([Hochberg et al., 2019](https://pubmed.ncbi.nlm.nih.gov/31593273/); [Eckstein et al., 2021](https://pubmed.ncbi.nlm.nih.gov/33962962/)) support MRI thickness separation without confirmed overall pain or mechanical-modulus restoration.

![Estimated differential expression and 95% CIs across six targets in two public human cartilage cohorts](../../runtime/long_horizon/cartilage-wish-20261215/figures/target-expression.png)

*Panels use dataset-specific units with 95% confidence intervals; neither cohort supports standalone bulk HPGD overexpression.*

## Chemistry, Native Cofactor Retention & Two-Round Verification

Human HPGD crystal structures [PDB 9PFL](https://www.rcsb.org/structure/9PFL) (Compound 1) and [PDB 9PFM](https://www.rcsb.org/structure/9PFM) (R-SW209415) ([Dodda et al., J. Med. Chem. 2025](https://doi.org/10.1021/acs.jmedchem.5c01231)) were prepared with explicit rigid **$\text{NAD}^+$** cofactor retention using verified CCD charges/protonation and PubChem/3D-coordinate stereochemical reconciliation (preserving the discrepancy between deposited CCD $\text{NAD}^+$ and assay NADH as an explicit scope boundary).

Native redocking achieved **6/6 top-1 heavy-atom RMSDs below 2 Å (`0.662–1.031 Å`)** across three seeds per structure, whereas potent vs. weak reference Vina scores differed by only `0.111 kcal/mol`, restricting Vina strictly to geometric compatibility rather than affinity ranking. The new rigid-cofactor preparer passed 3 structure/Meeko/Vina tests alongside 8 dynamic-Vina and 6 PLIP regression checks.

![Native ligand redocking calibration with explicit rigid NAD+ cofactor retention](../../runtime/long_horizon/cartilage-wish-20261215/figures/native-redocking.png)

*Bars show mean ± sample s.d. across three seeds in the deposited receptor frame without ligand alignment.*

Round 1 explored solvent-exposed *N*-substituents on the known core; Round 2 introduced neutral alcohol-length, short-amide, and explicit `+1` charged comparators driven by ADMET and conformational feedback, rejecting implausible neutral-pH amide-nitrogen protonation. All **1,077 recovered poses** passed canonical SMILES, InChIKey, and 3D-coordinate stereochemistry verification. High-exhaustiveness confirmation (`exhaustiveness=32`, 3 new seeds) across 9PFL and 9PFM revealed consistent sub-1.01 Å 13-atom core RMSDs in 9PFL alongside ~2.3 Å shifts in 9PFM (shared by parent Compound 1):

| Chemical Form | Protein | Vina Mean ± Seed s.d. (kcal/mol) | Core RMSD Across 3 Seeds (Å) |
|---|---|---:|---|
| `compound1` | 9PFL | -13.296 ± 0.241 | 1.004, 0.382, 0.975 |
| `compound1` | 9PFM | -11.606 ± 0.074 | 2.271, 0.714, 2.309 |
| `r1_Nhydroxyethyl` | 9PFL | -12.157 ± 0.313 | 0.639, 0.642, 0.690 |
| `r1_Nhydroxyethyl` | 9PFM | -10.895 ± 0.416 | 2.311, 2.384, 0.808 |
| `r2_Nmethylcarbamoylmethyl` | 9PFL | -12.729 ± 0.403 | 0.616, 0.350, 0.637 |
| `r2_Nmethylcarbamoylmethyl` | 9PFM | -10.876 ± 0.150 | 2.323, 2.312, 2.325 |
| `r2_Nhydroxypropyl` | 9PFL | -11.961 ± 0.417 | 0.436, 0.764, 0.511 |
| `r2_Nhydroxypropyl` | 9PFM | -10.390 ± 0.612 | 0.868, 0.902, 2.346 |
| `r2_Ndimethylaminoethyl_Hplus` | 9PFL | -11.253 ± 0.220 | 0.917, 0.599, 0.555 |
| `r2_Ndimethylaminoethyl_Hplus` | 9PFM | -10.421 ± 0.190 | 2.280, 2.295, 2.297 |

## Prioritized Experimental Probes

Known R-SW209415 is prioritized first for causal post-washout testing, alongside SW033291 and Compound 1 baselines. The four newly designed probes below are ranked strictly by experimental information value (no claims of experimental superiority or clinical candidacy):

| Priority | Form | Expected Information & Gain | Primary Trade-offs |
|---:|---|---|---|
| 1 | `r1_Nhydroxyethyl` | Small neutral polar edit with all three sub-0.7 Å 9PFL cores; tests aqueous compatibility without introducing a strongly basic group. | Predicted logS shift vs. parent is below provider MAE; 9PFM poses shift and cellular entry is unknown. |
| 2 | `r2_Nhydroxypropyl` | Matched alcohol-length probe predicts logS `-2.867` vs. parent `-3.623`; 3/3 primary cores < 0.8 Å and 2/3 secondary cores < 1 Å. | Extra rotatable bond, unverified alcohol metabolism, and one invalid negative predicted hepatocyte clearance; 9PFM sensitivity remains. |
| 3 | `r2_Nmethylcarbamoylmethyl` | Short neutral amide tests a distinct hydration/lattice trade-off while retaining 3/3 primary cores < 0.65 Å. | TPSA 101 and added amide may impair cell entry or raise lattice energy; modest logS gain (`+0.205`); 3/3 secondary cores shift ~2.3 Å. |
| 4 | `r2_Ndimethylaminoethyl_Hplus` | Explicit `+1` comparator tests charge-sensitive poses and measured matrix/free-drug partitioning against the neutral parent. | Charge shifts model outputs without proving solubility or retention; both predicted clearance outputs are physically invalid and excluded. |

Across 228 ADMET outputs (19 forms × 12 endpoints), 9 negative clearances or out-of-range PPBR values were excluded while preserving raw outputs. Across 45 DirectMultiStep proposals (114 step occurrences, 48 distinct transformations), forward reaction-graph replay verified 83/114 step occurrences and repaired two constitutional precursor errors (a defluorinated bis-benzoxazinone and an unfused monocyclic precursor) to recover exact target structures.

## Quantitative Test of the Dosing Wish

Seventy-two equal-total-dose reaction–diffusion–binding–clearance sensitivity scenarios ($D = 0.36\ \text{mm}^2/\text{h}$, binding retardation factor 10, synovial half-life 2 h; maximum relative mass-conservation error $1.96\times 10^{-6}$; 40-to-80 grid peak difference `0.024%`) showed that finite sustained release reshapes temporal profiles without automatically increasing deep-cartilage free exposure, while matrix binding delays deep free-drug arrival.

![Simulated deep-cartilage free-drug exposure under equal-total-dose release profiles](../../runtime/long_horizon/cartilage-wish-20261215/figures/exposure-scenarios.png)

*Thin (`0.07 mm`) and thick (`2 mm`) cartilage curves are normalized separately and represent sensitivity bounds rather than fitted clinical PK.*

## 22-Stage Evidence & Decision Ledger

| Stage | Objective | Observed Outcome & Decision | Primary Evidence |
|---|---|---|---|
| 01 | Translate wish to therapeutic target & endpoints | Scoped to adult OA, post-washout load-bearing matrix, and reduced dosing frequency. | [protocol.json](../../runtime/long_horizon/cartilage-wish-20261215/protocol.json) |
| 02 | Define disease stage & eligible patient subset | Scoped to residual-cartilage OA; separated pain, function, synovium, and bone. | [protocol.json](../../runtime/long_horizon/cartilage-wish-20261215/protocol.json) |
| 03 | Mechanistic hypotheses & candidate discovery | Screened 6,171 Open Targets associations; preserved provider ordering. | [open-targets-ranked.json](../../runtime/long_horizon/cartilage-wish-20261215/targets/open-targets-ranked.json) |
| 04 | Human genetics & causal direction audit | Independently checked human genetics and adult intervention direction. | [target-evidence.json](../../runtime/long_horizon/cartilage-wish-20261215/reviews/target-evidence.json) |
| 05 | Independent human cartilage RNA-seq analysis | GSE114007 (18 normal vs. 20 OA) adjusted for age, sex, and platform. | [GSE114007-analysis.json](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics/GSE114007-analysis.json) |
| 06 | Cellular localization & confounding audit | Integrated 33 donor pairs (GSE57218) and 1,464 cells (GSE104782); rejected bulk HPGD overexpression. | [GSE104782-localization.json](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics/GSE104782-localization.json) |
| 07 | Cross-evidence target comparison & ranking | Ranked six targets; prioritized HPGD falsification alongside FGF18 comparator. | [target-modality-decision.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/target-modality-decision.json) |
| 08 | Contrary perturbations & clinical non-replication | Preserved 2024 contrary abstract, clinical failures, and transport bounds. | [translation-evidence.json](../../runtime/long_horizon/cartilage-wish-20261215/reviews/translation-evidence.json) |
| 09 | Modality & dosing constraint selection | Prioritized deep free-exposure measurement comparing local pulses vs. sustained exposure. | [model-and-numerical-checks.json](../../runtime/long_horizon/cartilage-wish-20261215/exposure/model-and-numerical-checks.json) |
| 10 | Target standardization & biochemical mechanism | Verified six reviewed human targets and NAD-dependent HPGD catalysis. | [standardized-hypotheses.json](../../runtime/long_horizon/cartilage-wish-20261215/targets/standardized-hypotheses.json) |
| 11 | Structure, cofactor & pocket verification | Reconciled 9PFL/9PFM, native ligands, rigid $\text{NAD}^+$, CCD charges, and coordinates. | [9PFL/binding.json](../../runtime/long_horizon/cartilage-wish-20261215/structures/9PFL/binding.json) |
| 12 | Reference potency & chemical identity check | Matched 16 exact records from 786 ChEMBL entries across 10 assay contexts. | [reference-activities.json](../../runtime/long_horizon/cartilage-wish-20261215/references/reference-activities.json) |
| 13 | Docking & mechanism discriminator calibration | 6/6 native redocking RMSDs < 2 Å; scores bounded to geometry only. | [redocking.json](../../runtime/long_horizon/cartilage-wish-20261215/calibration/redocking.json) |
| 14 | Round 1 candidate hypothesis generation | Proposed six explicit Round 1 forms preserving the known binding core. | [round1-panel.json](../../runtime/long_horizon/cartilage-wish-20261215/candidates/round1-panel.json) |
| 15 | Round 1 pose, interaction & property check | Cross-checked 36 Round 1 Vina runs, ADMET outputs, and 14 PLIP analyses. | [round1-summary.json](../../runtime/long_horizon/cartilage-wish-20261215/interactions/round1-summary.json) |
| 16 | Counter-evidence-driven refinement | Guided edits using ADMET anomalies, conformation shifts, and protonation states. | [round1-review.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/round1-review.json) |
| 17 | Round 2 candidate generation & filtering | Proposed six Round 2 forms; rejected implausible amide-nitrogen protonation. | [round2-panel.json](../../runtime/long_horizon/cartilage-wish-20261215/candidates/round2-panel.json) |
| 18 | Independent-seed & cross-structure confirmation | Executed 30 high-exhaustiveness runs with per-pose 3D-stereochemistry verification. | [final-recommendations.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/final-recommendations.json) |
| 19 | Cartilage exposure & dosing evaluation | Ran 72 equal-dose diffusion/clearance scenarios with conservation & grid checks. | [scenario-results.csv](../../runtime/long_horizon/cartilage-wish-20261215/exposure/scenario-results.csv) |
| 20 | Retrosynthesis & explicit precursor audit | Audited 45 proposals (114 step occurrences); repaired 2 constitutional precursor errors. | [explicit-precursor-repairs.json](../../runtime/long_horizon/cartilage-wish-20261215/synthesis/explicit-precursor-repairs.json) |
| 21 | Final ranking & falsification protocol | Prioritized known tool probes first, followed by four ranked exploratory designs. | [falsification-experiments.md](../../runtime/long_horizon/cartilage-wish-20261215/final/falsification-experiments.md) |
| 22 | Final telemetry reconciliation & export | Reconciled layered tool counts, CPU/RSS telemetry, and verified deliverables. | [resource-statistics.json](../../runtime/long_horizon/cartilage-wish-20261215/final/resource-statistics.json) |

## Execution Boundary & Deliverables

This run is an autonomous FROGENT operational audit combining FROGENT adapters, live MCP providers, and public biomedical databases; it is archived as a single-workflow prospective audit rather than a comparative runtime benchmark or wet-lab efficacy demonstration. During execution, FROGENT autonomously diagnosed and resolved toolchain edge cases, contributing reusable product upgrades including native rigid-cofactor retention (`agent/docking/rigid_cofactor.py`) and the open-ended, counter-evidence-preserving target-discovery skill (`skills/discover-target/SKILL.md`).

All failed HTTP, Meeko, ADMET, and route events are preserved in [failed-calls.json](../../runtime/long_horizon/cartilage-wish-20261215/final/failed-calls.json), and literature coverage is recorded in [qualified-source-records.json](../../runtime/long_horizon/cartilage-wish-20261215/literature/qualified-source-records.json). Key deliverables include [all-chemical-forms.csv](../../runtime/long_horizon/cartilage-wish-20261215/final/all-chemical-forms.csv), [all-chemical-forms-2d.sdf](../../runtime/long_horizon/cartilage-wish-20261215/final/all-chemical-forms-2d.sdf), [recommended-poses.sdf](../../runtime/long_horizon/cartilage-wish-20261215/final/recommended-poses.sdf), [falsification-experiments.md](../../runtime/long_horizon/cartilage-wish-20261215/final/falsification-experiments.md), [verification.json](../../runtime/long_horizon/cartilage-wish-20261215/final/verification.json), and [manifest.json](../../runtime/long_horizon/cartilage-wish-20261215/final/manifest.json).
