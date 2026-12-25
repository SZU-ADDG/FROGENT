from __future__ import annotations

import argparse
import dataclasses
import json
import os
from pathlib import Path

import gemmi
import numpy as np
from rdkit import Chem
from rdkit.Chem import AllChem, Descriptors, Lipinski, Draw, rdMolAlign, rdMolDescriptors
from rdkit.Chem.FilterCatalog import FilterCatalog, FilterCatalogParams
from rdkit.Contrib.SA_Score import sascorer

from run_long_horizon_case import CaseRun, ROOT, timestamp
from long_horizon_cartilage import CASE
from long_horizon_brd4 import contained, category_rows, load_binding, RecordedRunner, pose_molecule
from agent.core.contracts import ArtifactRef
from agent.docking.docking_types import VerifiedTargetIdentity, PocketRequest
from agent.docking.rcsb_pocket import RCSBPocketProvider


def source_file(run, relative, url):
    path = contained(run, relative)
    if not path.is_file():
        path.write_bytes(run.call("structure.download_official", {"url": url}, lambda: run.get(url)))
    return path


def component_template(run, code):
    source = source_file(run, f"structures/ccd/{code}.cif", f"https://files.rcsb.org/ligands/download/{code}.cif")
    block = gemmi.cif.read(str(source)).sole_block()
    atoms = category_rows(block, "_chem_comp_atom.")
    bonds = category_rows(block, "_chem_comp_bond.")
    mol = Chem.RWMol()
    indexes = {}
    for row in atoms:
        if row["type_symbol"] in {"H", "D"}:
            continue
        atom = Chem.Atom(row["type_symbol"])
        atom.SetFormalCharge(int(row["charge"]))
        atom.SetProp("pdb_atom_name", row["atom_id"])
        indexes[row["atom_id"]] = mol.AddAtom(atom)
    orders = {"SING": Chem.BondType.SINGLE, "DOUB": Chem.BondType.DOUBLE,
              "TRIP": Chem.BondType.TRIPLE, "AROM": Chem.BondType.AROMATIC}
    for row in bonds:
        if row["atom_id_1"] in indexes and row["atom_id_2"] in indexes:
            mol.AddBond(indexes[row["atom_id_1"]], indexes[row["atom_id_2"]], orders[row["value_order"]])
    result = mol.GetMol()
    Chem.SanitizeMol(result)
    return result, indexes


def native_from_template(template, indexes, residue):
    atoms = {atom.name: atom for atom in residue if atom.element.atomic_number > 1}
    if set(atoms) != set(indexes):
        raise ValueError(f"Incomplete or extra native atoms in {residue.name}")
    result = Chem.Mol(template)
    conformer = Chem.Conformer(result.GetNumAtoms())
    for name, index in indexes.items():
        p = atoms[name].pos
        conformer.SetAtomPosition(index, (p.x, p.y, p.z))
    result.AddConformer(conformer)
    Chem.AssignStereochemistryFrom3D(result, replaceExistingTags=True)
    return result


def write_sdf(path, molecule, name):
    molecule.SetProp("_Name", name)
    with Chem.SDWriter(str(path)) as writer:
        writer.write(molecule)


def prepare_structure(run, pdb_id):
    output = f"structures/{pdb_id}/binding.json"
    if (run.directory / output).exists():
        return run.read(output)
    source = (run.directory / "cofactor-dev/9pfl.cif.gz") if pdb_id == "9PFL" else source_file(
        run, f"structures/{pdb_id}/source.cif.gz",
        f"https://files.pdbj.org/pub/pdb/data/structures/divided/mmCIF/{pdb_id[1:3].lower()}/{pdb_id.lower()}.cif.gz")
    block = gemmi.cif.read(str(source)).sole_block()
    if block.find_value("_entry.id") != pdb_id:
        raise ValueError("Official structure identifier differs from requested entry")
    mappings = category_rows(block, "_struct_ref_seq.")
    if not any(row["pdbx_db_accession"] == "P15428" and "A" in row["pdbx_strand_id"].split(",") for row in mappings):
        raise ValueError("Experimental chain is not human HPGD P15428")
    structure = gemmi.make_structure_from_block(block)
    structure.merge_chain_parts()
    before = structure[0].count_atom_sites()
    structure.remove_alternative_conformations()
    removed = before - structure[0].count_atom_sites()
    chain = structure[0]["A"]
    code = "A1CH2" if pdb_id == "9PFL" else "SWL"
    ligands = [r for r in chain if r.name == code]
    cofactors = [r for r in chain if r.name == "NAD"]
    if len(ligands) != 1 or len(cofactors) != 1:
        raise ValueError("Expected one exact native inhibitor and one NAD in auth chain A")
    template, indexes = component_template(run, code)
    native = native_from_template(template, indexes, ligands[0])
    deposited_key = Chem.MolToInchiKey(native)
    normalization = None
    if code == "SWL":
        reference = run.read("references/SW209415-pubchem.json")["PropertyTable"]["Properties"][0]
        native = AllChem.AssignBondOrdersFromTemplate(Chem.MolFromSmiles(reference["SMILES"]), native)
        Chem.AssignStereochemistryFrom3D(native, replaceExistingTags=True)
        if Chem.MolToInchiKey(native) != reference["InChIKey"]:
            raise ValueError("Published R-sulfoxide does not match SWL experimental coordinates")
        normalization = {"deposited_inchikey": deposited_key,
            "published_inchikey": reference["InChIKey"],
            "method": "Apply PubChem CID129281194 bond orders and formal charges to the same 28 deposited heavy atoms; independently assign 3D stereochemistry; no coordinate movement.",
            "reason": "CCD SWL hydrogen/oxidation representation differs from the published neutral R-sulfoxide."}
    elif Chem.MolToInchiKey(native) != "BSUIDNIGESUTFD-UHFFFAOYSA-N":
        raise ValueError("Compound 1 graph differs from official A1CH2 identity")
    nad_template, nad_indexes = component_template(run, "NAD")
    nad = native_from_template(nad_template, nad_indexes, cofactors[0])
    native_path = contained(run, f"structures/{pdb_id}/native.sdf")
    nad_path = contained(run, f"structures/{pdb_id}/NAD-native.sdf")
    write_sdf(native_path, native, "compound1" if pdb_id == "9PFL" else "SW209415")
    write_sdf(nad_path, nad, "NAD")
    ligand_xyz = np.asarray(native.GetConformer().GetPositions())
    other_polymer = np.array([[a.pos.x, a.pos.y, a.pos.z] for ch in structure[0] if ch.name != "A"
                              for r in ch if r.het_flag == "A" for a in r if a.element.atomic_number > 1])
    minimum_other = float(np.linalg.norm(ligand_xyz[:, None] - other_polymer[None, :], axis=2).min()) if len(other_polymer) else None
    if minimum_other is not None and minimum_other < 5.0:
        raise ValueError("Another polymer chain contributes to the ligand pocket")
    local = gemmi.Structure()
    local.name = pdb_id
    local.add_model(gemmi.Model("1"))
    local[0].add_chain(chain.clone())
    local.remove_hydrogens()
    for r in local[0]["A"]:
        if r.name == code:
            r.name = "LIG"
    pdb_path = contained(run, f"structures/{pdb_id}/{pdb_id}-chain-A.pdb")
    # Preserve public input chemical identity in HEADER; store 5-char CCD name in separate mapping.
    pdb_path.write_text("HEADER    " + "HUMAN HPGD".ljust(40) + " " * 12 + pdb_id + "\n" + local.make_pdb_string())
    reference_ligand = f"LIG:A:{ligands[0].seqid}"
    removables = tuple(f"{r.name}:A:{r.seqid}" for r in local[0]["A"]
                       if r.het_flag == "H" and r.name not in {"LIG", "HOH", "WAT"})
    target = VerifiedTargetIdentity("pdb", pdb_id, ("A",),
        ArtifactRef(f"{pdb_id}-HPGD-chain-A", pdb_path.name, "chemical/x-pdb", str(pdb_path)),
        "rcsb-pdb", "official-mmcif", pdb_id, f"https://www.rcsb.org/structure/{pdb_id}", str(source))
    pocket = run.call("pocket.resolve", {"structure": pdb_id, "reference_ligand": reference_ligand}, lambda:
        RCSBPocketProvider(ROOT, run.directory / "pockets", margin=6).resolve(target,
            PocketRequest(f"{pdb_id}-HPGD", "A", "pdb_auth", "reference_ligand", reference_ligand=reference_ligand)))
    data = {"specification": {"ligand": "LIG", "original_ccd": code,
                              "compound": "compound1" if pdb_id == "9PFL" else "SW209415", "uniprot": "P15428"},
        "target": dataclasses.asdict(target), "pocket": dataclasses.asdict(pocket),
        "reference_ligand": reference_ligand, "native_sdf": str(native_path),
        "smiles": Chem.MolToSmiles(native), "inchikey": Chem.MolToInchiKey(native),
        "cofactor_sdf": str(nad_path), "cofactor_identity": f"NAD:A:{cofactors[0].seqid}",
        "cofactor_smiles": Chem.MolToSmiles(nad), "cofactor_inchikey": Chem.MolToInchiKey(nad),
        "cofactor_formal_charge": Chem.GetFormalCharge(nad), "source": str(source),
        "resolution_angstrom": block.find_value("_refine.ls_d_res_high"),
        "protein_domain_mappings": mappings, "other_chain_minimum_distance_angstrom": minimum_other,
        "removed_alternate_atoms": removed, "removable_components": removables,
        "normalization": normalization, "water_policy": "Remove crystallographic waters in docking; retain source and evaluate paper water-mediated contacts separately.",
        "redox_scope": "Deposited component is NAD; author methods report NADH incubation. This discrepancy limits electrostatic/redox interpretation and will be preserved.",
        "prepared_at": timestamp()}
    run.write(output, data)
    return data


def structures(run):
    run.stage = "11"
    for pdb_id in ["9PFL", "9PFM"]:
        data = run.call("structure.verify_identity_cofactor_and_pocket", {"pdb": pdb_id}, lambda p=pdb_id: prepare_structure(run, p))
        print(json.dumps({k:data[k] for k in ["inchikey", "smiles", "cofactor_inchikey", "cofactor_formal_charge", "other_chain_minimum_distance_angstrom"]}), flush=True)


def inventory(run):
    run.stage = "12"
    rows = []
    for name in ["SW033291", "SW209415", "SW222746", "ML148"]:
        record = run.read(f"references/{name}-pubchem.json")["PropertyTable"]["Properties"][0]
        molecule = Chem.MolFromSmiles(record["SMILES"])
        if Chem.MolToInchiKey(molecule) != record["InChIKey"]:
            raise ValueError(f"Reference identity mismatch: {name}")
        rows.append({"id": name, "smiles": Chem.MolToSmiles(molecule), "inchikey": record["InChIKey"],
                     "cid": record["CID"], "identity_source": "PubChem PUG REST", "role": "published reference"})
    for pdb in ["9PFL", "9PFM"]:
        data = run.read(f"structures/{pdb}/binding.json")
        if data["inchikey"] not in {r["inchikey"] for r in rows}:
            rows.append({"id": data["specification"]["compound"], "smiles": data["smiles"],
                         "inchikey": data["inchikey"], "identity_source": f"official {pdb} CCD graph and native coordinates", "role": "published reference"})
    activities = run.read("references/chembl-activities.json")
    selected = []
    for row in activities:
        mol = Chem.MolFromSmiles(row["canonical_smiles"]) if row.get("canonical_smiles") else None
        if mol is not None and Chem.MolToInchiKey(mol) in {r["inchikey"] for r in rows}:
            selected.append({k:row.get(k) for k in ["activity_id", "assay_chembl_id", "assay_description", "assay_type",
                "document_chembl_id", "document_journal", "document_year", "molecule_chembl_id", "canonical_smiles",
                "standard_type", "standard_relation", "standard_value", "standard_units", "data_validity_comment",
                "potential_duplicate", "activity_comment", "target_organism"]})
    run.write("references/reference-activities.json", selected)
    run.write("candidates/reference-panel.json", rows)
    print(json.dumps({"references": len(rows), "matched_activity_records": len(selected),
        "assays": sorted({r["assay_chembl_id"] for r in selected})}), flush=True)


def characterize(molecule, identifier, rationale, role="design hypothesis"):
    Chem.SanitizeMol(molecule)
    molecule = Chem.RemoveHs(molecule)
    parameters = FilterCatalogParams()
    parameters.AddCatalog(FilterCatalogParams.FilterCatalogs.PAINS)
    catalog = FilterCatalog(parameters)
    return {"id": identifier, "smiles": Chem.MolToSmiles(molecule), "inchikey": Chem.MolToInchiKey(molecule),
        "role": role, "rationale": rationale, "properties": {
            "molecular_weight": Descriptors.MolWt(molecule), "clogp": Descriptors.MolLogP(molecule),
            "tpsa": rdMolDescriptors.CalcTPSA(molecule), "hbd": Lipinski.NumHDonors(molecule),
            "hba": Lipinski.NumHAcceptors(molecule), "rotatable_bonds": Lipinski.NumRotatableBonds(molecule),
            "formal_charge": Chem.GetFormalCharge(molecule), "heavy_atoms": molecule.GetNumHeavyAtoms(),
            "fraction_csp3": rdMolDescriptors.CalcFractionCSP3(molecule), "sa_score": sascorer.calculateScore(molecule),
            "pains_alerts": [entry.GetDescription() for entry in catalog.GetMatches(molecule)]},
        "activity": "not_measured", "solubility": "not_measured", "cartilage_retention": "not_measured"}


def round1(run):
    run.stage = "14"
    parent_data = run.read("structures/9PFL/binding.json")
    parent = Chem.MolFromSmiles(parent_data["smiles"])
    query = Chem.MolFromSmarts("[CH3]")
    matches = parent.GetSubstructMatches(query)
    if len(matches) != 1 or parent.GetAtomWithIdx(matches[0][0]).GetNeighbors()[0].GetAtomicNum() != 7:
        raise ValueError("Compound 1 N-methyl attachment is not unique")
    specifications = [
        ("r1_Nethyl", "CC", "Small solvent-facing extension tests available space with modest lipophilicity cost."),
        ("r1_Nhydroxyethyl", "CCO", "Expose a terminal alcohol at the solvent-facing triazolone; preserve amide anchor and rigid core; test aqueous delivery against cell entry."),
        ("r1_Nmethoxyethyl", "CCOC", "Matched ether avoids an H-bond donor while adding a solvent-facing acceptor; test permeability versus aqueous compatibility."),
        ("r1_Ndifluoroethyl", "CC(F)F", "Probe a more metabolically resistant solvent substituent; fluorination benefit and solubility remain experimental."),
        ("r1_Ndimethylaminoethyl", "CCN(C)C", "Ionizable side chain tests solubility and cartilage matrix partition; cellular entry, synovial binding and prolonged exposure can reverse its priority.")]
    panel = []
    for identifier, fragment, rationale in specifications:
        products = Chem.ReplaceSubstructs(parent, query, Chem.MolFromSmiles(fragment), replaceAll=True)
        if len(products) != 1:
            raise ValueError("Expected a single explicit attachment product")
        panel.append(run.call("chemistry.characterize_design", {"id": identifier, "parent": parent_data["inchikey"],
            "substitution": fragment}, lambda mol=products[0], ident=identifier, why=rationale: characterize(mol, ident, why)))
    atom = matches[0][0]
    neighbor = parent.GetAtomWithIdx(atom).GetNeighbors()[0].GetIdx()
    edited = Chem.RWMol(parent)
    edited.RemoveAtom(atom)
    nitrogen = edited.GetAtomWithIdx(neighbor - (neighbor > atom))
    nitrogen.SetNumExplicitHs(1)
    nh = edited.GetMol()
    panel.append(run.call("chemistry.characterize_design", {"id": "r1_NH", "parent": parent_data["inchikey"]}, lambda:
        characterize(nh, "r1_NH", "Remove solvent N-methyl to reduce hydrophobicity and test donor/tautomer sensitivity without changing the buried anchor.")))
    controls = run.read("candidates/reference-panel.json")
    for ident, smi, value, endpoint in [
        ("Dodda12", "Cn1nc2cc(N(C)c3ccc(C(=O)N4CCC(F)(F)CC4)cc3)ccn2c1=O", .17, "Ki_app_nM"),
        ("Dodda13", "Cn1nc2cc(Oc3ccc(C(=O)N4CCC(F)(F)CC4)cc3)ccn2c1=O", 27., "IC50_nM")]:
        molecule = Chem.MolFromSmiles(smi)
        record = characterize(molecule, ident, "Manually transcribed published Table 1 structure; matched core/linker calibration, not a newly discovered molecule.", "published calibration")
        record["published_assay"] = {"doi": "10.1021/acs.jmedchem.5c01231", "table": 1,
            "enzyme_concentration_nM": .5, "endpoint": endpoint, "value": value,
            "scope": "Table combines IC50 and Morrison Ki_app. Treat as ordinal strong/weak calibration; do not convert different endpoint types into an affinity fold-change."}
        controls.append(record)
    for record in controls:
        if "properties" not in record:
            characterized = characterize(Chem.MolFromSmiles(record["smiles"]), record["id"],
                "Published identity-verified reference; separate assay contexts.", record["role"])
            record.update({k:v for k,v in characterized.items() if k not in record})
    run.write("candidates/calibration-panel.json", controls)
    run.write("candidates/round1-panel.json", panel)
    run.write("decisions/round1-design-rationale.json", {"parent": parent_data["inchikey"],
        "source": "Dodda 2025 crystal structure and SAR, Fig2 and Table1, PDF pages3 and5 visually inspected.",
        "hypothesis": "Preserve buried carbonyl/difluoropiperidine/benzoxazine anchor and change only the solvent-facing N-substituent.",
        "selection_rule": "Require exact chemical identity and plausible native-core geometry; prioritize a matched neutral polar probe with an ionizable comparator. Docking scores cannot establish potency, cartilage penetration or a minimum injection interval.",
        "novelty": "No patent or exhaustive prior-art search; no chemical novelty claim.",
        "no_target_leakage": "Target arose from phenotype evidence; published chemistry is an explicit starting scaffold rather than independent novelty evidence."})
    picture = Draw.MolsToGridImage([Chem.MolFromSmiles(r["smiles"]) for r in controls[-2:] + panel],
        molsPerRow=3, subImgSize=(560, 390), legends=[r["id"] for r in controls[-2:] + panel])
    picture.save(str(contained(run, "candidates/round1-identity-grid.png")))
    print(json.dumps([{"id":r["id"], **r["properties"]} for r in panel]), flush=True)


def round2(run):
    from long_horizon_brd4 import states

    run.stage = "16"
    first = {r["id"]: r for r in run.read("candidates/round1-panel.json")}
    geometry = run.read("geometry/top1-summary.json")
    if any(sum(r["id"] == identifier for r in geometry) != 6 for identifier in first):
        raise ValueError("Second-round selection requires all six first-round receptor/seed results")
    predictions = {r["id"]: r["prediction"] for r in run.read("properties/round1-panel-admet-summary.json")}
    run.write("decisions/round1-review.json", {
        "recorded_at": timestamp(), "decision_owner": "FROGENT scientific judgment after actual first-round results",
        "observations": [
            "All six designs retain a sub-1A invariant-core pose in all three 9PFL seeds without severe clashes.",
            "9PFM shifts most extended side-chain cores by about 2.3A; this exposes receptor-state sensitivity.",
            "Hydroxyethyl predicted logS is -3.143 versus parent -3.623; the 0.480 difference is smaller than provider-reported MAE 0.674.",
            "Dimethylaminoethyl neutral drawing predicts logS -2.646, but actual ionization, intracellular free concentration and matrix release remain unknown.",
            "NH removal retains favorable Vina geometry while predicting logS -4.693. Lower cLogP alone does not prioritize aqueous delivery.",
            "Difluoroethyl predicts logS -4.066 and adds no verified exposure advantage; stop this branch."],
        "next_hypotheses": ["Two short polar amides test a less flexible solvent substituent.",
            "A longer alcohol tests solvent placement at an explicit entropy cost.",
            "Removing one buried fluorine tests a smaller hydrophobic group while preserving the polar anchor.",
            "A protonated secondary amine and the first-round protonated tertiary amine test charge-sensitive poses."],
        "first_round_solubility_predictions": {k: v["Solubility_AqSolDB"] for k, v in predictions.items()},
        "selection_limit": "Six exact molecular forms. These are evidence-driven probes, with no predicted or measured affinity improvement claim."})
    parent = Chem.MolFromSmiles(run.read("structures/9PFL/binding.json")["smiles"])
    methyl = Chem.MolFromSmarts("[CH3]")
    if len(parent.GetSubstructMatches(methyl)) != 1:
        raise ValueError("Parent solvent N-methyl attachment is no longer unique")
    panel = []
    for identifier, fragment, why in [
        ("r2_Ncarbamoylmethyl", "CC(N)=O", "Short primary amide replaces the flexible alcohol terminus; test hydration versus cellular entry and crystal-lattice penalties."),
        ("r2_Nmethylcarbamoylmethyl", "CC(=O)NC", "Matched secondary amide tests the primary-amide donor/lattice tradeoff without changing the buried binding anchor."),
        ("r2_Nhydroxypropyl", "CCCO", "Move the alcohol one carbon farther into solvent after receptor-state sensitivity; extra flexibility and oxidative clearance are explicit costs.")]:
        products = Chem.ReplaceSubstructs(parent, methyl, Chem.MolFromSmiles(fragment), replaceAll=True)
        if len(products) != 1:
            raise ValueError("A single second-round attachment product is required")
        panel.append(run.call("chemistry.characterize_design", {"id": identifier, "substitution": fragment},
            lambda m=products[0], i=identifier, w=why: characterize(m, i, w)))
    monofluoro = Chem.RWMol(Chem.MolFromSmiles(first["r1_Nhydroxyethyl"]["smiles"]))
    fluorines = [a.GetIdx() for a in monofluoro.GetAtoms() if a.GetAtomicNum() == 9]
    if len(fluorines) != 2 or monofluoro.GetAtomWithIdx(fluorines[0]).GetNeighbors()[0].GetIdx() != monofluoro.GetAtomWithIdx(fluorines[1]).GetNeighbors()[0].GetIdx():
        raise ValueError("Expected a single gem-difluoropiperidine group")
    monofluoro.RemoveAtom(fluorines[0])
    panel.append(run.call("chemistry.characterize_design", {"id": "r2_Nhydroxyethyl_monoF"}, lambda:
        characterize(monofluoro.GetMol(), "r2_Nhydroxyethyl_monoF",
            "One fluorine-to-hydrogen change probes lipophilic pocket volume and aqueous behavior; reduced potency and altered conformation are expected failure modes.")))
    secondary = Chem.ReplaceSubstructs(parent, methyl, Chem.MolFromSmiles("CCNC"), replaceAll=True)[0]
    neutral = characterize(secondary, "r2_Nmethylaminoethyl_neutral", "Neutral parent of an explicit protonated secondary-amine probe.")
    run.write("candidates/round2-neutral-amine-parent.json", [neutral])
    for source, identifier in [(neutral, "r2_Nmethylaminoethyl_Hplus"),
                               (first["r1_Ndimethylaminoethyl"], "r2_Ndimethylaminoethyl_Hplus")]:
        enumerated = states(run, source["id"], source["smiles"])
        charged = Chem.MolFromSmiles(source["smiles"])
        matches = charged.GetSubstructMatches(Chem.MolFromSmarts("[N;X3;+0;!R;!$(N-C=O)]"))
        if len(matches) != 1:
            raise ValueError("A unique acyclic non-amide amine is required")
        atom = charged.GetAtomWithIdx(matches[0][0])
        atom.SetNumExplicitHs(atom.GetTotalNumHs() + 1)
        atom.SetNoImplicit(True)
        atom.SetFormalCharge(1)
        Chem.SanitizeMol(charged)
        key = Chem.MolToInchiKey(charged)
        selected_smiles = Chem.MolToSmiles(charged)
        supported = [r for r in enumerated if r["inchikey"] == key
                     and r["canonical_isomeric_smiles"] == selected_smiles]
        if len(supported) != 1:
            raise ValueError("Selected protonated graph is absent or duplicated in pH6.8-7.8 enumeration")
        record = run.call("chemistry.characterize_explicit_protomer", {"id": identifier, "source": source["id"]}, lambda:
            characterize(charged, identifier, "Explicit +1 amine form checks receptor-state and charge sensitivity; population, free exposure, cartilage partition and retention require measurement."))
        record["state_lineage"] = {"neutral_parent": source, "selected_microstate": supported[0],
            "abundance": "not_measured", "pka": "not_measured", "prediction_scope": "Dimorphite range inclusion does not establish a dominant population or a salt formulation."}
        record["state_lineage"]["excluded_states"] = [{"state": r,
            "reason": "Contains a protonated amide nitrogen, implausible as a near-neutral-pH dominant state. Standard InChIKey also merges the two +1 protonation-site isomers, so selection requires exact canonical SMILES."}
            for r in enumerated if Chem.MolFromSmiles(r["canonical_isomeric_smiles"]).HasSubstructMatch(
                Chem.MolFromSmarts("[C](=[O])-[N+;H1,H2]"))]
        panel.append(record)
    if len(panel) != 6 or len({r["inchikey"] for r in panel}) != 6:
        raise ValueError("Second-round six-form budget or exact identity uniqueness failed")
    run.stage = "17"
    run.write("candidates/round2-panel.json", panel)
    picture = Draw.MolsToGridImage([Chem.MolFromSmiles(r["smiles"]) for r in panel],
        molsPerRow=3, subImgSize=(560, 390), legends=[r["id"] for r in panel])
    picture.save(str(contained(run, "candidates/round2-identity-grid.png")))
    print(json.dumps([{"id": r["id"], "inchikey": r["inchikey"], **r["properties"]} for r in panel]), flush=True)


def shortlist(run):
    run.stage = "18"
    geometry = run.read("geometry/top1-summary.json")
    if len(geometry) != 90:
        raise ValueError("Confirmation selection requires the completed 90-result initial set")
    all_rows = {r["id"]: r for panel in ["calibration", "round1", "round2"]
                for r in run.read(f"candidates/{panel}-panel.json")}
    identifiers = ["compound1", "r1_Nhydroxyethyl", "r2_Nmethylcarbamoylmethyl",
                   "r2_Nhydroxypropyl", "r2_Ndimethylaminoethyl_Hplus"]
    panel = [all_rows[i] for i in identifiers]
    run.write("candidates/confirmation-panel.json", panel)
    routes = [all_rows[i] for i in identifiers[:-1]] + [all_rows["r1_Ndimethylaminoethyl"]]
    run.write("candidates/synthesis-panel.json", routes)
    run.write("decisions/round2-review-and-confirmation.json", {"recorded_at": timestamp(),
        "decision_owner": "FROGENT scientific judgment based on completed initial docking, identity checks and property outputs",
        "design_priority_provisional": [
            {"rank": 1, "id": "r1_Nhydroxyethyl", "benefit": "Small neutral polar change with all three sub-0.7A 9PFL cores; tests aqueous compatibility without introducing a strongly basic group.",
             "tradeoff": "Predicted solubility difference from parent is below provider MAE; 9PFM poses shift and cellular entry is unknown."},
            {"rank": 2, "id": "r2_Nmethylcarbamoylmethyl", "benefit": "Short neutral amide alternative with two of three 9PFM cores below 1A and all 9PFL cores below 0.75A.",
             "tradeoff": "TPSA101 and added amide can impair cell entry or increase lattice energy; predicted logS gain is only 0.205."},
            {"rank": 3, "id": "r2_Nhydroxypropyl", "benefit": "Matched alcohol-length probe predicts logS -2.867 versus parent -3.623 and preserves all three primary core poses.",
             "tradeoff": "Extra rotor, unverified alcohol metabolism and an invalid negative predicted hepatocyte clearance; 9PFM sensitivity remains."},
            {"rank": 4, "id": "r2_Ndimethylaminoethyl_Hplus", "benefit": "Explicit +1 comparator tests charge-sensitive poses and measured matrix/free-drug partition against the neutral parent.",
             "tradeoff": "Charge changes model outputs without establishing solubility or retention; both predicted clearance outputs are physically invalid and excluded."}],
        "reference": "Published compound1 remains the known-potency chemical baseline. None of the designs has measured activity or established superiority.",
        "confirmation": {"structures": ["9PFL", "9PFM"], "seeds": [20261222, 20261223, 20261224], "exhaustiveness": 32,
            "purpose": "Check search stability and use parent cross-docking to interpret receptor-state shifts; do not turn Vina into a potency discriminator."},
        "synthesis_charge_policy": "Synthesize the exact neutral dimethylaminoethyl connectivity, then characterize protonation and any chosen salt. The +1 docking form is not an invented synthesis product.",
        "deprioritized": {"r1_NH": "Poorer predicted solubility despite lower cLogP.",
            "r1_Ndifluoroethyl": "Poorer predicted solubility without a verified compensating benefit.",
            "r1_Nethyl": "No aqueous-delivery advantage; retained as a first-round control.",
            "r1_Nmethoxyethyl": "Small modeled aqueous gain and larger flexible side chain.",
            "r2_Ncarbamoylmethyl": "TPSA115 with no clear modeled solubility gain; retain only as primary-amide comparator.",
            "r2_Nhydroxyethyl_monoF": "Almost identical modeled logS to difluoro analogue; buried-group perturbation adds an unverified activity cost.",
            "r2_Nmethylaminoethyl_Hplus": "No verified advantage over the matched tertiary-amine pair; exposed donor and charge remain assay questions."}})
    print(json.dumps({"confirmation_forms": identifiers, "synthesis_targets": [r["id"] for r in routes]}), flush=True)


def dock(run, pdb_id, row, seed, exhaustiveness=16):
    output = f"docking/{pdb_id}/{row['id']}/seed-{seed}-exh-{exhaustiveness}.json"
    if (run.directory / output).exists():
        return run.read(output)
    import meeko
    from agent.docking.docking_conformer import RDKitConformerBuilder
    from agent.docking.docking_types import DockingConfig, DockingInput
    from agent.docking.dynamic_vina import DynamicVinaConfig, DynamicVinaInputPreparer
    from agent.docking.dynamic_receptor import ReceptorComponentPolicy
    from agent.docking.rigid_cofactor import RigidCofactorIdentity, RigidCofactorSpec, RigidCofactorInputPreparer
    from agent.docking.vina_plip_adapters import VinaDockingAdapter
    from agent.molecular.molecular_binding import MolecularInputBinding

    data, target, pocket = load_binding(run, pdb_id)
    molecule = Chem.MolFromSmiles(row["smiles"])
    if Chem.MolToInchiKey(molecule) != row["inchikey"]:
        raise ValueError("Docking input identity differs from selected molecule")
    config = DockingConfig(pose_count=9, score_name="vina_affinity_kcal_per_mol", cpu=4,
                           seed=seed, exhaustiveness=exhaustiveness, energy_range=10.)
    binaries = ROOT / "runtime/long_horizon/brd4-bd1-20261214/venv/bin"
    dynamic = DynamicVinaConfig(ROOT / "runtime/tools/vina/1.2.7/vina", binaries / "mk_prepare_ligand.py",
        binaries / "mk_prepare_receptor.py", run.directory / "vina", "1.2.7", meeko.__version__, config,
        ReceptorComponentPolicy(removable_components=tuple(data["removable_components"])))
    runner = RecordedRunner(run)
    base = DynamicVinaInputPreparer(ROOT, dynamic, runner=runner,
        conformer=RDKitConformerBuilder(seed=seed, max_iterations=2000))
    names = tuple(row["atom_id"] for row in category_rows(gemmi.cif.read(
        str(run.directory / "structures/ccd/NAD.cif")).sole_block(), "_chem_comp_atom.")
        if row["type_symbol"] not in {"H", "D"})
    identity = RigidCofactorIdentity("NAD", data["cofactor_smiles"], data["cofactor_inchikey"],
                                    data["cofactor_formal_charge"], names)
    cofactor = RigidCofactorSpec(ArtifactRef(f"{pdb_id}-NAD-native", "NAD-native.sdf", "chemical/x-mdl-sdfile",
        data["cofactor_sdf"]), identity, data["cofactor_identity"], target.structure_artifact)
    preparer = RigidCofactorInputPreparer(base, (cofactor,))
    adapter = VinaDockingAdapter(ROOT, dynamic.vina_executable, preparer, version="1.2.7", runner=runner)
    value = DockingInput(MolecularInputBinding("full", Chem.MolToSmiles(molecule), row["inchikey"], True),
                         target, pocket, config, "autodock-vina", "1.2.7")
    batch = run.call("docking.workflow_with_native_cofactor", {"compound": row["id"], "pdb": pdb_id,
        "seed": seed, "exhaustiveness": exhaustiveness}, lambda: adapter.dock(value), category="workflow")
    result = {"compound_id": row["id"], "seed": seed, "exhaustiveness": exhaustiveness,
              "batch": dataclasses.asdict(batch), "input": dataclasses.asdict(value)}
    run.write(output, result)
    print(json.dumps({"compound": row["id"], "pdb": pdb_id, "seed": seed,
                      "best_score": batch.poses[0].score}), flush=True)
    return result


def redock(run, pdb_id, result):
    data = run.read(f"structures/{pdb_id}/binding.json")
    native = Chem.SDMolSupplier(data["native_sdf"], removeHs=True)[0]
    measurements = []
    for pose in result["batch"]["poses"]:
        molecule = pose_molecule(pose)
        if Chem.MolToInchiKey(molecule) != data["inchikey"]:
            raise ValueError("Redocked molecule identity mismatch")
        measurements.append({"rank": pose["rank"], "score": pose["score"],
                             "heavy_atom_rmsd_angstrom": rdMolAlign.CalcRMS(molecule, native)})
    return {"pdb": pdb_id, "id": result["compound_id"], "seed": result["seed"], "poses": measurements,
        "method": "Symmetry-aware heavy-atom CalcRMS in the deposited receptor frame, no ligand fitting.",
        "top1_pass_2A": measurements[0]["heavy_atom_rmsd_angstrom"] <= 2.,
        "any_pass_2A": any(r["heavy_atom_rmsd_angstrom"] <= 2. for r in measurements)}


def calibration(run):
    run.stage = "13"
    panel = {r["id"]: r for r in run.read("candidates/calibration-panel.json")}
    measurements = []
    seeds = run.read("protocol.json")["budgets"]["docking_seeds_initial"]
    for pdb, identifier in [("9PFL", "compound1"), ("9PFM", "SW209415")]:
        for seed in seeds:
            result = dock(run, pdb, panel[identifier], seed)
            measured = run.call("docking.redocking_rmsd", {"pdb": pdb, "seed": seed}, lambda: redock(run, pdb, result))
            measurements.append(measured)
            run.write("calibration/redocking.json", measurements)
    for identifier in ["Dodda12", "Dodda13", "SW222746", "ML148"]:
        for seed in seeds:
            dock(run, "9PFL", panel[identifier], seed)
    rows = []
    for identifier in ["compound1", "Dodda12", "Dodda13", "SW222746", "ML148"]:
        scores = [run.read(f"docking/9PFL/{identifier}/seed-{seed}-exh-16.json")["batch"]["poses"][0]["score"] for seed in seeds]
        rows.append({"id": identifier, "scores": scores, "mean": float(np.mean(scores)), "sd": float(np.std(scores, ddof=1))})
    strong = next(r for r in rows if r["id"] == "Dodda12")
    weak = next(r for r in rows if r["id"] == "Dodda13")
    run.write("calibration/score-discrimination.json", {"rows": rows,
        "matched_pair_expected_order_recovered": strong["mean"] < weak["mean"],
        "interpretation": "A single matched pair is an ordinal check, not a calibrated potency discriminator. Vina scores are restricted to pose plausibility and never converted into measured affinity, efficacy or regenerative benefit.",
        "redocking_all_top1_pass_2A": all(r["top1_pass_2A"] for r in measurements)})


def screen(run, panel_path, stage, structures=("9PFL", "9PFM"), confirmation=False):
    run.stage = stage
    protocol = run.read("protocol.json")["budgets"]
    seeds = protocol["docking_seeds_confirmation" if confirmation else "docking_seeds_initial"]
    exhaustiveness = protocol["confirmation_exhaustiveness" if confirmation else "initial_exhaustiveness"]
    for row in run.read(panel_path):
        for pdb in structures:
            for seed in seeds:
                dock(run, pdb, row, seed, exhaustiveness)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["structures", "inventory", "round1", "round2", "shortlist", "calibrate", "screen-r1", "screen-r2", "confirm"])
    args = parser.parse_args()
    os.environ["TMPDIR"] = str(CASE / "tmp")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    run = CaseRun(CASE)
    {"structures": structures, "inventory": inventory, "round1": round1, "round2": round2, "shortlist": shortlist, "calibrate": calibration,
     "screen-r1": lambda r: screen(r, "candidates/round1-panel.json", "15"),
     "screen-r2": lambda r: screen(r, "candidates/round2-panel.json", "17"),
     "confirm": lambda r: screen(r, "candidates/confirmation-panel.json", "18", confirmation=True)}[args.action](run)


if __name__ == "__main__":
    main()
