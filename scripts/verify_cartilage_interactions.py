from __future__ import annotations

import argparse
import dataclasses
import json
import os
from pathlib import Path

import gemmi

from run_long_horizon_case import CaseRun, ROOT
from long_horizon_cartilage import CASE
from long_horizon_brd4 import load_binding, contained
from agent.core.contracts import ArtifactRef
from agent.molecular.molecular_binding import MolecularInputBinding
from agent.docking.docking_types import DockingConfig, DockingInput, DockingPose
from agent.docking.dynamic_plip import DynamicPLIPConfig, DynamicPLIPInputPreparer
from agent.docking.dynamic_receptor import ReceptorComponentPolicy
from agent.docking.vina_plip_adapters import _plip_interactions


def analyze(run, result):
    identifier = result["compound_id"]
    pdb = result["batch"]["target_identifier"]
    output = f"interactions/{pdb}/{identifier}/seed-{result['seed']}-exh-{result['exhaustiveness']}.json"
    if (run.directory / output).exists():
        return run.read(output)
    binding, target, pocket = load_binding(run, pdb)
    value = DockingInput(MolecularInputBinding(**result["input"]["molecule"]), target, pocket,
        DockingConfig(**result["input"]["config"]), "autodock-vina", "1.2.7")
    top = result["batch"]["poses"][0]
    pose = DockingPose(top["pose_id"], top["rank"], top["score"], ArtifactRef(**top["artifact"]))
    executable = Path("/Users/dongxu/miniconda3/envs/plip/bin/plip")
    config = DynamicPLIPConfig(executable, run.directory / "plip", "3.0.0",
        component_policy=ReceptorComponentPolicy(removable_components=tuple(binding["removable_components"])))
    prepared = run.call("pose.assemble_verified_complex", {"compound": identifier, "pdb": pdb}, lambda:
        DynamicPLIPInputPreparer(ROOT, config).prepare(value, pose), category="workflow")
    context = gemmi.read_structure(prepared.complex_artifact.uri)
    source = gemmi.read_structure(target.structure_artifact.uri)
    cofactors = [r for r in source[0]["A"] if f"{r.name}:A:{r.seqid}" == binding["cofactor_identity"]]
    if len(cofactors) != 1 or any(r.name == "NAD" for ch in context[0] for r in ch):
        raise ValueError("Exactly one verified native NAD must be appended to the protein/pose complex")
    original = {(a.name, a.pos.x, a.pos.y, a.pos.z) for a in cofactors[0] if a.element.atomic_number > 1}
    if len(original) != 44:
        raise ValueError("Native NAD does not contain exactly 44 distinct heavy atoms")
    context[0]["A"].add_residue(cofactors[0].clone())
    context.assign_serial_numbers()
    context_path = contained(run, str(Path(prepared.complex_artifact.uri).parent.relative_to(run.directory) / "selected-pose-with-native-NAD.pdb"))
    context.write_pdb(str(context_path))
    checked = gemmi.read_structure(str(context_path))[0]["A"]
    restored = [r for r in checked if r.name == "NAD"]
    if len(restored) != 1 or {(a.name, a.pos.x, a.pos.y, a.pos.z) for a in restored[0] if a.element.atomic_number > 1} != original:
        raise ValueError("PLIP context changed native NAD atom names or heavy coordinates")
    run.command("plip", [str(executable), "-f", str(context_path), "-x", "-o",
        str(prepared.output_directory), "--maxthreads", "1"])
    reports = list(prepared.output_directory.glob("*.xml"))
    if len(reports) != 1:
        raise ValueError("Expected one PLIP XML report")
    interactions = run.call("plip.extract_interactions", {"report": str(reports[0]), "ligand": "LIG:Z:1"}, lambda:
        _plip_interactions(ROOT, reports[0], "LIG:Z:1"))
    rows = [dataclasses.asdict(i) for i in interactions]
    data = {"id": identifier, "pdb": pdb, "seed": result["seed"], "exhaustiveness": result["exhaustiveness"],
        "pose_rank": 1, "interactions": rows,
        "catalytic_anchor_hbonds": sorted({i.protein_residue for i in interactions if i.interaction_type == "hydrogen_bond"
            and i.protein_residue in {"SER138", "TYR151"}}),
        "report": str(reports[0]), "complex": str(context_path), "base_preparation": dataclasses.asdict(prepared),
        "cofactor_context": {"source": target.structure_artifact.uri, "residue": binding["cofactor_identity"], "heavy_atoms": 44,
            "coordinate_check": "exact at deposited PDB precision", "sdf": binding["cofactor_sdf"]},
        "scope": "PLIP geometric protein-ligand contacts include H-bond angular rules. Native NAD is retained in the input context; ligand-NAD proximity is measured independently in geometry outputs. No energy, potency or biological mechanism validation is inferred."}
    run.write(output, data)
    print(json.dumps({"id": identifier, "pdb": pdb, "seed": result["seed"], "contacts": len(rows),
        "anchor_hbonds": data["catalytic_anchor_hbonds"]}), flush=True)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["round1", "confirmation"])
    args = parser.parse_args()
    os.environ["TMPDIR"] = str(CASE / "tmp")
    run = CaseRun(CASE)
    run.stage = "15" if args.action == "round1" else "18"
    paths = []
    if args.action == "round1":
        for row in run.read("candidates/round1-panel.json"):
            for pdb in ["9PFL", "9PFM"]:
                paths.append(run.directory / f"docking/{pdb}/{row['id']}/seed-20261215-exh-16.json")
        paths += [run.directory / f"docking/{pdb}/{identifier}/seed-20261215-exh-16.json"
            for pdb, identifier in [("9PFL", "compound1"), ("9PFM", "SW209415")]]
    else:
        for row in run.read("candidates/confirmation-panel.json"):
            for pdb in ["9PFL", "9PFM"]:
                paths.append(run.directory / f"docking/{pdb}/{row['id']}/seed-20261222-exh-32.json")
    summary = [analyze(run, json.loads(path.read_text())) for path in paths]
    run.write(f"interactions/{args.action}-summary.json", [{k: r[k] for k in ["id", "pdb", "seed", "catalytic_anchor_hbonds", "report"]} for r in summary])


if __name__ == "__main__":
    main()
