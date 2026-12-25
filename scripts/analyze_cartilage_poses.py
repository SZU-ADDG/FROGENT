from __future__ import annotations

import argparse
import json
from pathlib import Path

import gemmi
import numpy as np
from rdkit import Chem

from run_long_horizon_case import CaseRun
from long_horizon_cartilage import CASE
from long_horizon_brd4 import contained, pose_molecule
from long_horizon_cartilage_chemistry import write_sdf


def alpha_carbons(run, pdb):
    data = run.read(f"structures/{pdb}/binding.json")
    structure = gemmi.read_structure(data["target"]["structure_artifact"]["uri"])
    return {r.seqid.num: (r.name, np.array([r["CA"][0].pos.x, r["CA"][0].pos.y, r["CA"][0].pos.z]))
            for r in structure[0]["A"] if r.het_flag == "A" and "CA" in r}


def reference(run, pdb):
    parent = run.read("structures/9PFL/binding.json")
    molecule = Chem.SDMolSupplier(parent["native_sdf"], removeHs=True)[0]
    if pdb == "9PFL":
        return molecule
    output = contained(run, f"structures/{pdb}/compound1-transferred-reference.sdf")
    if output.exists():
        return Chem.SDMolSupplier(str(output), removeHs=True)[0]
    original, target = alpha_carbons(run, "9PFL"), alpha_carbons(run, pdb)
    positions = sorted(set(original) & set(target))
    if len(positions) < 200 or any(original[i][0] != target[i][0] for i in positions):
        raise ValueError("Protein coordinate transfer lacks a consistent human HPGD alignment")
    a = np.asarray([original[i][1] for i in positions])
    b = np.asarray([target[i][1] for i in positions])
    ac, bc = a.mean(axis=0), b.mean(axis=0)
    u, _, vt = np.linalg.svd((a - ac).T @ (b - bc))
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    rotation = u @ vt
    rmsd = float(np.sqrt(np.mean(np.sum(((a - ac) @ rotation + bc - b) ** 2, axis=1))))
    conformer = molecule.GetConformer()
    points = (conformer.GetPositions() - ac) @ rotation + bc
    for index, point in enumerate(points):
        conformer.SetAtomPosition(index, point)
    write_sdf(output, molecule, "compound1 transferred by common HPGD Ca positions")
    run.write(f"structures/{pdb}/compound1-reference-transfer.json", {"source": "9PFL", "target": pdb,
        "common_ca_atoms": len(positions), "ca_rmsd_angstrom": rmsd,
        "rotation": rotation.tolist(), "source_center": ac.tolist(), "target_center": bc.tolist(),
        "scope": "Global Ca alignment transfers a comparison frame; it does not remove ligand-induced pocket differences."})
    return molecule


def analyze_result(run, result):
    pdb = result["batch"]["target_identifier"]
    identifier = result["compound_id"]
    output = f"geometry/{pdb}/{identifier}/seed-{result['seed']}-exh-{result['exhaustiveness']}.json"
    if (run.directory / output).exists():
        return run.read(output)
    binding = run.read(f"structures/{pdb}/binding.json")
    structure = gemmi.read_structure(binding["target"]["structure_artifact"]["uri"])
    receptor = [(r.name, r.seqid.num, a.name, np.array([a.pos.x, a.pos.y, a.pos.z]))
                for r in structure[0]["A"] if r.het_flag == "A" or r.name == "NAD"
                for a in r if a.element.atomic_number > 1]
    receptor_xyz = np.asarray([a[3] for a in receptor])
    nad_xyz = np.asarray([a[3] for a in receptor if a[0] == "NAD"])
    reference_mol = reference(run, pdb)
    core = Chem.MolFromSmarts("[O]=[C](-[N])-[c]1[c][c][c]2[c]([c]1)[O][C][C][N]2")
    native_matches = reference_mol.GetSubstructMatches(core)
    if not native_matches:
        raise ValueError("Declared compound1 invariant core is absent from the reference")
    expected = result["input"]["molecule"]["inchikey"]
    expected_smiles = Chem.MolToSmiles(Chem.MolFromSmiles(result["input"]["molecule"]["canonical_isomeric_smiles"]))
    rows = []
    for pose in result["batch"]["poses"]:
        molecule = pose_molecule(pose)
        if Chem.MolToInchiKey(molecule) != expected or Chem.MolToSmiles(molecule) != expected_smiles:
            raise ValueError("Recovered pose graph or defined stereochemistry mismatch")
        # Preserve unspecified stereocenters as unspecified; defined centers must match 3D coordinates.
        original_centers = {a.GetIdx(): a.GetProp("_CIPCode") for a in molecule.GetAtoms() if a.HasProp("_CIPCode")}
        spatial = Chem.Mol(molecule)
        Chem.AssignStereochemistryFrom3D(spatial, replaceExistingTags=True)
        if any(not spatial.GetAtomWithIdx(i).HasProp("_CIPCode") or spatial.GetAtomWithIdx(i).GetProp("_CIPCode") != label
               for i, label in original_centers.items()):
            raise ValueError("Docked 3D pose inverts explicitly declared stereochemistry")
        xyz = molecule.GetConformer().GetPositions()
        distances = np.linalg.norm(xyz[:, None, :] - receptor_xyz[None, :, :], axis=2)
        matches = molecule.GetSubstructMatches(core)
        rmsd = min(float(np.sqrt(np.mean(np.sum((xyz[list(m)] - reference_mol.GetConformer().GetPositions()[list(n)]) ** 2, axis=1))))
                   for m in matches for n in native_matches) if matches else None
        oxygen = molecule.GetSubstructMatches(Chem.MolFromSmarts("[O]=[C]-[N;R]"))
        if matches:
            oxygens = [m[0] for m in matches]
        else:
            oxygens = [m[0] for m in oxygen]
            if identifier == "SW209415":
                oxygens = [m[0] for m in molecule.GetSubstructMatches(Chem.MolFromSmarts("[O]=[S]"))]
        anchor_distances = {}
        for residue, number, name in [("SER", 138, "OG"), ("TYR", 151, "OH")]:
            atoms = [a[3] for a in receptor if a[:3] == (residue, number, name)]
            if len(atoms) != 1:
                raise ValueError("Catalytic-site identity is ambiguous")
            anchor_distances[f"{residue}{number}_{name}"] = min(float(np.linalg.norm(xyz[i] - atoms[0])) for i in oxygens) if oxygens else None
        rows.append({"rank": pose["rank"], "score": pose["score"], "exact_graph_and_defined_stereo_pass": True,
            "core_rmsd_angstrom": rmsd, "core_atoms": core.GetNumAtoms() if matches else 0,
            "minimum_receptor_heavy_distance_angstrom": float(distances.min()),
            "heavy_atom_pairs_below_1_7A": int((distances < 1.7).sum()),
            "minimum_NAD_heavy_distance_angstrom": float(np.linalg.norm(xyz[:, None] - nad_xyz[None, :], axis=2).min()),
            "anchor_oxygen_distances_angstrom": anchor_distances,
            "scope": "Distances assess steric and contact compatibility; H-bond angles, solvent thermodynamics and biochemical activity require separate evidence."})
    measured = {"id": identifier, "pdb": pdb, "seed": result["seed"], "exhaustiveness": result["exhaustiveness"], "poses": rows}
    run.write(output, measured)
    return measured


def analyze(run):
    summary = []
    for path in sorted((run.directory / "docking").glob("*/*/seed-*.json")):
        result = json.loads(path.read_text())
        output = f"geometry/{result['batch']['target_identifier']}/{result['compound_id']}/{path.name}"
        data = run.read(output) if (run.directory / output).exists() else run.call("pose.exact_identity_and_native_contact_geometry",
            {"result": str(path.relative_to(run.directory))}, lambda r=result: analyze_result(run, r))
        summary.append({"id": data["id"], "pdb": data["pdb"], "seed": data["seed"], "exhaustiveness": data["exhaustiveness"],
                        **data["poses"][0]})
    run.write("geometry/top1-summary.json", summary)
    print(json.dumps({"docking_results": len(summary), "recovered_poses": sum(len(json.loads(p.read_text())["poses"]) for p in (run.directory / "geometry").glob("*/*/seed-*.json")),
        "top1_severe_clashes": sum(r["heavy_atom_pairs_below_1_7A"] > 0 for r in summary)}), flush=True)


if __name__ == "__main__":
    case = CaseRun(CASE)
    case.stage = "18"
    analyze(case)
