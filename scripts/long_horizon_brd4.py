from __future__ import annotations

import argparse
import ast
import csv
import dataclasses
import io
import json
import os
import sys
import time
from math import dist
from pathlib import Path

import gemmi
import meeko
import numpy as np
from rdkit import Chem
from rdkit.Chem import AllChem, rdMolAlign
from rdkit.Chem.FilterCatalog import FilterCatalog, FilterCatalogParams
from rdkit.Contrib.SA_Score import sascorer

from run_long_horizon_case import CaseRun, ROOT, timestamp
from agent.core.contracts import ArtifactRef
from agent.docking.docking_conformer import RDKitConformerBuilder
from agent.docking.docking_local import CommandResult
from agent.docking.docking_types import DockingConfig, DockingInput, DockingPose, PocketRequest, VerifiedTargetIdentity
from agent.docking.docking_microstates import DimorphiteConfig, DimorphiteMicrostateProvider
from agent.docking.docking_state_types import LigandStateSettings
from agent.docking.dynamic_plip import DynamicPLIPConfig, DynamicPLIPInputPreparer
from agent.docking.dynamic_receptor import ReceptorComponentPolicy
from agent.docking.dynamic_vina import DynamicVinaConfig, DynamicVinaInputPreparer
from agent.docking.rcsb_pocket import RCSBPocketProvider
from agent.docking.vina_plip_adapters import VinaDockingAdapter, _plip_interactions
from agent.molecular.molecular_binding import MolecularInputBinding
from agent.molecular.physchem import describe_smiles, rank_similarity
from trioworkspace_mcp import build_server


STRUCTURES = {
    "6SWN": {"ligand": "LWB", "compound": "GSK778", "domain": "BRD4_BD1", "uniprot": "O60885", "span": [44, 168]},
    "6SWP": {"ligand": "LW5", "compound": "GSK046", "domain": "BRD2_BD2", "uniprot": "P25440", "span": [344, 455]},
    "6SWQ": {"ligand": "LW5", "compound": "GSK046", "domain": "BRD4_BD1", "uniprot": "O60885", "span": [44, 168]},
    "6SWO": {"ligand": "LWB", "compound": "GSK778", "domain": "BRD2_BD2", "uniprot": "P25440", "span": [344, 455]},
}


def contained(run: CaseRun, name: str) -> Path:
    path = (run.directory / name).resolve()
    path.relative_to(run.directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def category_rows(block, category: str):
    values = block.get_mmcif_category(category)
    return [dict(zip(values, row)) for row in zip(*values.values())]


def download(run: CaseRun, pdb_id: str) -> None:
    run.stage = "04"
    destination = contained(run, f"pdbj-{pdb_id.lower()}.cif.gz")
    if destination.is_file() and destination.stat().st_size:
        block = gemmi.cif.read(str(destination)).sole_block()
        if block.find_value("_entry.id") != pdb_id:
            raise ValueError("Downloaded structure identifier mismatch")
        return
    url = f"https://files.pdbj.org/pub/pdb/data/structures/divided/mmCIF/{pdb_id[1:3].lower()}/{pdb_id.lower()}.cif.gz"
    run.command("wwpdb.download", ["curl", "--noproxy", "*", "--fail", "--silent", "--show-error",
                                   "--max-time", "45", url, "--output", str(destination)])
    block = gemmi.cif.read(str(destination)).sole_block()
    if block.find_value("_entry.id") != pdb_id:
        raise ValueError("Downloaded structure identifier mismatch")


def native_ligand(block, residue):
    atoms = {atom.name: atom for atom in residue if atom.element.atomic_number > 1}
    molecule = Chem.RWMol()
    indexes = {}
    for row in category_rows(block, "_chem_comp_atom."):
        if row["comp_id"] == residue.name and row["type_symbol"] not in {"H", "D"}:
            atom = Chem.Atom(row["type_symbol"])
            atom.SetProp("pdb_atom_name", row["atom_id"])
            indexes[row["atom_id"]] = molecule.AddAtom(atom)
    if set(indexes) != set(atoms):
        raise ValueError("Experimental ligand has missing or unexpected heavy atoms")
    orders = {"SING": Chem.BondType.SINGLE, "DOUB": Chem.BondType.DOUBLE,
              "TRIP": Chem.BondType.TRIPLE, "AROM": Chem.BondType.AROMATIC}
    for row in category_rows(block, "_chem_comp_bond."):
        if row["comp_id"] == residue.name and row["atom_id_1"] in indexes and row["atom_id_2"] in indexes:
            molecule.AddBond(indexes[row["atom_id_1"]], indexes[row["atom_id_2"]], orders[row["value_order"].upper()])
    molecule = molecule.GetMol()
    Chem.SanitizeMol(molecule)
    conformer = Chem.Conformer(molecule.GetNumAtoms())
    for name, index in indexes.items():
        position = atoms[name].pos
        conformer.SetAtomPosition(index, (position.x, position.y, position.z))
    molecule.AddConformer(conformer)
    Chem.AssignStereochemistryFrom3D(molecule)
    expected_stereo = {row["atom_id"]: row["pdbx_stereo_config"]
                      for row in category_rows(block, "_chem_comp_atom.")
                      if row["comp_id"] == residue.name and row["pdbx_stereo_config"] in {"R", "S"}}
    for name, configuration in expected_stereo.items():
        atom = molecule.GetAtomWithIdx(indexes[name])
        if not atom.HasProp("_CIPCode") or atom.GetProp("_CIPCode") != configuration:
            raise ValueError(f"Native ligand stereochemistry mismatch at {name}")
    return molecule


def prepare_structure(run: CaseRun, pdb_id: str):
    output = f"structures/{pdb_id}/binding.json"
    if (run.directory / output).exists():
        return run.read(output)
    run.stage = "04"
    specification = STRUCTURES[pdb_id]
    source = contained(run, f"pdbj-{pdb_id.lower()}.cif.gz")
    block = gemmi.cif.read(str(source)).sole_block()
    if block.find_value("_entry.id") != pdb_id:
        raise ValueError("Structure entry identity mismatch")
    mappings = category_rows(block, "_struct_ref_seq.")
    if not any(row["pdbx_db_accession"] == specification["uniprot"]
               and [int(row["db_align_beg"]), int(row["db_align_end"])] == specification["span"]
               for row in mappings):
        raise ValueError("Structure protein/domain mapping mismatch")
    structure = gemmi.make_structure_from_block(block)
    if len(structure) != 1 or len(structure[0]) != 1:
        raise ValueError("This case requires one unambiguous experimental chain")
    original_chain = structure[0][0].name
    atom_count_before = structure[0].count_atom_sites()
    structure.remove_alternative_conformations()
    alt_removed = atom_count_before - structure[0].count_atom_sites()
    ligands = [residue for residue in structure[0][0] if residue.name == specification["ligand"]]
    if len(ligands) != 1:
        raise ValueError("Ambiguous reference ligand")
    native = native_ligand(block, ligands[0])
    smiles, inchikey = Chem.MolToSmiles(native), Chem.MolToInchiKey(native)
    if pdb_id == "6SWN" and inchikey != "ZORLJXWXFABTPZ-CTNGQTDRSA-N":
        raise ValueError("GSK778 identity differs from the official ligand record")
    native_path = contained(run, f"structures/{pdb_id}/native.sdf")
    with Chem.SDWriter(str(native_path)) as writer:
        native.SetProp("_Name", specification["compound"])
        writer.write(native)
    structure.remove_hydrogens()
    structure[0][0].name = "A"
    pdb_path = contained(run, f"structures/{pdb_id}/{pdb_id}-chain-A.pdb")
    structure.write_pdb(str(pdb_path))
    reference = f"{specification['ligand']}:A:{ligands[0].seqid}"
    removables = tuple(f"{residue.name}:A:{residue.seqid}" for residue in structure[0][0]
                       if residue.het_flag == "H" and residue.name not in {specification["ligand"], "HOH", "WAT"})
    target = VerifiedTargetIdentity("pdb", pdb_id, ("A",),
        ArtifactRef(f"{pdb_id}-gemmi-mapped", pdb_path.name, "chemical/x-pdb", str(pdb_path)),
        "rcsb-pdb", "wwpdb-mmcif-gemmi-0.7.5", pdb_id,
        f"https://www.rcsb.org/structure/{pdb_id}",
        f"https://files.pdbj.org/pub/pdb/data/structures/divided/mmCIF/{pdb_id[1:3].lower()}/{pdb_id.lower()}.cif.gz")
    pocket = run.call("pocket.resolve", {"structure": pdb_id, "reference_ligand": reference}, lambda:
        RCSBPocketProvider(ROOT, run.directory / "pockets", margin=6.0).resolve(target,
            PocketRequest(f"{pdb_id}-site", "A", "pdb_auth", "reference_ligand", reference_ligand=reference)))
    result = {"specification": specification, "target": dataclasses.asdict(target),
              "pocket": dataclasses.asdict(pocket), "reference_ligand": reference,
              "smiles": smiles, "inchikey": inchikey, "native_sdf": str(native_path),
              "source": str(source), "chain_mapping": {original_chain: "A"},
              "alternate_conformation_policy": "Gemmi first conformer, clear altloc; no coordinate optimization",
              "removed_alternate_atoms": alt_removed, "removable_components": removables,
              "protein_domain_mappings": mappings, "resolution_angstrom": block.find_value("_refine.ls_d_res_high"),
              "title": block.find_value("_struct.title"), "prepared_at": timestamp()}
    run.write(output, result)
    return result


def load_binding(run, pdb_id):
    from agent.docking.pocket_geometry import PocketGeometry
    from agent.docking.docking_types import PocketBinding
    data = run.read(f"structures/{pdb_id}/binding.json")
    target_data = dict(data["target"])
    target_data["structure_artifact"] = ArtifactRef(**target_data["structure_artifact"])
    target_data["chains"] = tuple(target_data["chains"])
    pocket_data = dict(data["pocket"])
    pocket_data["artifact"] = ArtifactRef(**pocket_data["artifact"])
    pocket_data["box"] = PocketGeometry(**{**pocket_data["box"], "center": tuple(pocket_data["box"]["center"]),
                                          "size": tuple(pocket_data["box"]["size"])})
    pocket_data["residues"] = tuple(pocket_data["residues"])
    return data, VerifiedTargetIdentity(**target_data), PocketBinding(**pocket_data)


class RecordedRunner:
    def __init__(self, run):
        self.case = run

    def run(self, argv, cwd):
        output = self.case.command(Path(argv[0]).name, list(argv))
        return CommandResult(0, output, "")


def dock(run, pdb_id, compound_id, smiles, seed, exhaustiveness=16):
    output = f"docking/{pdb_id}/{compound_id}/seed-{seed}-exh-{exhaustiveness}.json"
    if (run.directory / output).exists():
        return run.read(output)
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        raise ValueError(f"Invalid molecule {compound_id}")
    canonical, inchikey = Chem.MolToSmiles(molecule), Chem.MolToInchiKey(molecule)
    binding = MolecularInputBinding("full", canonical, inchikey, True)
    data, target, pocket = load_binding(run, pdb_id)
    config = DockingConfig(pose_count=9, score_name="vina_affinity_kcal_per_mol", cpu=4,
                           seed=seed, exhaustiveness=exhaustiveness, energy_range=10.0)
    tools = run.directory / "venv/bin"
    dynamic = DynamicVinaConfig(ROOT / "runtime/tools/vina/1.2.7/vina", tools / "mk_prepare_ligand.py",
        tools / "mk_prepare_receptor.py", run.directory / "vina", "1.2.7", meeko.__version__, config,
        ReceptorComponentPolicy(removable_components=tuple(data["removable_components"])))
    runner = RecordedRunner(run)
    preparer = DynamicVinaInputPreparer(ROOT, dynamic, runner=runner,
        conformer=RDKitConformerBuilder(seed=seed, max_iterations=2000))
    adapter = VinaDockingAdapter(ROOT, dynamic.vina_executable, preparer, version="1.2.7", runner=runner)
    value = DockingInput(binding, target, pocket, config, "autodock-vina", "1.2.7")
    batch = run.call("docking.workflow", {"compound": compound_id, "structure": pdb_id,
                     "seed": seed, "exhaustiveness": exhaustiveness}, lambda: adapter.dock(value), category="workflow")
    result = {"compound_id": compound_id, "seed": seed, "exhaustiveness": exhaustiveness,
              "batch": dataclasses.asdict(batch), "input": dataclasses.asdict(value)}
    run.write(output, result)
    print(json.dumps({"compound": compound_id, "structure": pdb_id, "seed": seed,
                      "best_score": batch.poses[0].score}), flush=True)
    return result


def pose_molecule(pose):
    pdbqt = meeko.PDBQTMolecule.from_file(pose["artifact"]["uri"], skip_typing=True)
    molecules = meeko.RDKitMolCreate.from_pdbqt_mol(pdbqt)
    if len(molecules) != 1 or molecules[0] is None:
        raise ValueError("Docked pose cannot be restored with exact ligand connectivity")
    return Chem.RemoveHs(molecules[0])


def redock_rmsd(run, pdb_id, result):
    data = run.read(f"structures/{pdb_id}/binding.json")
    native = Chem.SDMolSupplier(data["native_sdf"], removeHs=True)[0]
    measurements = []
    for pose in result["batch"]["poses"]:
        molecule = pose_molecule(pose)
        if Chem.MolToInchiKey(molecule) != Chem.MolToInchiKey(native):
            raise ValueError("Recovered docking pose identity differs from reference")
        rmsd = rdMolAlign.CalcRMS(molecule, native)
        measurements.append({"rank": pose["rank"], "score": pose["score"], "heavy_atom_rmsd_angstrom": rmsd})
    return {"structure": pdb_id, "compound": data["specification"]["compound"], "seed": result["seed"],
            "method": "RDKit symmetry-aware CalcRMS in the receptor frame; no pose alignment", "poses": measurements,
            "top1_pass_2A": measurements[0]["heavy_atom_rmsd_angstrom"] <= 2.0,
            "any_pass_2A": any(row["heavy_atom_rmsd_angstrom"] <= 2.0 for row in measurements)}


def interaction_analysis(run, result, rank=1):
    compound_id, pdb_id = result["compound_id"], result["batch"]["target_identifier"]
    output = f"interactions/{pdb_id}/{compound_id}/seed-{result['seed']}-exh-{result['exhaustiveness']}-rank-{rank}-with-hydrogens.json"
    if (run.directory / output).exists():
        return run.read(output)
    data, target, pocket = load_binding(run, pdb_id)
    source = result["input"]
    value = DockingInput(MolecularInputBinding(**source["molecule"]), target, pocket,
                         DockingConfig(**source["config"]), "autodock-vina", "1.2.7")
    selected = result["batch"]["poses"][rank - 1]
    pose = DockingPose(selected["pose_id"], selected["rank"], selected["score"], ArtifactRef(**selected["artifact"]))
    executable = Path("/Users/dongxu/miniconda3/envs/plip/bin/plip")
    configuration = DynamicPLIPConfig(executable, run.directory / "plip", "3.0.0",
        component_policy=ReceptorComponentPolicy(removable_components=tuple(data["removable_components"])))
    prepared = run.call("pose.assemble_verified_complex", {"compound": compound_id, "pdb": pdb_id, "rank": rank},
        lambda: DynamicPLIPInputPreparer(ROOT, configuration).prepare(value, pose), category="workflow")
    run.command("plip", [str(executable), "-f", prepared.complex_artifact.uri, "-x", "-o",
                         str(prepared.output_directory), "--maxthreads", "1"])
    reports = list(prepared.output_directory.glob("*.xml"))
    if len(reports) != 1:
        raise ValueError("PLIP did not produce exactly one XML report")
    interactions = run.call("plip.extract_interactions", {"report": str(reports[0]), "ligand": "LIG:Z:1"},
        lambda: _plip_interactions(ROOT, reports[0], "LIG:Z:1"))
    anchor = "ASN140" if data["specification"]["domain"] == "BRD4_BD1" else "ASN429"
    result_data = {"compound_id": compound_id, "structure": pdb_id, "seed": result["seed"], "pose_rank": rank,
                   "interactions": [dataclasses.asdict(item) for item in interactions],
                   "anchor_residue": anchor,
                   "anchor_hbond": any(item.protein_residue == anchor and item.interaction_type == "hydrogen_bond"
                                        for item in interactions),
                   "complex_preparation": dataclasses.asdict(prepared), "report": str(reports[0])}
    run.write(output, result_data)
    print(json.dumps({"compound": compound_id, "structure": pdb_id, "seed": result["seed"],
                      "anchor_hbond": result_data["anchor_hbond"], "interaction_count": len(interactions)}), flush=True)
    return result_data


def states(run, compound_id, smiles):
    output = f"microstates/{compound_id}.json"
    if (run.directory / output).exists():
        return run.read(output)
    molecule = Chem.MolFromSmiles(smiles)
    binding = MolecularInputBinding("full", Chem.MolToSmiles(molecule), Chem.MolToInchiKey(molecule), True)
    configuration = DimorphiteConfig(ROOT / "runtime/tools/dimorphite-dl/2.0.2/venv/bin/dimorphite_dl",
        run.directory / "microstate-runs", "2.0.2", LigandStateSettings(6.8, 7.8, 1.0, 8, 4))
    provider = DimorphiteMicrostateProvider(ROOT, configuration, runner=RecordedRunner(run))
    result = run.call("ligand.enumerate_microstates", {"compound": compound_id, "pH": [6.8, 7.8]},
                      lambda: provider.enumerate(binding), category="workflow")
    run.write(output, result)
    return [dataclasses.asdict(item) for item in result]


def characterize(run, compound_id, smiles, source):
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or len(Chem.GetMolFrags(molecule)) != 1:
        raise ValueError(f"Invalid or disconnected candidate {compound_id}")
    properties = run.call("chemistry.describe", {"compound": compound_id, "smiles": smiles},
                          lambda: describe_smiles(smiles))
    parameters = FilterCatalogParams()
    parameters.AddCatalog(FilterCatalogParams.FilterCatalogs.PAINS)
    parameters.AddCatalog(FilterCatalogParams.FilterCatalogs.BRENK)
    catalog = FilterCatalog(parameters)
    alerts = run.call("chemistry.structural_alerts", {"compound": compound_id, "catalogs": ["PAINS", "BRENK"]},
                     lambda: [entry.GetDescription() for entry in catalog.GetMatches(molecule)])
    parent = run.read("structures/6SWN/binding.json")["smiles"]
    similarity = rank_similarity(parent, (smiles,))[0].tanimoto
    centers = Chem.FindMolChiralCenters(molecule, includeUnassigned=True, useLegacyImplementation=False)
    return {"id": compound_id, "smiles": Chem.MolToSmiles(molecule), "inchikey": Chem.MolToInchiKey(molecule),
            "source": source, "properties": dataclasses.asdict(properties), "structural_alerts": alerts,
            "chiral_centers": centers, "unassigned_stereocenters": sum(label == "?" for _, label in centers),
            "similarity_to_GSK778": similarity, "formal_charge": Chem.GetFormalCharge(molecule),
            "heavy_atoms": molecule.GetNumHeavyAtoms(),
            "synthetic_accessibility_score": run.call("chemistry.synthetic_accessibility", {"compound": compound_id},
                                                      lambda: float(sascorer.calculateScore(molecule))),
            "descriptor_interpretation": "Calculated descriptors and alert matches; permeability, solubility, metabolic clearance, hERG and cellular efficacy not measured."}


def pocket_environment(run):
    run.stage = "05"
    reports = []
    for pdb_id in STRUCTURES:
        data = run.read(f"structures/{pdb_id}/binding.json")
        structure = gemmi.read_structure(data["target"]["structure_artifact"]["uri"])
        chain = structure[0][0]
        ligand = [residue for residue in chain if residue.name == data["specification"]["ligand"]][0]
        ligand_atoms = [atom for atom in ligand if atom.element.atomic_number > 1]
        contacts = []
        waters = []
        for residue in chain:
            if residue.name == ligand.name:
                continue
            atoms = [atom for atom in residue if atom.element.atomic_number > 1]
            minimum = min(atom.pos.dist(other.pos) for atom in atoms for other in ligand_atoms)
            if residue.het_flag == "A" and minimum <= 5.0:
                contacts.append({"residue": residue.name + str(residue.seqid), "minimum_distance_angstrom": minimum})
            if residue.name == "HOH" and minimum <= 3.5:
                nearby_polar = [{"residue": other.name + str(other.seqid), "atom": atom.name,
                                  "distance_angstrom": atom.pos.dist(atoms[0].pos)}
                                 for other in chain if other.het_flag == "A" for atom in other
                                 if atom.element.name in {"N", "O"} and atom.pos.dist(atoms[0].pos) <= 3.5]
                waters.append({"water": str(residue.seqid), "ligand_distance_angstrom": minimum,
                               "nearby_protein_polar_atoms": nearby_polar})
        reports.append({"pdb": pdb_id, "domain": data["specification"]["domain"], "contacts_5A": contacts,
                        "waters_3_5A": waters, "docking_water_policy": "Dry receptor; water-mediated selectivity is not modeled by Vina."})
    run.write("structures/pocket-environments.json", reports)
    print(json.dumps([{ "pdb": x["pdb"], "contact_residues": len(x["contacts_5A"]),
                       "ligand_near_waters": len(x["waters_3_5A"])} for x in reports]), flush=True)


def control_analysis(run):
    run.stage = "07"
    compounds = []
    for pdb_id in ("6SWN", "6SWP"):
        data = run.read(f"structures/{pdb_id}/binding.json")
        name = data["specification"]["compound"]
        compounds.append(characterize(run, name, data["smiles"], "Experimental reference from official crystal CCD graph"))
        states(run, name, data["smiles"])
    run.write("references/characterization.json", compounds)
    run.stage = "08"
    for pdb_id, name in (("6SWN", "GSK778"), ("6SWP", "GSK046")):
        result = run.read(f"docking/{pdb_id}/{name}/seed-20261214-exh-16.json")
        interaction_analysis(run, result)


def calibrate_interactions(run):
    run.stage = "08"
    measurements = run.read("calibration/redocking.json")
    rows = []
    for measurement in measurements:
        pdb_id, name, seed = measurement["structure"], measurement["compound"], measurement["seed"]
        result = run.read(f"docking/{pdb_id}/{name}/seed-{seed}-exh-16.json")
        checked = []
        selected = None
        for pose in result["batch"]["poses"]:
            interaction = interaction_analysis(run, result, pose["rank"])
            checked.append({"rank": pose["rank"], "anchor_hbond": interaction["anchor_hbond"]})
            if interaction["anchor_hbond"]:
                selected = pose["rank"]
                break
        native_rmsd = next((item["heavy_atom_rmsd_angstrom"] for item in measurement["poses"]
                            if item["rank"] == selected), None)
        rows.append({"structure": pdb_id, "compound": name, "seed": seed,
                     "policy": "First Vina-ranked pose with a PLIP hydrogen bond to conserved ASN140/ASN429",
                     "checked_poses": checked, "selected_rank": selected,
                     "selected_native_rmsd_angstrom": native_rmsd,
                     "pass_2A": native_rmsd is not None and native_rmsd <= 2.0})
        run.write("calibration/interaction-selection.json", rows)
    run.write("decision-policy.json", {"recorded_at": timestamp(),
        "identity": "One connected molecule with exact canonical isomeric SMILES and InChIKey; unassigned stereocenters require explicit review before final nomination.",
        "binding": "Use first score-ranked pose with conserved Asn hydrogen bond only if this criterion recovers both native references. Otherwise retain sampling/pose uncertainty explicitly and withhold a computational binding pass.",
        "selectivity": "Do not rank numerical domain selectivity from a scorer that fails known probe directionality; retain counter-receptor results as a stress test.",
        "properties": "Prefer lower molecular mass and cLogP while retaining the validated anchor and known selective substituent. PAINS/Brenk matches prompt motif-specific review, not automatic deletion.",
        "ranking": "Prioritize confirmed contact retention and medicinal-chemistry hypothesis over raw score improvement. Experimental potency and selectivity remain unmeasured.",
        "calibration_pass": all(row["pass_2A"] for row in rows)})


def jq1_control(run):
    run.stage = "06"
    source = json.loads((ROOT / "evaluation/long_horizon/jq1-reference.json").read_text())
    molecule = Chem.MolFromSmiles(source["smiles"])
    if Chem.MolToInchiKey(molecule) != source["inchikey"] or Chem.GetFormalCharge(molecule) != source["formal_charge"]:
        raise ValueError("JQ1 CCD reference identity mismatch")
    run.write("references/JQ1-source.json", source)
    run.write("references/JQ1-characterization.json", characterize(run, source["compound"], source["smiles"], source["source"]))
    run.stage = "08"
    for pdb_id in ("6SWN", "6SWP"):
        for seed in run.read("protocol.json")["docking"]["seeds"]:
            result = dock(run, pdb_id, source["compound"], source["smiles"], seed)
            interaction_analysis(run, result)


def jq1_neutral_inputs(run):
    run.stage = "06"
    records = run.read("references/JQ1-PubChem-response.json")["PropertyTable"]["Properties"]
    if len(records) != 1 or records[0]["CID"] != 46907787 or records[0]["Charge"] != 0:
        raise ValueError("Expected the exact neutral JQ1 PubChem record")
    source = records[0]
    positive = Chem.MolFromSmiles(source["SMILES"])
    if Chem.MolToInchiKey(positive) != source["InChIKey"] or source["InChIKey"] != "DNVXATUJJDPFDM-KRWDZBQOSA-N":
        raise ValueError("Neutral (+)-JQ1 stereochemical identity mismatch")
    centers = Chem.FindMolChiralCenters(positive, includeUnassigned=True)
    if len(centers) != 1 or centers[0][1] != "S":
        raise ValueError("Neutral (+)-JQ1 must have one assigned S stereocenter")
    negative = Chem.Mol(positive)
    negative.GetAtomWithIdx(centers[0][0]).InvertChirality()
    Chem.AssignStereochemistry(negative, cleanIt=True, force=True)
    if Chem.FindMolChiralCenters(negative, includeUnassigned=True)[0][1] != "R":
        raise ValueError("The opposite JQ1 enantiomer was not generated correctly")
    panel = []
    for name, molecule in (("JQ1_positive_S_neutral", positive), ("JQ1_negative_R_neutral", negative)):
        row = characterize(run, name, Chem.MolToSmiles(molecule),
            "PubChem CID 46907787 neutral (+)-JQ1; the R control is explicitly derived by inversion of its sole center")
        row["reference_role"] = "Published active (+) enantiomer" if name.startswith("JQ1_positive") else "Published weak/inactive (-) enantiomer; exact graph derived here"
        panel.append(row)
    if panel[0]["inchikey"].split("-")[0] != panel[1]["inchikey"].split("-")[0]:
        raise ValueError("JQ1 enantiomer controls must share the same connectivity")
    run.write("references/JQ1-neutral-panel.json", panel)
    run.write("references/JQ1-neutral-protocol.json", {"recorded_at": timestamp(),
        "reason": "Resolve the formal-charge difference between the earlier CCD auxiliary form and the neutral PubChem (+)-JQ1 reference. Add its opposite enantiomer as a published stereochemical discrimination control.",
        "primary_reference": "https://pmc.ncbi.nlm.nih.gov/articles/PMC3010259/", "pubchem_cid": 46907787,
        "structures": ["6SWN", "6SWP"], "seeds": run.read("protocol.json")["docking"]["seeds"], "exhaustiveness": 16,
        "comparison": "Report paired seed scores and conserved-Asn contacts. Do not convert score differences into potency or claim a native-pose RMSD without an experimental JQ1 pose in the evaluated receptor structure.",
        "scope": "Reference-form correction and a calibration loop; no third candidate-refinement round. The earlier charged CCD measurements remain preserved separately."})
    print(json.dumps([{"id": item["id"], "inchikey": item["inchikey"], "centers": item["chiral_centers"]} for item in panel]), flush=True)


def jq1_neutral_controls(run):
    protocol = run.read("references/JQ1-neutral-protocol.json")
    rows = []
    for candidate in run.read("references/JQ1-neutral-panel.json"):
        for pdb_id in protocol["structures"]:
            for seed in protocol["seeds"]:
                run.stage = "08"
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed, protocol["exhaustiveness"])
                interaction = interaction_analysis(run, result)
                rows.append({"id": candidate["id"], "structure": pdb_id, "seed": seed,
                    "score": result["batch"]["poses"][0]["score"], "anchor_hbond": interaction["anchor_hbond"]})
                run.write("calibration/JQ1-neutral-enantiomers.json", rows)


def analyze_jq1_controls(run):
    run.stage = "08"
    rows = run.read("calibration/JQ1-neutral-enantiomers.json")
    comparisons = []
    for pdb_id in ("6SWN", "6SWP"):
        positive = sorted((row for row in rows if row["structure"] == pdb_id and row["id"] == "JQ1_positive_S_neutral"), key=lambda row: row["seed"])
        negative = sorted((row for row in rows if row["structure"] == pdb_id and row["id"] == "JQ1_negative_R_neutral"), key=lambda row: row["seed"])
        if len(positive) != 3 or [row["seed"] for row in positive] != [row["seed"] for row in negative]:
            raise ValueError("JQ1 control comparison lacks its three matched seed pairs")
        comparisons.append({"structure": pdb_id, "seed_pairs": 3,
            "positive_score_mean": float(np.mean([row["score"] for row in positive])),
            "positive_score_seed_sd": float(np.std([row["score"] for row in positive], ddof=1)),
            "negative_score_mean": float(np.mean([row["score"] for row in negative])),
            "negative_score_seed_sd": float(np.std([row["score"] for row in negative], ddof=1)),
            "positive_minus_negative_scores": [a["score"] - b["score"] for a, b in zip(positive, negative)],
            "positive_Asn_anchor_count": sum(row["anchor_hbond"] for row in positive),
            "negative_Asn_anchor_count": sum(row["anchor_hbond"] for row in negative)})
    run.write("calibration/JQ1-control-decision.json", {"recorded_at": timestamp(), "comparisons": comparisons,
        "decision": "The neutral positive control recovers the conserved-Asn contact in all three BRD2 BD2 searches, while the opposite enantiomer does not. Their score distributions overlap and two BD2 seed pairs favor the weak/inactive enantiomer by score alone. In BRD4 BD1 the expected positive-control Asn contact is absent in all three searches. Retain a receptor- and scaffold-dependent pose limitation and reject score-only potency or selectivity ranking.",
        "uncertainty": "Seed SD measures search variability rather than experimental uncertainty. No JQ1 native-pose RMSD is claimed for these heterologous reference structures."})
    run.write("literature/jq1-control-followup.json", {"recorded_at": timestamp(),
        "main_session_web_invocations": 5, "included_in_scientific_recorder_tool_counts": False,
        "pubchem": "https://pubchem.ncbi.nlm.nih.gov/compound/46907787",
        "primary_reference": "https://pmc.ncbi.nlm.nih.gov/articles/PMC3010259/", "doi": "10.1038/nature09504",
        "coverage": "Complete main body including Methods Summary retrieved with NCBI EFetch and read; supplementary methods and figures were not read.",
        "supported_control": "The primary study establishes the active (+) JQ1 enantiomer, weak/inactive opposite enantiomer in its assays, and the conserved Asn interaction in BRD4 BD1 and BRD2 BD2. These published results are reference evidence, not measurements from this case.",
        "retrieval_recovery": "Live webpage access was unavailable; public PubChem PUG REST and NCBI EFetch returned the exact chemical record and full article. The failed Europe PMC request remains in the event trace."})
    print(json.dumps(comparisons), flush=True)


def prepare(run):
    run.stage = "04"
    for pdb_id in STRUCTURES:
        if not (run.directory / f"pdbj-{pdb_id.lower()}.cif.gz").is_file():
            continue
        result = run.call("structure.verify_and_map", {"pdb_id": pdb_id}, lambda pdb_id=pdb_id: prepare_structure(run, pdb_id))
        print(json.dumps({"structure": pdb_id, "compound": result["specification"]["compound"],
                          "smiles": result["smiles"], "inchikey": result["inchikey"],
                          "center": result["pocket"]["box"]["center"]}), flush=True)
    run.write("protocol-amendment-01.json", {"recorded_at": timestamp(),
        "reason": "Primary-paper BD2 structure is BRD2, not BRD4; multi-letter auth chains require explicit mapped PDB files.",
        "primary_structure": "6SWN", "counter_structure": "6SWP", "counter_target": "BRD2_BD2",
        "interpretation": "Cross-protein BET BD2 stress test; cannot isolate BRD4 BD1-versus-BD2 selectivity.",
        "coordinate_policy": "Retain original official mmCIF; record auth chain AAA to local A mapping; remove alternative conformations explicitly.",
        "reference_identity": "CCD atom/bond graph with crystallographic coordinates and verified absolute stereochemistry."})


def calibrate(run):
    run.stage = "08"
    seeds = run.read("protocol.json")["docking"]["seeds"]
    results = []
    for pdb_id in ("6SWN", "6SWP"):
        native = run.read(f"structures/{pdb_id}/binding.json")
        for seed in seeds:
            result = dock(run, pdb_id, native["specification"]["compound"], native["smiles"], seed)
            measurement = run.call("docking.redocking_rmsd", {"structure": pdb_id, "seed": seed},
                                   lambda: redock_rmsd(run, pdb_id, result))
            results.append(measurement)
            run.write("calibration/redocking.json", results)
    for pdb_id, source_id in (("6SWN", "6SWP"), ("6SWP", "6SWN")):
        native = run.read(f"structures/{source_id}/binding.json")
        for seed in seeds:
            dock(run, pdb_id, native["specification"]["compound"], native["smiles"], seed)


def submit(run):
    run.stage = "10"
    if (run.directory / "trio/submission.json").exists():
        print(json.dumps(run.read("trio/submission.json")), flush=True)
        return
    data = run.read("structures/6SWN/binding.json")
    from agent.docking.dynamic_receptor import select_receptor
    _, target, pocket = load_binding(run, "6SWN")
    molecule = MolecularInputBinding("full", data["smiles"], data["inchikey"], True)
    value = DockingInput(molecule, target, pocket, DockingConfig())
    selected, details, dropped = select_receptor(ROOT, value,
        ReceptorComponentPolicy(removable_components=tuple(data["removable_components"])))
    receptor = contained(run, "trio/BRD4-BD1-receptor.pdb")
    receptor.write_bytes(selected)
    protocol = run.read("protocol.json")
    arguments = {"task_name": "BRD4 BD1 long-horizon pocket generation", "target_name": "BRD4_BD1_6SWN",
                 "receptor_pdb_path": str(receptor), "center": list(pocket.box.center), "size": list(pocket.box.size),
                 **protocol["generation"], "notes": "Prospective case; pocket-conditioned generation; downstream independent multiseed validation. Experimental potency not measured."}
    server = build_server(ROOT)
    result = run.call("trio.submit_mol2", arguments, lambda: server.tools.call("trio_submit_mol2", arguments))
    run.write("trio/submission.json", result)
    run.write("trio/input.json", {"arguments": arguments, "receptor_selection": details, "dropped_records": dropped})
    print(json.dumps(result, ensure_ascii=False), flush=True)


def poll(run):
    run.stage = "10"
    server = build_server(ROOT)
    task_id = run.read("trio/submission.json")["id"]
    result = run.call("trio.get_task", {"task_id": task_id}, lambda:
        server.tools.call("trio_get_task", {"task_id": task_id}), category="queue_poll")
    run.write("trio/latest.json", result)
    if result["status"] == "succeeded":
        for artifact in result["artifacts"]:
            name = f"trio/artifact-{artifact['id']}.json"
            if not (run.directory / name).exists():
                arguments = {"task_id": task_id, "artifact_id": artifact["id"]}
                downloaded = run.call("trio.download_artifact", arguments, lambda arguments=arguments:
                    server.tools.call("trio_download_artifact", arguments))
                run.write(name, downloaded)
    print(json.dumps(result, ensure_ascii=False), flush=True)


def watch(run):
    while True:
        poll(run)
        if run.read("trio/latest.json")["status"] in {"succeeded", "failed", "cancelled"}:
            return
        for _ in range(10):
            time.sleep(30)


def design_inputs(run):
    run.stage = "09"
    hypotheses = run.read("independent/design-hypotheses.json")
    parent = run.read("structures/6SWN/binding.json")
    if hypotheses["parent"]["inchikey"] != parent["inchikey"]:
        raise ValueError("Design worker used a different parent")
    records = [characterize(run, "GSK778", parent["smiles"], "Official 6SWN reference")]
    for candidate in hypotheses["ranked_hypotheses"]:
        row = characterize(run, candidate["id"], candidate["smiles"], "Independent medicinal-chemistry hypothesis worker")
        expected = hypotheses["rdkit_validation"]["candidate_results"][candidate["id"]]["inchikey"]
        if row["inchikey"] != expected or row["unassigned_stereocenters"]:
            raise ValueError("Design identity or stereochemistry validation failed")
        row.update({"hypothesis": candidate, "round": 0})
        records.append(row)
        states(run, row["id"], row["smiles"])
    run.write("candidates/characterization.json", records)
    run.event("decision.recorded", decision="Screen all four prespecified single edits; retain N-acetyl as a mechanistic control.",
              rationale="Prospective property hypotheses retain the known anchor and two assigned stereocenters; the control tests dependence on the pyrrolidine amine.")
    print(json.dumps([{"id": row["id"], "MW": row["properties"]["molecular_weight"],
                       "cLogP": row["properties"]["clogp"]} for row in records]), flush=True)


def screen_designs(run):
    candidates = [row for row in run.read("candidates/characterization.json") if row["id"] != "GSK778"]
    summaries = []
    for candidate in candidates:
        for pdb_id in ("6SWN", "6SWP"):
            for seed in run.read("protocol.json")["docking"]["seeds"]:
                run.stage = "12" if pdb_id == "6SWN" else "13"
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed)
                interactions = interaction_analysis(run, result)
                summaries.append({"id": candidate["id"], "structure": pdb_id, "seed": seed,
                    "top1_score": result["batch"]["poses"][0]["score"],
                    "anchor_hbond": interactions["anchor_hbond"], "pose_identity": candidate["inchikey"]})
                run.write("candidates/round-0-screen.json", summaries)


def pose_geometry(run, result, side_chain_element="N"):
    if side_chain_element not in {"N", "O"}:
        raise ValueError("Only explicitly declared ring nitrogen or oxygen comparisons are supported")
    pdb_id = result["batch"]["target_identifier"]
    if pdb_id not in {"6SWN", "6SWO", "6SWQ"}:
        raise ValueError("Core geometry requires a GSK778 reference in the same receptor frame")
    reference_path = (str(run.directory / "structures/6SWQ/GSK778-transferred-reference.sdf") if pdb_id == "6SWQ"
                      else run.read(f"structures/{pdb_id}/binding.json")["native_sdf"])
    native = Chem.SDMolSupplier(reference_path, removeHs=True)[0]
    query = Chem.MolFromSmarts("c1nc2cnc3cc(-c4c(C)noc4C)ccc3c2n1")
    amine = Chem.MolFromSmarts("[N;R;!a]")
    native_matches, native_n = native.GetSubstructMatches(query), native.GetSubstructMatches(amine)
    if len(native_matches) != 1 or len(native_n) != 1:
        raise ValueError("Ambiguous native GSK778 core or side-chain amine")
    reference = np.array(native.GetConformer().GetPositions())
    rows = []
    for pose in result["batch"]["poses"]:
        molecule = pose_molecule(pose)
        side_chain = Chem.MolFromSmarts(f"[{side_chain_element};R;!a]")
        matches, nitrogen = molecule.GetSubstructMatches(query), molecule.GetSubstructMatches(side_chain)
        if not matches or len(nitrogen) != 1:
            raise ValueError("Candidate does not preserve the declared GSK778 core and ring heteroatom")
        xyz = np.array(molecule.GetConformer().GetPositions())
        rmsd = min(float(np.sqrt(np.mean(np.sum((xyz[list(match)] - reference[list(native_matches[0])]) ** 2, axis=1))))
                   for match in matches)
        position_name = "pyrrolidine_n_displacement_angstrom" if side_chain_element == "N" else "oxolane_o_vs_parent_n_displacement_angstrom"
        rows.append({"rank": pose["rank"], "score": pose["score"], "core_rmsd_angstrom": rmsd,
                     position_name: float(np.linalg.norm(xyz[nitrogen[0][0]] - reference[native_n[0][0]]))})
    return {"id": result["compound_id"], "structure": pdb_id, "seed": result["seed"],
            "exhaustiveness": result["exhaustiveness"], "core_atoms": query.GetNumAtoms(),
            "reference_sdf": reference_path,
            "reference_type": "GSK778 native pose transferred by protein Ca superposition" if pdb_id == "6SWQ" else "Experimental native GSK778",
            "side_chain_element": side_chain_element,
            "method": "Fixed common 20-heavy-atom GSK778 core and declared ring heteroatom position relative to native ring nitrogen, in the experimental receptor frame; no coordinate fitting. An O-versus-N comparison does not establish equivalent chemistry.",
            "poses": rows}


def geometry_analysis(run):
    run.stage = "13"
    summaries = []
    for source in sorted((run.directory / "docking/6SWN").glob("*/seed-*.json")):
        result = json.loads(source.read_text())
        if result["compound_id"] in {"GSK046", "JQ1_CCD_cation"}:
            continue
        output = f"geometry/6SWN/{result['compound_id']}/{source.name}"
        if (run.directory / output).exists():
            measurement = run.read(output)
        else:
            element = "O" if result["compound_id"] == "r2_hydroxymethyl_oxolane" else "N"
            measurement = run.call("pose.compare_preserved_core", {"source": str(source), "side_chain_element": element}, lambda: pose_geometry(run, result, element))
            run.write(output, measurement)
        summaries.append({"id": result["compound_id"], "seed": result["seed"], **measurement["poses"][0]})
    run.write("candidates/core-geometry-summary.json", summaries)
    print(json.dumps(summaries), flush=True)


def ingest_fraggen(run):
    run.stage = "11"
    record = run.read("candidates/fraggen-raw.json")
    text = record["response"]["result"]["content"][0]["text"]
    molecules = ast.literal_eval(text.split("`", 2)[1])
    if not isinstance(molecules, list) or not molecules:
        raise ValueError("FragGen did not return a nonempty molecule list")
    parent = Chem.MolFromSmiles(run.read("structures/6SWN/binding.json")["smiles"])
    seen, records = set(), []
    for index, smiles in enumerate(molecules, 1):
        row = characterize(run, f"fraggen_{index:02}", smiles, "Live FragGen para-growth-vector generation")
        molecule = Chem.MolFromSmiles(row["smiles"])
        row["preserves_parent_graph_and_stereo"] = molecule.HasSubstructMatch(parent, useChirality=True)
        row["duplicate"] = row["inchikey"] in seen
        row["round"] = "generator"
        seen.add(row["inchikey"])
        records.append(row)
    run.write("candidates/fraggen-characterization.json", records)
    print(json.dumps([{"id": row["id"], "parent_retained": row["preserves_parent_graph_and_stereo"],
                       "unassigned_stereocenters": row["unassigned_stereocenters"],
                       "MW": row["properties"]["molecular_weight"], "cLogP": row["properties"]["clogp"]} for row in records]), flush=True)


def charge_panel(run):
    run.stage = "07"
    source = {row["id"]: row for row in run.read("candidates/characterization.json") + run.read("candidates/fraggen-characterization.json")}
    panel = []
    for identifier in ("GSK778", "gsk778_hydroxymethyl", "gsk778_para_aza", "fraggen_01", "fraggen_03"):
        microstates = states(run, identifier, source[identifier]["smiles"])
        charge = 0 if identifier == "fraggen_01" else 1
        selected = [item for item in microstates if item["formal_charge"] == charge
                    and "[NH2+]" in item["canonical_isomeric_smiles"]
                    and (identifier != "fraggen_01" or "[O-]" in item["canonical_isomeric_smiles"])
                    and (identifier != "fraggen_03" or Chem.MolFromSmiles(item["canonical_isomeric_smiles"]).HasSubstructMatch(
                        Chem.MolFromSmarts("[CX3](=[OX1])[NX3H2+0]")))]
        if len(selected) != 1:
            raise ValueError(f"Ambiguous secondary-amine protonation state for {identifier}")
        item = selected[0]
        suffix = "zwitterion" if charge == 0 else "cation"
        record = characterize(run, f"{identifier}_{suffix}", item["canonical_isomeric_smiles"],
            "pH 6.8-7.8 enumerated secondary-amine protonation sensitivity; no population estimate")
        record.update({"parent_id": identifier, "state_record": item})
        panel.append(record)
    run.write("candidates/charge-panel.json", panel)
    run.write("microstates/curation-policy.json", {"recorded_at": timestamp(),
        "selected": "Secondary pyrrolidine ammonium; retain neutral ordinary primary amide and carboxylate at pH 6.8-7.8. Explicitly test parent/candidate charge sensitivity.",
        "excluded": "Amide anions and imidic-acid tautomers are enumerated possibilities without population support; do not admit them as physiological dominant states.",
        "scope": "Chemical curation; no compound-specific pKa or state-population measurement."})
    run.write("candidates/generator-selection.json", {"recorded_at": timestamp(),
        "advanced": ["fraggen_01", "fraggen_03"],
        "rationale": "The carboxylate and primary-amide growth vectors lower the hERG model signal and cLogP; both preserve the parent graph and stereochemistry. Test the carboxylate as a plausible zwitterion and compare model sensitivity to chemical form before nomination.",
        "deprioritized": {"fraggen_02": "Added basic amine, high hERG signal and a permeability tradeoff despite a favorable solubility signal.",
                          "fraggen_04": "Adds mass with little hERG signal change; the smaller core hydroxymethyl hypothesis already tests polarity.",
                          "fraggen_05": "Largest generated structure with little hERG signal change."},
        "scope": "Knowledge-guided ranking of computational hypotheses; no measured pKa, solubility, potency or safety."})
    print(json.dumps([{"id": item["id"], "charge": item["formal_charge"], "smiles": item["smiles"]} for item in panel]), flush=True)


def screen_charges(run, panel="candidates/charge-panel.json", output="candidates/charge-screen.json"):
    run.stage = "12"
    rows = []
    for candidate in run.read(panel):
        for seed in run.read("protocol.json")["docking"]["seeds"]:
            result = dock(run, "6SWN", candidate["id"], candidate["smiles"], seed)
            interaction = interaction_analysis(run, result)
            geometry = run.call("pose.compare_preserved_core", {"compound": candidate["id"], "seed": seed},
                                lambda: pose_geometry(run, result))
            run.write(f"geometry/6SWN/{candidate['id']}/seed-{seed}-exh-16.json", geometry)
            rows.append({"id": candidate["id"], "seed": seed, "anchor_hbond": interaction["anchor_hbond"],
                         **geometry["poses"][0]})
            run.write(output, rows)


def refinement_inputs(run):
    run.stage = "15"
    original = run.read("independent/refinement-hypotheses.json")
    beta = run.read("independent/refinement-beta-amendment.json")
    selected = [original["designs"][0], beta["design"]]
    records = []
    for candidate in selected:
        row = characterize(run, candidate["id"], candidate["smiles"], "Evidence-driven medicinal-chemistry refinement round 1")
        if row["inchikey"] != candidate["inchikey"] or row["unassigned_stereocenters"]:
            raise ValueError("Refined candidate chemical identity is not verified")
        row.update({"hypothesis": candidate, "round": 1})
        records.append(row)
        states(run, row["id"], row["smiles"])
    run.write("candidates/refinement-characterization.json", records)
    run.write("candidates/refinement-decision.json", {"recorded_at": timestamp(),
        "evidence": ["properties/admet-summary.json", "candidates/round-0-screen.json", "independent/refinement-hypotheses.json"],
        "executed": [row["id"] for row in records], "unexecuted": [original["designs"][1]["id"]],
        "reason": "Combine the two separate solubility hypotheses without assuming additivity; test beta-gem-difluorination as a pKa-modulation hypothesis while retaining the side-chain N-H. Beta fluorination has direct medicinal-chemistry precedent; the initially suggested alpha design remains an unexecuted proposal.",
        "source": "https://pmc.ncbi.nlm.nih.gov/articles/PMC6071825/",
        "source_coverage": "Primary article main text and results fully read; related PDE9 series supports a hypothesis and also documents potency/efflux tradeoffs. No numeric pKa is transferred to BRD4 designs."})
    print(json.dumps([{"id": row["id"], "MW": row["properties"]["molecular_weight"],
                       "cLogP": row["properties"]["clogp"]} for row in records]), flush=True)


def screen_refinements(run):
    run.stage = "15"
    rows = []
    for candidate in run.read("candidates/refinement-characterization.json"):
        for pdb_id in ("6SWN", "6SWP"):
            for seed in run.read("protocol.json")["docking"]["seeds"]:
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed)
                interaction = interaction_analysis(run, result)
                rows.append({"id": candidate["id"], "structure": pdb_id, "seed": seed,
                             "score": result["batch"]["poses"][0]["score"], "anchor_hbond": interaction["anchor_hbond"]})
                run.write("candidates/refinement-screen.json", rows)


def round2_inputs(run):
    run.stage = "15"
    records = []
    for candidate in run.read("candidates/round-2-hypotheses.json")["designs"]:
        row = characterize(run, candidate["id"], candidate["smiles"], "Evidence-driven refinement round 2")
        if row["unassigned_stereocenters"] or len(row["chiral_centers"]) != 2:
            raise ValueError("Round-2 structure requires two explicitly assigned stereocenters")
        row.update({"hypothesis": candidate, "round": 2})
        records.append(row)
        states(run, row["id"], row["smiles"])
    run.write("candidates/round-2-characterization.json", records)
    cyclo = next(row for row in records if row["id"] == "r2_hydroxymethyl_cyclopropylethyl")
    charged = [row for row in run.read(f"microstates/{cyclo['id']}.json") if row["formal_charge"] == 1]
    if len(charged) != 1 or "[NH2+]" not in charged[0]["canonical_isomeric_smiles"]:
        raise ValueError("Expected one explicitly enumerated pyrrolidinium state")
    row = characterize(run, cyclo["id"] + "_cation", charged[0]["canonical_isomeric_smiles"], "Round-2 protonation sensitivity; no population estimate")
    row.update({"parent_id": cyclo["id"], "round": 2, "state_record": charged[0]})
    run.write("candidates/round-2-charge-panel.json", [row])
    run.write("candidates/round-2-property-panel.json", records + [row])
    print(json.dumps([{"id": row["id"], "inchikey": row["inchikey"], "MW": row["properties"]["molecular_weight"],
                       "cLogP": row["properties"]["clogp"], "chiral_centers": row["chiral_centers"]} for row in records]), flush=True)


def screen_round2(run):
    run.stage = "15"
    rows = []
    for candidate in run.read("candidates/round-2-characterization.json"):
        element = "O" if candidate["id"] == "r2_hydroxymethyl_oxolane" else "N"
        for pdb_id in ("6SWN", "6SWP"):
            for seed in run.read("protocol.json")["docking"]["seeds"]:
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed)
                interaction = interaction_analysis(run, result)
                measurement = {"score": result["batch"]["poses"][0]["score"]}
                if pdb_id == "6SWN":
                    geometry = run.call("pose.compare_preserved_core", {"id": candidate["id"], "seed": seed, "side_chain_element": element},
                                        lambda: pose_geometry(run, result, element))
                    run.write(f"geometry/6SWN/{candidate['id']}/seed-{seed}-exh-16.json", geometry)
                    measurement = geometry["poses"][0]
                rows.append({"id": candidate["id"], "structure": pdb_id, "seed": seed,
                             "anchor_hbond": interaction["anchor_hbond"], **measurement})
                run.write("candidates/round-2-screen.json", rows)
    screen_charges(run, "candidates/round-2-charge-panel.json", "candidates/round-2-charge-screen.json")


def prepare_confirmation(run):
    run.stage = "16"
    source = run.read("structures/6SWN/binding.json")
    destination = run.read("structures/6SWQ/binding.json")
    moving = gemmi.read_structure(source["target"]["structure_artifact"]["uri"])[0][0]
    fixed = gemmi.read_structure(destination["target"]["structure_artifact"]["uri"])[0][0]
    def ca_positions(chain):
        return {(residue.seqid.num, residue.seqid.icode, residue.name): atom.pos
                for residue in chain if residue.het_flag == "A" for atom in residue if atom.name == "CA"}
    moving_ca, fixed_ca = ca_positions(moving), ca_positions(fixed)
    common = sorted(set(moving_ca) & set(fixed_ca))
    if len(common) < 100:
        raise ValueError("Too few matching BRD4 BD1 alpha carbons for a reliable transferred reference")
    fit = run.call("structure.superpose_same_domain", {"source": "6SWN", "destination": "6SWQ", "matched_ca": len(common)},
        lambda: gemmi.superpose_positions([fixed_ca[key] for key in common], [moving_ca[key] for key in common]))
    if fit.rmsd > 2.0:
        raise ValueError("Alternative structure is not sufficiently similar for this transferred-pose comparison")
    molecule = Chem.SDMolSupplier(source["native_sdf"], removeHs=True)[0]
    conformer = molecule.GetConformer()
    for index, xyz in enumerate(conformer.GetPositions()):
        position = fit.transform.apply(gemmi.Position(*xyz))
        conformer.SetAtomPosition(index, (position.x, position.y, position.z))
    xyz = np.asarray(conformer.GetPositions())
    center, half_size = np.asarray(destination["pocket"]["box"]["center"]), np.asarray(destination["pocket"]["box"]["size"]) / 2
    remaining = float(np.min(half_size - np.abs(xyz - center)))
    if remaining < 0:
        raise ValueError("Alternative-structure docking box excludes a part of the transferred parent")
    path = contained(run, "structures/6SWQ/GSK778-transferred-reference.sdf")
    with Chem.SDWriter(str(path)) as writer:
        writer.write(molecule)
    run.write("structures/6SWQ/transferred-reference.json", {"source": "6SWN", "target": "6SWQ",
        "matched_ca": len(common), "ca_rmsd_angstrom": fit.rmsd, "minimum_parent_box_margin_angstrom": remaining,
        "reference_sdf": str(path), "transform_matrix": fit.transform.mat.tolist(), "transform_vector": fit.transform.vec.tolist(),
        "interpretation": "Transferred GSK778 pose is a structural comparison reference; 6SWQ experimentally contains GSK046."})
    records = run.read("candidates/characterization.json") + run.read("candidates/refinement-characterization.json")
    selected = [next(item for item in records if item["id"] == identifier)
                for identifier in ("GSK778", "gsk778_hydroxymethyl", "r1_hydroxymethyl_para_aza")]
    run.write("candidates/confirmation-panel.json", selected)
    lead = selected[-1]
    protonated = [item for item in states(run, lead["id"], lead["smiles"])
                  if item["formal_charge"] == 1 and "[NH2+]" in item["canonical_isomeric_smiles"]]
    if len(protonated) != 1:
        raise ValueError("Final refinement has an ambiguous pyrrolidine ammonium state")
    charged = characterize(run, f"{lead['id']}_cation", protonated[0]["canonical_isomeric_smiles"],
        "Matched pH-state sensitivity for the final solubility refinement")
    charged.update({"parent_id": lead["id"], "state_record": protonated[0]})
    run.write("candidates/final-charge-panel.json", [charged])
    confirmation_protocol = {"recorded_at": timestamp(), "seeds": [20261221, 20261222, 20261223],
        "exhaustiveness": 32, "structures": ["6SWQ", "6SWO"], "compounds": [item["id"] for item in selected],
        "selection_reason": "Confirm the lower-mass hydroxymethyl hypothesis and its lower-cLogP aza refinement with matched parent controls; retain the unmodified pyrrolidine network motif. The beta-CF2 design has worse solubility/hERG model signals and remains a negative design result.",
        "scope": "Independent receptor conformations and seeds test pose robustness; failed domain-selectivity calibration prevents numerical selectivity claims."}
    if not (run.directory / "candidates/confirmation-protocol.json").exists():
        run.write("candidates/confirmation-protocol.json", confirmation_protocol)
    print(json.dumps({"matched_ca": len(common), "ca_rmsd": fit.rmsd, "box_margin": remaining,
                      "compounds": [item["id"] for item in selected]}), flush=True)


def prepare_round2_confirmation(run):
    run.stage = "16"
    candidate = next(item for item in run.read("candidates/round-2-characterization.json")
                     if item["id"] == "r2_hydroxymethyl_cyclopropylethyl")
    run.write("candidates/round-2-followup-panel.json", [candidate])
    protocol = {"recorded_at": timestamp(), "seeds": [20261221, 20261222, 20261223],
        "exhaustiveness": 32, "structures": ["6SWQ", "6SWO"], "compounds": [candidate["id"]],
        "selection_reason": "The phenyl-to-cyclopropyl modification reduces molecular mass and calculated lipophilicity while retaining the primary-pocket core pose across three neutral and three charged searches. The pyrrolidine position varies in some runs and the hERG model signal remains high. Independent conformations and route checks determine its exploratory priority.",
        "matched_controls": "Previously executed GSK778, hydroxymethyl and hydroxymethyl/para-aza confirmation panel uses the same structures, seeds and exhaustiveness.",
        "stopped_direction": "Oxolane replacement has worse solubility prediction and no useful hERG-model improvement; no additional confirmation or route calls are allocated.",
        "scope": "A final round-2 follow-up, with no third molecular refinement round. Binding, domain selectivity and safety require experiments."}
    if (run.directory / "candidates/round-2-confirmation-protocol.json").exists():
        raise ValueError("Round-2 confirmation selection was already recorded")
    run.write("candidates/round-2-confirmation-protocol.json", protocol)
    print(json.dumps(protocol), flush=True)


def confirm(run, protocol_path="candidates/confirmation-protocol.json",
            panel_path="candidates/confirmation-panel.json", output_path="candidates/confirmation-results.json"):
    run.stage = "16"
    protocol = run.read(protocol_path)
    rows = []
    for pdb_id in protocol["structures"]:
        for candidate in run.read(panel_path):
            for seed in protocol["seeds"]:
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed, protocol["exhaustiveness"])
                interaction = interaction_analysis(run, result)
                geometry = run.call("pose.compare_preserved_core", {"compound": candidate["id"], "structure": pdb_id, "seed": seed},
                                    lambda: pose_geometry(run, result))
                run.write(f"geometry/{pdb_id}/{candidate['id']}/seed-{seed}-exh-32.json", geometry)
                row = {"id": candidate["id"], "structure": pdb_id, "seed": seed,
                       "anchor_hbond": interaction["anchor_hbond"], **geometry["poses"][0]}
                if pdb_id == "6SWO" and candidate["id"] == "GSK778":
                    native = run.call("docking.redocking_rmsd", {"structure": pdb_id, "seed": seed}, lambda: redock_rmsd(run, pdb_id, result))
                    row["native_redocking"] = native
                rows.append(row)
                run.write(output_path, rows)


def conformer_diagnostic(run):
    run.stage = "16"
    metadata = run.read("structures/6SWQ/transferred-reference.json")
    transform = gemmi.Transform()
    transform.mat.fromlist(metadata["transform_matrix"])
    transform.vec.fromlist(metadata["transform_vector"])
    source = gemmi.read_structure(run.read("structures/6SWN/binding.json")["target"]["structure_artifact"]["uri"])[0][0]
    target = gemmi.read_structure(run.read("structures/6SWQ/binding.json")["target"]["structure_artifact"]["uri"])[0][0]
    source_atoms = {(residue.seqid.num, residue.seqid.icode, residue.name, atom.name): atom.pos
                    for residue in source if residue.het_flag == "A" for atom in residue if atom.element.atomic_number > 1}
    target_atoms = {(residue.seqid.num, residue.seqid.icode, residue.name, atom.name): atom.pos
                    for residue in target if residue.het_flag == "A" for atom in residue if atom.element.atomic_number > 1}
    displacements = []
    ca_distances = []
    for key in sorted(set(source_atoms) & set(target_atoms)):
        position = transform.apply(source_atoms[key])
        distance = dist(position.tolist(), target_atoms[key].tolist())
        if key[3] == "CA":
            ca_distances.append(distance)
        if key[0] in {81, 82, 83, 85, 92, 97, 140, 141, 144, 145, 146}:
            displacements.append({"residue": key[2] + str(key[0]), "atom": key[3], "displacement_angstrom": distance})
    measured = float(np.sqrt(np.mean(np.square(ca_distances))))
    if abs(measured - metadata["ca_rmsd_angstrom"]) > 1e-5:
        raise ValueError("Transferred-reference transform direction is inconsistent with the reported protein fit")
    clashes = []
    native = Chem.SDMolSupplier(metadata["reference_sdf"], removeHs=True)[0]
    for ligand_index, xyz in enumerate(native.GetConformer().GetPositions()):
        position = gemmi.Position(*xyz)
        for key, protein_position in target_atoms.items():
            distance = position.dist(protein_position)
            if distance < 2.0:
                clashes.append({"ligand_atom": ligand_index, "residue": key[2] + str(key[0]),
                                "protein_atom": key[3], "distance_angstrom": distance})
    run.write("structures/6SWQ/conformer-diagnostic.json", {"recorded_at": timestamp(),
        "verified_ca_rmsd_angstrom": measured, "pocket_atom_displacements": displacements,
        "transferred_parent_heavy_atom_contacts_under_2A": clashes,
        "interpretation": "Checks coordinate-transfer correctness and static severe close contacts. Protein adaptation, water reorganization and binding thermodynamics are not measured."})
    print(json.dumps({"verified_ca_rmsd": measured, "severe_static_contacts": clashes,
                      "largest_pocket_displacements": sorted(displacements, key=lambda item: item["displacement_angstrom"], reverse=True)[:5]}), flush=True)


def ingest_trio(run):
    run.stage = "11"
    task = run.read("trio/latest.json")
    if task["status"] != "succeeded" or task["id"] != run.read("trio/submission.json")["id"]:
        raise ValueError("Only the successfully completed owned task can supply new candidates")
    downloads = [json.loads(path.read_text()) for path in (run.directory / "trio").glob("artifact-*.json")]
    csv_files = [item for item in downloads if item["filename"] == "generated_molecules.csv"]
    if len(csv_files) != 1 or csv_files[0]["task_id"] != task["id"]:
        raise ValueError("Expected exactly one current-task generated-molecule table")
    path = Path(csv_files[0]["local_path"]).resolve()
    path.relative_to(ROOT)
    if task["id"] not in path.parts:
        raise ValueError("Generated-molecule artifact belongs to another task")
    with path.open(newline="") as handle:
        source_rows = list(csv.DictReader(handle))
    seed_records = run.read("trio/initial-seed-memory.json")["seed_records"]
    seed_keys = {row["validated_inchikey"] for row in seed_records}
    seed_connectivity = {key.split("-")[0] for key in seed_keys}
    records = []
    for index, source in enumerate(source_rows, 1):
        row = characterize(run, f"trio_{index:02}", source["smiles"], f"New external TrioMol2 task {task['id']}")
        row["unassigned_atom_or_bond_stereochemistry"] = [
            {"type": str(item.type), "centered_on": item.centeredOn}
            for item in Chem.FindPotentialStereo(Chem.MolFromSmiles(row["smiles"]))
            if item.specified == Chem.StereoSpecified.Unspecified]
        row["matches_initial_seed_exact_identity"] = row["inchikey"] in seed_keys
        row["matches_initial_seed_connectivity"] = row["inchikey"].split("-")[0] in seed_connectivity
        row["provider_record"] = {key: source.get(key) for key in (
            "method", "sample_index", "elapsed_minutes", "score", "dock_score", "raw_affinity_kcal_mol", "backend_name", "failure_reason")}
        row["interpretation"] = "External generated hypothesis; source scores use the provider's search configuration and are not pooled with local Vina scores. Unspecified stereochemistry prevents final nomination."
        records.append(row)
    if not records:
        raise ValueError("Completed generation returned no candidate rows")
    run.write("candidates/trio-characterization.json", records)
    run.write("trio/intake.json", {"task_id": task["id"], "requested_count": run.read("protocol.json")["generation"]["candidate_count"],
        "returned_rows": len(records), "unique_inchikeys": len({row["inchikey"] for row in records}),
        "fully_assigned_stereochemistry": sum(not row["unassigned_atom_or_bond_stereochemistry"] for row in records),
        "initial_seed_rows": len(seed_records), "unique_initial_seed_inchikeys": len(seed_keys),
        "returned_rows_matching_seed_connectivity": sum(row["matches_initial_seed_connectivity"] for row in records),
        "novelty_scope": "Comparison against the owned task's observed initialization records only; global chemical novelty and experimental activity are not established.",
        "source_csv": str(path), "remote_cpu_gpu_usage": "not_measured", "remote_internal_tool_calls": "not_measured"})
    print(json.dumps([{"id": row["id"], "smiles": row["smiles"], "unassigned_stereocenters": row["unassigned_stereocenters"],
                      "unassigned_stereo_elements": row["unassigned_atom_or_bond_stereochemistry"],
                      "MW": row["properties"]["molecular_weight"], "cLogP": row["properties"]["clogp"],
                      "alerts": row["structural_alerts"]} for row in records]), flush=True)


def inspect_trio_initial_memory(run):
    run.stage = "10"
    task_id = run.read("trio/submission.json")["id"]
    source = f"/work/doomx/TrioWorkspace/runtime/jobs/triomol2/{task_id}/work/target-memory/memory.csv"
    text = run.command("trio.read_owned_initial_seed_records", ["ssh", "-o", "BatchMode=yes", "doomx_3nd", "cat", source])
    fields = ("ligand_id", "ligand_smiles", "canonical_ligand_smiles", "source", "kd", "experimental_pKD", "activity_label", "has_affinity", "split")
    rows = []
    for original in csv.DictReader(io.StringIO(text)):
        molecule = Chem.MolFromSmiles(original["ligand_smiles"])
        if molecule is None:
            raise ValueError("Initial external-search seed memory contains an invalid molecular graph")
        row = {name: original[name] for name in fields}
        row["validated_inchikey"] = Chem.MolToInchiKey(molecule)
        rows.append(row)
    run.write("trio/initial-seed-memory.json", {"recorded_at": timestamp(), "task_id": task_id,
        "source": source, "seed_records": rows,
        "scope": "Observed initialization records of the owned external search. They are not new generated molecules or experimental evidence supplied by this case. Compare completed candidates against these records before making a generation-novelty claim."})
    print(json.dumps(rows), flush=True)


def prepare_trio_followup(run):
    run.stage = "11"
    from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions
    candidates = {row["id"]: row for row in run.read("candidates/trio-characterization.json")}
    reasons = {
        "trio_01": "Compact cyclopropanecarboxamide/pyrazole hypothesis with MW 281, cLogP 3.16 and TPSA 46.92, no detected alerts and a plausible carbonyl recognition element. Explicitly compare both unresolved tetralin configurations.",
        "trio_08": "Distinct carbonyl-rich heteroaromatic hypothesis with MW 416, cLogP 4.01 and TPSA 78.15, no detected alerts and no unresolved stereochemistry. Tests a larger alternative scaffold with two carbonyl recognition opportunities."
    }
    panel = []
    for identifier, reason in reasons.items():
        source = candidates[identifier]
        if source["matches_initial_seed_connectivity"] or source["structural_alerts"]:
            raise ValueError("Selected external parent violates the recorded follow-up rationale")
        molecule = Chem.MolFromSmiles(source["smiles"])
        options = StereoEnumerationOptions(onlyUnassigned=True, unique=True, maxIsomers=4)
        forms = tuple(EnumerateStereoisomers(molecule, options=options))
        if len(forms) != (2 if identifier == "trio_01" else 1):
            raise ValueError("Selected external parent has an unexpected stereo enumeration")
        for form in forms:
            Chem.AssignStereochemistry(form, cleanIt=True, force=True)
            labels = "".join(label for _, label in Chem.FindMolChiralCenters(form)) or "assigned"
            row = characterize(run, f"{identifier}_{labels}", Chem.MolToSmiles(form),
                "Explicit follow-up hypothesis derived from a completed owned-task parent")
            row.update({"parent_id": identifier, "selection_reason": reason,
                "stereochemistry_provenance": "Enumerated by RDKit from an unresolved generator parent; not assigned by the generator" if len(forms) > 1 else "Fully specified achiral generator structure",
                "source_parent_inchikey": source["inchikey"]})
            panel.append(row)
    policy = run.read("trio/followup-policy.json")["selection"]
    if len(panel) > policy["maximum_explicit_stereochemical_forms"]:
        raise ValueError("Prepared external panel exceeds the prospective budget")
    run.write("candidates/trio-validation-panel.json", panel)
    run.write("trio/selection-decision.json", {"recorded_at": timestamp(),
        "selected_parent_ids": list(reasons), "explicit_form_ids": [row["id"] for row in panel],
        "rationale": reasons, "policy_deviations": [],
        "selection_scope": "Two structurally distinct, alert-free parents selected by the recorded chemical and target-recognition preferences. Source composite reward does not determine the ranking; biochemical binding remains unmeasured.",
        "nonselected_scope": "Other returned structures remain in the complete intake. Some contain reactive or halogen alerts, lack an interpretable polar recognition element, or provide less useful diversity within the bounded two-parent follow-up."})
    print(json.dumps([{"id": row["id"], "smiles": row["smiles"], "inchikey": row["inchikey"]} for row in panel]), flush=True)


def complete_interactions(run):
    run.stage = "13"
    coverage = []
    for path in sorted((run.directory / "docking").glob("*/*/seed-*.json")):
        result = json.loads(path.read_text())
        analysis = interaction_analysis(run, result)
        coverage.append({"docking_result": str(path), "compound_id": result["compound_id"],
                         "structure": result["batch"]["target_identifier"], "seed": result["seed"],
                         "anchor_hbond": analysis["anchor_hbond"], "report": analysis["report"]})
    run.write("candidates/interaction-coverage.json", coverage)
    print(json.dumps({"top1_interaction_analyses": len(coverage)}), flush=True)


def observe_trio_runtime(run):
    run.stage = "10"
    task_id = run.read("trio/submission.json")["id"]
    prior = run.read("trio/resource-observation-02.json")
    pid = prior["raw_ps"].split()[0]
    if not pid.isdecimal():
        raise ValueError("Owned process observation has an invalid PID")
    process = run.command("resource.observe_owned_remote_process", [
        "ssh", "-o", "BatchMode=yes", "doomx_3nd", "ps", "-p", pid,
        "-o", "pid=,etime=,time=,rss=,args="])
    if task_id not in process or "run_triomol2_mcts.py" not in process:
        raise ValueError("Observed PID no longer identifies the owned generator")
    source = f"/work/doomx/TrioWorkspace/runtime/jobs/triomol2/{task_id}/outputs/template-path-log.csv"
    progress = run.command("resource.observe_owned_path_log", [
        "ssh", "-o", "BatchMode=yes", "doomx_3nd", "stat", "--format=%s,%Y,%n", source])
    index = len(list((run.directory / "trio").glob("resource-observation*.json"))) + 1
    data = {"observed_at_utc": timestamp(), "task_id": task_id,
        "measurement": "One owned main-process snapshot; CPU is process cumulative and RSS is current. Child totals, peak memory and integrated task GPU/CPU remain unmeasured.",
        "columns": prior["columns"], "raw_ps": process,
        "path_log_stat_columns": ["bytes", "modified_epoch_seconds", "path"], "path_log_stat": progress,
        "progress_scope": "Path-log growth indicates activity; its rows are not a completed-search counter."}
    run.write(f"trio/resource-observation-{index:02}.json", data)
    print(json.dumps(data), flush=True)


def audit_pose_chemistry(run):
    run.stage = "11"
    def inspect():
        rows = []
        for path in sorted((run.directory / "docking").glob("*/*/seed-*.json")):
            result = json.loads(path.read_text())
            expected = result["input"]["molecule"]["inchikey"]
            for pose in result["batch"]["poses"]:
                molecule = pose_molecule(pose)
                metadata_key = Chem.MolToInchiKey(molecule)
                Chem.RemoveStereochemistry(molecule)
                Chem.AssignStereochemistryFrom3D(molecule, confId=0, replaceExistingTags=True)
                coordinate_key = Chem.MolToInchiKey(molecule)
                rows.append({"compound_id": result["compound_id"],
                    "structure": result["batch"]["target_identifier"], "seed": result["seed"],
                    "rank": pose["rank"], "source": str(path.relative_to(run.directory)),
                    "expected_inchikey": expected, "metadata_inchikey": metadata_key,
                    "coordinate_stereo_inchikey": coordinate_key,
                    "exact_metadata_identity": metadata_key == expected,
                    "exact_coordinate_stereochemistry": coordinate_key == expected})
        return rows
    rows = run.call("chemistry.audit_all_pose_coordinates", {
        "scope": "Every retained pose; reconstruct with Meeko, clear declared stereo, reassign atom and bond stereo from the actual 3D coordinates using RDKit."}, inspect)
    failures = [row for row in rows if not row["exact_metadata_identity"] or not row["exact_coordinate_stereochemistry"]]
    report = {"recorded_at": timestamp(), "pose_count": len(rows), "identity_or_stereo_failures": len(failures),
        "method": "Meeko RDKitMolCreate followed by RemoveStereochemistry and AssignStereochemistryFrom3D; exact InChIKey comparison with the recorded docking input.",
        "scope": "Verifies chemical graph and assigned stereochemistry in retained coordinates. It does not establish binding or pose correctness.",
        "poses": rows, "failures": failures}
    run.write("candidates/pose-chemical-identity-audit.json", report)
    print(json.dumps({"pose_count": len(rows), "identity_or_stereo_failures": len(failures), "first_failures": failures[:3]}), flush=True)
    if failures:
        raise ValueError("Retained docking poses failed exact graph or coordinate stereochemistry validation")


def prepare_trio_confirmation(run):
    run.stage = "16"
    identifier = "trio_08_assigned"
    candidate = next(row for row in run.read("candidates/trio-validation-panel.json") if row["id"] == identifier)
    primary = [row for row in run.read("candidates/trio-validation-results.json")
               if row["id"] == identifier and row["structure"] == "6SWN"]
    if len(primary) != 3 or not all(row["anchor_hbond"] for row in primary):
        raise ValueError("External confirmation trigger is not supported by the primary panel")
    if (run.directory / "candidates/trio-confirmation-protocol.json").exists():
        raise ValueError("External confirmation protocol was already recorded")
    run.write("candidates/trio-confirmation-panel.json", [candidate])
    protocol = {"recorded_at": timestamp(), "structures": ["6SWQ", "6SWO"],
        "seeds": [20261221, 20261222, 20261223], "exhaustiveness": 32,
        "selection_reason": "The new scaffold retains the primary BD1 Asn anchor in 3/3 searches and lacks it in the initial BD2 top poses. Independent conformations can change its exploratory priority; poor predicted solubility already prevents a property-improvement claim.",
        "geometry_scope": "Review exact chemical identity and pose interactions. The GSK778-specific 20-atom core is not applied to this unrelated scaffold.",
        "matched_controls": "Existing GSK778 and GSK778-analogue confirmation runs use the same structures, seeds and exhaustiveness.",
        "stopping_rule": "No further molecular refinement. Allocate route calls only if independent structural signals justify experimental follow-up; never infer potency or numerical selectivity from this panel."}
    run.write("candidates/trio-confirmation-protocol.json", protocol)
    print(json.dumps(protocol), flush=True)


def screen_external_panel(run, panel, protocol_path=None, output_path="candidates/trio-validation-results.json"):
    candidates = run.read(panel)
    policy = run.read("trio/followup-policy.json")
    validation = run.read(protocol_path) if protocol_path else policy["validation"]
    if not 1 <= len(candidates) <= policy["selection"]["maximum_explicit_stereochemical_forms"]:
        raise ValueError("External follow-up panel exceeds the recorded molecular-form budget")
    rows = []
    for candidate in candidates:
        molecule = Chem.MolFromSmiles(candidate["smiles"])
        if molecule is None or Chem.MolToInchiKey(molecule) != candidate["inchikey"]:
            raise ValueError("External follow-up molecule has an invalid or inconsistent identity")
        if any(item.specified == Chem.StereoSpecified.Unspecified for item in Chem.FindPotentialStereo(molecule)):
            raise ValueError("External follow-up requires explicit atom and bond stereochemistry")
        for pdb_id in validation["structures"]:
            for seed in validation["seeds"]:
                run.stage = "16" if protocol_path else "12"
                result = dock(run, pdb_id, candidate["id"], candidate["smiles"], seed,
                              validation["exhaustiveness"])
                run.stage = "16" if protocol_path else "13"
                interaction = interaction_analysis(run, result)
                rows.append({"id": candidate["id"], "inchikey": candidate["inchikey"],
                    "structure": pdb_id, "seed": seed, "top1_score": result["batch"]["poses"][0]["score"],
                    "returned_poses": len(result["batch"]["poses"]), "anchor_hbond": interaction["anchor_hbond"],
                    "binding_and_selectivity_status": "not_established_by_failed_reference_discriminator"})
                run.write(output_path, rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "calibrate", "submit", "poll", "watch", "download", "control-analysis", "calibrate-interactions", "pocket-environment", "jq1-control", "jq1-neutral-inputs", "jq1-neutral-controls", "analyze-jq1-controls", "design-inputs", "screen-designs", "geometry-analysis", "ingest-fraggen", "charge-panel", "screen-charges", "refinement-inputs", "screen-refinements", "round2-inputs", "screen-round2", "prepare-confirmation", "confirm", "prepare-round2-confirmation", "confirm-round2", "screen-final-charge", "conformer-diagnostic", "ingest-trio", "inspect-trio-initial-memory", "prepare-trio-followup", "prepare-trio-confirmation", "confirm-trio", "observe-trio-runtime", "audit-pose-chemistry", "complete-interactions", "screen-external-panel"])
    parser.add_argument("--panel", default="candidates/trio-validation-panel.json")
    parser.add_argument("--pdb", choices=list(STRUCTURES), default="6SWQ")
    parser.add_argument("--run-root", type=Path, default=ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    arguments = parser.parse_args()
    run = CaseRun(arguments.run_root)
    os.environ["TMPDIR"] = str(contained(run, "tmp/placeholder").parent)
    if arguments.action == "download":
        download(run, arguments.pdb)
    else:
        {"prepare": prepare, "calibrate": calibrate, "submit": submit, "poll": poll, "watch": watch,
         "control-analysis": control_analysis, "calibrate-interactions": calibrate_interactions,
         "design-inputs": design_inputs, "screen-designs": screen_designs,
         "geometry-analysis": geometry_analysis,
         "ingest-fraggen": ingest_fraggen,
         "charge-panel": charge_panel, "screen-charges": screen_charges,
         "refinement-inputs": refinement_inputs, "screen-refinements": screen_refinements,
         "round2-inputs": round2_inputs, "screen-round2": screen_round2,
         "prepare-confirmation": prepare_confirmation, "confirm": confirm,
         "prepare-round2-confirmation": prepare_round2_confirmation,
         "confirm-round2": lambda run: confirm(run, "candidates/round-2-confirmation-protocol.json", "candidates/round-2-followup-panel.json", "candidates/round-2-confirmation-results.json"),
         "screen-final-charge": lambda run: screen_charges(run, "candidates/final-charge-panel.json", "candidates/final-charge-screen.json"),
         "conformer-diagnostic": lambda run: run.call("structure.inspect_alternative_conformer", {}, lambda: conformer_diagnostic(run)),
         "ingest-trio": ingest_trio,
         "inspect-trio-initial-memory": inspect_trio_initial_memory,
         "prepare-trio-followup": prepare_trio_followup,
         "prepare-trio-confirmation": prepare_trio_confirmation,
         "confirm-trio": lambda run: screen_external_panel(run, "candidates/trio-confirmation-panel.json", "candidates/trio-confirmation-protocol.json", "candidates/trio-confirmation-results.json"),
         "observe-trio-runtime": observe_trio_runtime,
         "audit-pose-chemistry": audit_pose_chemistry,
         "complete-interactions": complete_interactions,
         "screen-external-panel": lambda run: screen_external_panel(run, arguments.panel),
         "jq1-control": jq1_control,
         "jq1-neutral-inputs": jq1_neutral_inputs, "jq1-neutral-controls": jq1_neutral_controls,
         "analyze-jq1-controls": lambda run: run.call("calibration.compare_reference_enantiomers", {}, lambda: analyze_jq1_controls(run)),
         "pocket-environment": lambda run: run.call("structure.compare_pocket_environments", {}, lambda: pocket_environment(run))}[arguments.action](run)


if __name__ == "__main__":
    main()
