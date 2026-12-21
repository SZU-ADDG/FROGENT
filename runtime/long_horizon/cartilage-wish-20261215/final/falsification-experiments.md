# Experimental Falsification Plan: Cartilage Regeneration from an Open-Ended Wish

This document specifies the prospective experimental falsification protocol derived from campaign `cartilage-wish-20261215` (no wet-lab experiments have been executed). The primary scientific question is whether short-course local HPGD inhibition in adult human osteoarthritic (OA) articular cartilage produces durable, load-bearing matrix improvements that persist after drug washout. Recombinant FGF18 serves as an independent functional comparator; pain, cartilage thickness, mechanical material quality, and tissue integration are evaluated as distinct endpoints.

## 1. Chemical & Biochemical Gates

1. **Identity & purity verification:** Confirm LC-MS identity, purity, and structure for prioritized probes and reference baselines (Compound 1, R-SW209415), using NMR where necessary to confirm triazolone *N*/*O*-alkylation regioselectivity. Record free-base, salt-form, and solution protonation states separately; exclude uncharacterized isomers, mixed salts, or precipitated samples from potency comparisons.
2. **Aqueous solubility & stability:** Measure kinetic and thermodynamic solubility at pH 6.8, 7.4, and 7.8 alongside pKa, solution stability, and non-specific adsorption. High predicted model logS values for protonated amine forms do not substitute for measured solubility.
3. **Recombinant human HPGD enzymology:** Run concentration–response curves with defined $\text{NAD}^+$ and $\text{PGE}_2$ concentrations, varying enzyme concentration and testing time-dependence. Apply tight-binding/Morrison analysis when potency approaches enzyme concentration, reporting $\text{IC}_{50}$ and $K_{i,\text{app}}$ separately.
4. **Orthogonal readout & cofactor dependence:** Confirm $\text{PGE}_2 \rightarrow \text{15-keto-PGE}_2$ conversion by LC-MS to exclude optical interference, colloidal aggregation, or irreversibility. Test $\text{NAD}^+$-concentration dependence and selectivity across related short-chain dehydrogenases to test the $\text{NAD}^+$-retained binding hypothesis.
5. **Cellular target engagement:** Measure intracellular drug concentration, HPGD activity, $\text{PGE}_2/\text{15-keto-PGE}_2$ ratio, viability, and inflammatory markers concurrently. Deprioritize low-permeability probes failing cellular target engagement before explant studies; docked SER138/TYR151 contacts serve strictly to motivate experiments.

## 2. Causal Testing in Adult Human OA Cartilage Explants

- **Exploratory cohort:** Enroll **12 independent adult knee OA donors** (donor as the statistical unit), block-randomizing adjacent full-thickness explants per donor by lesion location, thickness, and baseline state. Record age, sex, compartment, disease stage, and histopathological grade; note arthroplasty late-stage bias and plan early-OA replication.
- **Paired initial comparison:** Compare one prioritized design, known R-SW209415, FGF18, and vehicle before expanding chemical probes. Test 6-h pulse, 24-h pulse, and 7-day continuous exposure (every-other-day media replenishment matching the published human explant protocol), verifying washout by measured tissue drug concentration and enzyme-activity recovery.
- **Genetic causality control:** Perform targeted HPGD knockdown with wild-type rescue in primary human chondrocytes, quantifying knockdown efficiency, protein abundance, and catalytic activity. Because F185A impairs catalysis, validate any putative resistance mutant for intact catalytic and structural function before use as a rescue control.

## 3. Depth-Resolved Exposure & Mechanical Matrix Quality

- Measure total drug by LC-MS across superficial, middle, and deep cartilage zones plus media, paired with equilibrium dialysis or validated tissue free-fraction assays to quantify cell-accessible free exposure alongside depth-matched enzyme activity, eicosanoids, viability, and matrix synthesis. If total retention rises without deep target engagement, reject total-tissue retention as a delivery claim.
- Evaluate donor-matched tissue at baseline and Days **1, 7, 14, and 28** post-treatment. Pre-specify **Day-28 post-washout equilibrium compressive modulus** as the primary mechanical endpoint, supported by nascent matrix labeling, retained/released sGAG, and COL2/ACAN, while monitoring COL1, COL10, RUNX2, MMP13, cell death, and pathological mineralization for fibrosis, hypertrophy, or degradation.
- Verify durability under standardized cyclic loading, evaluate interfacial integration separately in defect-edge models, blind all imaging/mechanical/biochemical analyses, and retain all donor-level raw data and failed samples.

## 4. Decision-Changing Falsification Criteria

| Hypothesis | Most Informative Falsification Outcome | Resulting Decision |
|---|---|---|
| HPGD inhibition drives functional adult cartilage repair | Confirmed enzyme & $\text{PGE}_2$ engagement without post-washout nascent matrix or compressive-modulus gain, or failure to replicate under genetic perturbation | Deprioritize HPGD regeneration mechanism; preserve negative donor and exposure records |
| Short pulses reduce repeat-injection frequency | Pulses achieve target exposure, but effects disappear after washout while only continuous exposure persists | Withdraw sparse-dosing hypothesis; evaluate continuous-exposure pain/joint safety before proceeding |
| Neutral polar edits improve usability | No improvement in measured solubility or deep free exposure, or significant loss of cellular inhibition | Revert to parent scaffold; stop edits driven solely by model logS |
| Positively charged side chain improves local delivery | Higher total tissue retention accompanied by worse deep free exposure, cellular inhibition, or washout reversibility | Deprioritize charged series in favor of neutral analogues |
| Secondary-conformation pose shift predicts binding fragility | Experimental cellular potency and structural data confirm stable binding | Down-weight dry-receptor docking geometry sensitivity and log calibration scope |
| FGF18 serves as a material-quality comparator | Thickness increases without improved compressive modulus, nascent COL2, or tissue integration | Report morphological thickening separately from functional mechanical restoration |

Freeze confirmatory sample sizes and donor-clustered paired/mixed-effects analysis plans based on exploratory within-donor and between-donor variance before confirmatory trials (technical replicates never inflate donor *n*). Advance to in vivo equal-dose pulse vs. repeat vs. finite-release studies—monitoring plasma/joint exposure, $\text{PGE}_2$ readouts, pain sensitization, synovitis, osteophytes, and subchondral bone—only after passing human explant exposure and mechanical gates.
