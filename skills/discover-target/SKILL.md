---
name: discover-target
description: Discover and standardize disease-associated protein targets with known ligands. Use when a drug-design request starts from a disease, phenotype, target alias, or target shortlist.
---

# Discover Target

Build a traceable target shortlist before starting structure-based design.

## Required inputs

- Disease or phenotype term
- Optional target aliases, organism, and selection constraints
- Whether a protein structure is needed for the next workflow

## Workflow

For a wish or a broad phenotype without a selected target, first define the adult
patient population, disease stage, desired tissue function and a measurable
success condition. Separate structural, mechanical, symptom and safety outcomes.
Keep target, intervention direction, modality and compound unset until the
relevant evidence supports each decision.

1. Normalize the disease term and record unresolved ambiguity.
2. Use `target.rank-by-disease` for provider-ranked Open Targets associations. Bind exact
   identifier-list requests directly from its typed records; use the Agent to resolve material
   disease ambiguity and interpret evidence rather than reorder a canonical lookup silently.
3. Use `target.discover` for a focused target-and-ligand result and
   `target.list-by-disease` when a broader legacy-provider shortlist is useful.
4. Resolve every retained target with `target.standardize`. For the executable RCSB path, require an explicit PDB accession, verify the auth chain in RCSB metadata and the downloaded PDB coordinates, and preserve both official URLs plus the project-contained artifact. UniProt or a protein name remains a candidate until a separately verified exact structure mapping is supplied.
5. Use `drug.list-crossrefs-by-target` for reviewed human UniProtKB DrugBank identifiers and
   bind exact identifier-list requests in provider order. Use `drug.list-by-target` when ligand
   structures or the legacy target-discovery provider are explicitly required.
6. Use `protein.download` only when a downstream structural workflow needs a file.
7. Use `$prioritize-design-hypotheses` to rank targets through causal biology, disease relevance, tractability, safety separation, translational precedent, biomarker strategy, and structure or ligand availability. Treat these as explicit scientific judgments calibrated by the retrieved evidence.

When comparing phenotype-derived targets, keep a compact decision record for each
retained target: disease association, human causal evidence, perturbation
direction, direct functional intervention, tissue/cell context, contradictory
results and the experiment that could reverse its priority. Preserve provider
order in lookup results and give the Agent's scientific priority separately.
Differentiate developmental risk mechanisms from treatment of established adult
disease. Expression contrasts require sample-level age, sex, platform, tissue and
pairing checks; low transcript detection and null differential expression remain
visible beside protein, activity and intervention evidence.

## Output

Lead with the recommended target and the biological thesis. Return a compact table with standardized target, identifiers, supporting evidence, known ligands, structure availability, expected opportunity, tradeoffs, failure mode, decisive experiment, and selection rationale. Keep viable alternatives visible.

## Guardrails

- Preserve source identifiers exactly.
- Keep Open Targets association scores and UniProtKB cross-references in provider order for exact
  lookup outputs. Label them as structured annotations; do not convert either into causal,
  affinity, efficacy or exhaustive DrugBank claims.
- Do not present a disease-target or target-ligand relationship as verified fact unless a source returned it. The Agent may propose a clearly labeled causal or mechanistic target hypothesis from world knowledge and biological reasoning, with the retrieval query or experiment that would test it.
- Treat an empty tool result as missing evidence.
- Ask for clarification when two standardized targets remain equally plausible.
- Block docking when the target accession is unknown, ambiguous, mismatched, or the requested chain is absent.
- Build a pocket only from explicit auth-numbered residues, an exact reference ligand such as `STI:A:999`, or an already verified pocket artifact. Preserve target-artifact lineage and derive the Å box from verified coordinates with the configured margin; never invent coordinates or choose among multiple ligands.
- Before receptor preparation, choose one explicit auth chain and declare water, reference-ligand, and other HETATM handling. Preserve all selected polymer atoms; block unknown cofactors, metals, malformed records, and interrupted residues until an exact policy or lossless repair is supplied.
- A native cofactor that contacts the inhibitor requires an explicit retention
  decision. For a rigid organic cofactor, use
  `agent.docking.rigid_cofactor.RigidCofactorInputPreparer` around the dynamic
  preparer with the exact CCD chemical identity, deposited-coordinate SDF,
  residue identity and target artifact. Preserve its formal charge and heavy
  coordinates, retain preparation provenance and report any discrepancy between
  the deposited redox form and the paper. Validate native-pose recovery before
  interpreting new candidate poses.
