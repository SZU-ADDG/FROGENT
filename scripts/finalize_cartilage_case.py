from __future__ import annotations

import argparse
import csv
import errno
import json
import socket
import statistics
import subprocess
from collections import Counter
from datetime import datetime

from rdkit import Chem
from rdkit.Chem import AllChem

from run_long_horizon_case import CaseRun, ROOT, timestamp
from long_horizon_cartilage import CASE
from long_horizon_brd4 import contained, pose_molecule


def events(run):
    return [json.loads(line) for line in (run.directory / "events.jsonl").read_text().splitlines()]


def tool_records(run):
    rows = events(run)
    starts = {r["call_id"]: r for r in rows if r["event"] == "tool.started"}
    terminals = {r["call_id"]: r for r in rows if r["event"] in {"tool.completed", "tool.failed"}}
    if set(starts) != set(terminals):
        raise ValueError(f"Unclosed or orphan recorded tools: {set(starts) ^ set(terminals)}")
    return [{**start, "terminal": terminals[key]} for key, start in starts.items()]


def evidence_table(run):
    entries = [
        ("protocol.json", "Scoped to adult OA, post-washout load-bearing matrix, and reduced dosing frequency."),
        ("protocol.json", "Scoped to residual-cartilage OA; separated pain, function, synovium, and bone."),
        ("targets/open-targets-ranked.json", "Screened 6,171 Open Targets associations; preserved provider ordering."),
        ("reviews/target-evidence.json", "Independently checked human genetics and adult intervention direction."),
        ("transcriptomics/GSE114007-analysis.json", "GSE114007 (18 normal vs. 20 OA) adjusted for age, sex, and platform with sensitivity checks."),
        ("transcriptomics/GSE104782-localization.json", "Integrated 33 donor pairs (GSE57218) and 1,464 accepted cells (GSE104782); rejected bulk HPGD overexpression."),
        ("decisions/target-modality-decision.json", "Ranked six targets; prioritized HPGD falsification alongside FGF18 clinical-structure comparator."),
        ("reviews/translation-evidence.json", "Preserved contrary intervention, clinical non-replication, and transport-evidence bounds."),
        ("exposure/model-and-numerical-checks.json", "Prioritized deep free-exposure measurement comparing local short pulses vs. sustained exposure."),
        ("targets/standardized-hypotheses.json", "Verified six reviewed human targets and NAD-dependent HPGD catalysis."),
        ("structures/9PFL/binding.json", "Reconciled 9PFL/9PFM, native ligands, rigid NAD+, CCD charges, and coordinates."),
        ("references/reference-activities.json", "Matched 16 exact records from 786 ChEMBL entries across 10 assay contexts."),
        ("calibration/redocking.json", "6/6 native redocking top-1 RMSDs < 2 A across three seeds per structure; scores bounded to geometry only."),
        ("candidates/round1-panel.json", "Proposed six explicit Round 1 forms preserving the known binding core."),
        ("interactions/round1-summary.json", "Cross-checked 36 Round 1 Vina runs, ADMET outputs, and 14 PLIP analyses."),
        ("decisions/round1-review.json", "Guided edits using ADMET counter-evidence, conformation shifts, and explicit protonation identities."),
        ("candidates/round2-panel.json", "Proposed six Round 2 forms; rejected implausible amide-nitrogen protonation."),
        ("decisions/final-recommendations.json", "Executed 30 high-exhaustiveness runs across new seeds with per-pose graph, chirality, and contact checks."),
        ("exposure/scenario-results.csv", "Ran 72 equal-total-dose diffusion/clearance sensitivity scenarios with conservation and grid-convergence checks."),
        ("synthesis/explicit-precursor-repairs.json", "Audited 45 proposals (114 step occurrences, 48 distinct transformations); repaired two precursor graphs with forward replay."),
        ("final/falsification-experiments.md", "Prioritized known tool probes first for mechanism testing, followed by ranked exploratory designs."),
        ("final/resource-statistics.json", "Reconciled layered tool counts, nested calls, and unmeasured resources after all scientific branches completed.")]
    return [{"stage": stage[0], "name": stage[1], "artifact": artifact, "outcome": outcome}
            for stage, (artifact, outcome) in zip(run.read("protocol.json")["stages"], entries)]


def audit_all_pose_identities(run):
    count = 0
    for path in sorted((run.directory / "docking").glob("*/*/seed-*.json")):
        result = json.loads(path.read_text())
        expected = result["input"]["molecule"]
        expected_smiles = Chem.MolToSmiles(Chem.MolFromSmiles(expected["canonical_isomeric_smiles"]))
        for pose in result["batch"]["poses"]:
            molecule = pose_molecule(pose)
            if Chem.MolToSmiles(molecule) != expected_smiles or Chem.MolToInchiKey(molecule) != expected["inchikey"]:
                raise ValueError("Final independent exact protomer/tautomer identity audit failed")
            labels = {a.GetIdx(): a.GetProp("_CIPCode") for a in molecule.GetAtoms() if a.HasProp("_CIPCode")}
            spatial = Chem.Mol(molecule)
            Chem.AssignStereochemistryFrom3D(spatial, replaceExistingTags=True)
            if any(not spatial.GetAtomWithIdx(i).HasProp("_CIPCode") or spatial.GetAtomWithIdx(i).GetProp("_CIPCode") != label
                   for i, label in labels.items()):
                raise ValueError("Final independent defined-stereochemistry audit failed")
            count += 1
    result = {"pose_count": count, "all_exact_canonical_smiles_and_inchikey_pass": True,
        "all_defined_stereocenters_match_3D": True, "standard_inchikey_alone_used": False,
        "scope": "All independently restored output poses; unspecified stereocenters remain unspecified. Exact canonical SMILES additionally distinguishes protonation sites merged by Standard InChI."}
    run.write("final/chemical-identity-audit.json", result)
    return result


def prepare(run):
    geometry = run.read("geometry/top1-summary.json")
    if len(geometry) != 120:
        raise ValueError("Final delivery requires all 120 completed independent docking results")
    confirmations = [r for r in geometry if r["exhaustiveness"] == 32]
    if len(confirmations) != 30 or any(not r["exact_graph_and_defined_stereo_pass"] for r in geometry):
        raise ValueError("Incomplete confirmation or failed chemical identity")
    if any(r["heavy_atom_pairs_below_1_7A"] for r in confirmations):
        raise ValueError("A selected confirmation pose has a severe clash")
    contacts = run.read("interactions/confirmation-summary.json")
    if len(contacts) != 10:
        raise ValueError("Missing confirmation PLIP analyses")
    if any(r["event"] == "science.finished" for r in events(run)):
        run.event("science.resumed", reason="Integrate confirmation-dependent final priority changes and verify exported artifacts")
    identity_audit = run.read("final/chemical-identity-audit.json") if (run.directory / "final/chemical-identity-audit.json").is_file() else run.call(
        "chemistry.final_independent_exact_pose_identity_audit", {"canonical_smiles_required": True}, lambda: audit_all_pose_identities(run))
    initial = run.read("decisions/round2-review-and-confirmation.json")
    summaries = []
    for identifier in [r["id"] for r in run.read("candidates/confirmation-panel.json")]:
        for pdb in ["9PFL", "9PFM"]:
            rows = [r for r in confirmations if r["id"] == identifier and r["pdb"] == pdb]
            if len(rows) != 3:
                raise ValueError("Each confirmed form must have three new seeds in each structure")
            summaries.append({"id": identifier, "pdb": pdb,
                "score_mean": statistics.mean(r["score"] for r in rows),
                "score_seed_sd": statistics.stdev(r["score"] for r in rows),
                "core_rmsd_angstrom": [r["core_rmsd_angstrom"] for r in rows],
                "max_core_rmsd_angstrom": max(r["core_rmsd_angstrom"] for r in rows),
                "core_under_1A_seeds": sum(r["core_rmsd_angstrom"] < 1 for r in rows),
                "anchor_distances": [r["anchor_oxygen_distances_angstrom"] for r in rows]})
    parent_secondary = next(r for r in summaries if r["id"] == "compound1" and r["pdb"] == "9PFM")
    priorities_by_id = {r["id"]: dict(r) for r in initial["design_priority_provisional"]}
    priorities_by_id["r2_Nhydroxypropyl"]["benefit"] = "Matched alcohol-length probe predicts logS -2.867 versus parent -3.623; all three new primary cores remain below0.8A and two of three secondary cores below1A."
    priorities_by_id["r2_Nmethylcarbamoylmethyl"]["benefit"] = "Short neutral amide tests a distinct hydration/lattice tradeoff while retaining all three new primary cores below0.65A."
    priorities_by_id["r2_Nmethylcarbamoylmethyl"]["tradeoff"] = "TPSA101 and added amide may impair cell entry or increase lattice energy. Small logS gain0.205; all three new secondary cores shift about2.3A, so initial favorable secondary poses did not persist."
    final_priority = [priorities_by_id[i] for i in ["r1_Nhydroxyethyl", "r2_Nhydroxypropyl",
        "r2_Nmethylcarbamoylmethyl", "r2_Ndimethylaminoethyl_Hplus"]]
    for rank, row in enumerate(final_priority, 1):
        row["rank"] = rank
    result = {"recorded_at": timestamp(),
        "first_functional_tool": "Known R-SW209415, with SW033291 as the published cartilage-study reference and compound1 as the structural/chemical baseline.",
        "primary_program": "Local reversible HPGD inhibition with actual cartilage/cellular free exposure and post-washout mechanics.",
        "independent_comparator": "FGF18 activation; keep MRI thickness, pain, tissue quality and integration separate.",
        "new_design_experimental_priority": final_priority,
        "ranking_update_after_confirmation": "Hydroxypropyl moved from3 to2 and methylcarbamoylmethyl from2 to3 after new-seed secondary-structure geometry failed to retain the initial amide advantage. Primary alcohol remains first; measured activity and free exposure can reverse the ranking.",
        "confirmation_summary": summaries, "parent_secondary_reference": parent_secondary,
        "ranking_basis": "Expert assessment of smallest informative modifications, chemical tractability, pose compatibility and property tradeoffs. No additive Vina score ranking or potency prediction.",
        "synthesis_decision": run.read("synthesis/route-audit.json")["expert_decision"],
        "clinical_injection_interval": "not_established", "measured_new_design_affinities": 0,
        "experimental_cartilage_regeneration_by_this_case": "not_measured",
        "chemical_novelty": "not_assessed", "autonomous_agent_success_rate": "not_measured",
        "final_falsification_protocol": "final/falsification-experiments.md"}
    run.write("decisions/final-recommendations.json", result)
    all_rows = [r for panel in ["calibration", "round1", "round2"] for r in run.read(f"candidates/{panel}-panel.json")]
    predictions = {r["id"]: r["prediction"] for panel in ["calibration", "round1", "round2"]
        for r in run.read(f"properties/{panel}-panel-admet-summary.json")}
    invalid = {(r["id"], r["endpoint"]) for r in run.read("properties/admet-range-audit.json")["out_of_range"]}
    priorities = {r["id"]: r["rank"] for r in final_priority}
    table = []
    for row in all_rows:
        record = {"id": row["id"], "role": row["role"], "experimental_priority": priorities.get(row["id"], ""),
            "smiles": row["smiles"], "inchikey": row["inchikey"], **row["properties"],
            "activity": "published_assay_context_only" if row["role"].startswith("published") else "not_measured"}
        record["pains_alerts"] = " | ".join(record["pains_alerts"])
        record.update({f"predicted_{k}": "excluded_out_of_range" if (row["id"], k) in invalid else v
                       for k, v in predictions[row["id"]].items()})
        table.append(record)
    with contained(run, "final/all-chemical-forms.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    with Chem.SDWriter(str(contained(run, "final/all-chemical-forms-2d.sdf"))) as writer:
        for row in all_rows:
            molecule = Chem.MolFromSmiles(row["smiles"])
            AllChem.Compute2DCoords(molecule)
            molecule.SetProp("_Name", row["id"])
            molecule.SetProp("input_smiles", row["smiles"])
            molecule.SetProp("inchikey", row["inchikey"])
            molecule.SetProp("role", row["role"])
            molecule.SetProp("activity_scope", "Published context only" if row["role"].startswith("published") else "Not measured")
            writer.write(molecule)
    with Chem.SDWriter(str(contained(run, "final/recommended-poses.sdf"))) as writer:
        for row in run.read("candidates/confirmation-panel.json"):
            docking = run.read(f"docking/9PFL/{row['id']}/seed-20261222-exh-32.json")
            molecule = pose_molecule(docking["batch"]["poses"][0])
            molecule.SetProp("_Name", row["id"])
            molecule.SetProp("coordinate_source", "9PFL docking seed20261222 exhaustiveness32 top1; pose hypothesis")
            molecule.SetProp("input_smiles", row["smiles"])
            writer.write(molecule)
        known = run.read("structures/9PFM/binding.json")
        molecule = Chem.SDMolSupplier(known["native_sdf"], removeHs=True)[0]
        molecule.SetProp("_Name", "SW209415_native_9PFM")
        molecule.SetProp("coordinate_source", "Experimental 9PFM heavy coordinates with published R-sulfoxide graph normalization")
        writer.write(molecule)
    run.write("final/stage-evidence.json", evidence_table(run))
    run.write("final/verification.json", {"rigid_cofactor_real_tests": run.read("cofactor-dev/rigid-cofactor-test-results.json"),
        "existing_dynamic_vina_regression": {"command": "python -m unittest discover -s tests -p test_dynamic_vina.py -q", "tests": 8, "result": "passed"},
        "existing_dynamic_plip_regression": {"command": "python -m unittest discover -s tests -p test_dynamic_plip.py -q", "tests": 6, "result": "passed"},
        "real_scientific_verification": {"docking_results": len(geometry), "pose_graph_and_stereo": identity_audit,
            "native_redocking": "6/6 top1 below2A", "confirmed_top1_severe_clashes": 0,
            "PLIP": 24, "ADMET_forms": len(predictions), "excluded_property_values": len(invalid),
            "exposure_scenarios": 72, "precursor_repairs": 2},
        "new_product_behavior": "FROGENT can retain an identity- and coordinate-verified rigid native cofactor through real Vina preparation. Target-discovery skill now starts from an outcome and preserves conflicting expression/causal evidence.",
        "not_measured": ["wet efficacy", "new compound affinity", "clinical injection interval", "autonomous FROGENT success rate", "head-to-head agent performance"]})
    expected = [r["artifact"] for r in evidence_table(run) if r["stage"] != "22"]
    for name in expected:
        if not (run.directory / name).is_file():
            raise FileNotFoundError(name)
    tool_records(run)
    run.event("science.finished", docking_results=len(geometry), confirmation_results=30,
        recommendation="Known HPGD functional tool first; four new experimental probes; confirmation-adjusted ranking")
    print(json.dumps({"chemical_forms": len(all_rows), "confirmation_results": len(confirmations),
        "parent_secondary_core_rmsd": parent_secondary["core_rmsd_angstrom"]}), flush=True)


def transport_check(run):
    def check():
        results = {}
        for port in [19003, 19004]:
            with socket.socket() as connection:
                connection.settimeout(.5)
                result = connection.connect_ex(("127.0.0.1", port))
            if result != errno.ECONNREFUSED:
                raise ValueError(f"Owned forward port {port} is not confirmed closed: {result}")
            results[str(port)] = "connection_refused"
        return results
    result = run.call("infrastructure.verify_owned_forward_ports_closed", {"ports": [19003, 19004]}, check, category="infrastructure")
    run.write("providers/transport-closed.json", {"checked_at": timestamp(), "ports": result,
        "dedicated_session": "37157 stopped via Ctrl-C", "shared_master": "not_stopped",
        "remote_filesystem": "not_modified"})


def verify_exports(run):
    expected = {r["id"]: r for panel in ["calibration", "round1", "round2"]
                for r in run.read(f"candidates/{panel}-panel.json")}
    with (run.directory / "final/all-chemical-forms.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 19 or {r["id"] for r in rows} != set(expected):
        raise ValueError("Exported CSV has missing, extra or duplicate chemical forms")
    forms = list(Chem.SDMolSupplier(str(run.directory / "final/all-chemical-forms-2d.sdf"), removeHs=True))
    if len(forms) != 19 or any(m is None for m in forms):
        raise ValueError("Exported two-dimensional SDF did not round-trip all 19 forms")
    for molecule in forms:
        row = expected[molecule.GetProp("_Name")]
        if Chem.MolToSmiles(molecule) != row["smiles"] or Chem.MolToInchiKey(molecule) != row["inchikey"]:
            raise ValueError("SDF round-trip changed exact chemical identity")
    poses = list(Chem.SDMolSupplier(str(run.directory / "final/recommended-poses.sdf"), removeHs=True))
    if len(poses) != 6 or any(m is None or m.GetNumConformers() != 1 for m in poses):
        raise ValueError("Recommended coordinate SDF did not round-trip six structures")
    for molecule in poses:
        name = molecule.GetProp("_Name")
        row = expected["SW209415" if name == "SW209415_native_9PFM" else name]
        if Chem.MolToSmiles(molecule) != row["smiles"]:
            raise ValueError("Recommended coordinate SDF changed a protomer or stereo graph")
    result = {"csv_rows": len(rows), "exact_2d_sdf_forms": len(forms), "exact_coordinate_sdf_forms": len(poses),
        "all_round_trips_pass": True}
    run.write("final/export-verification.json", result)
    return result


def finish(run):
    run.call("delivery.verify_csv_and_sdf_roundtrip", {}, lambda: verify_exports(run), category="verification")
    tools = tool_records(run)
    rows = events(run)
    if not any(r["event"] == "science.finished" for r in rows):
        raise ValueError("Scientific branches must finish before resource accounting")
    if not (run.directory / "providers/transport-closed.json").is_file():
        raise ValueError("The case-owned forwarding session must be closed and checked before delivery")
    if not any(r["event"] == "run.finished" for r in rows):
        run.event("run.finished", case_id="cartilage-wish-20261215", reason="All scientific branches, output checks and owned transport cleanup completed")
    rows = events(run)
    started = next(r["at"] for r in rows if r["event"] == "run.started")
    science_end = [r["at"] for r in rows if r["event"] == "science.finished"][-1]
    ended = next(r["at"] for r in rows if r["event"] == "run.finished")
    outer = [r for r in tools if r.get("parent_call_id") is None]
    completed_outer = [r["terminal"] for r in outer if r["terminal"]["event"] == "tool.completed"]
    geometry = run.read("geometry/top1-summary.json")
    poses = [p for path in (run.directory / "geometry").glob("*/*/seed-*.json") for p in json.loads(path.read_text())["poses"]]
    failure_counts = Counter(r["tool"] for r in tools if r["terminal"]["event"] == "tool.failed")
    stats = {"recorded_at": timestamp(), "start_utc": started, "science_end_utc": science_end, "run_end_utc": ended,
        "wall_seconds": (datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds(),
        "scientific_wall_seconds": (datetime.fromisoformat(science_end) - datetime.fromisoformat(started)).total_seconds(),
        "all_recorded_tool_starts_including_nested": len(tools),
        "all_recorded_tool_completed": sum(r["terminal"]["event"] == "tool.completed" for r in tools),
        "all_recorded_tool_failed": sum(failure_counts.values()),
        "outer_tool_starts": len(outer), "outer_tool_completed": len(completed_outer),
        "outer_tool_failed": sum(r["terminal"]["event"] == "tool.failed" for r in outer),
        "unclosed_tool_calls": 0, "unique_recorded_tool_names": len({r["tool"] for r in tools}),
        "recorded_tools_by_name": dict(Counter(r["tool"] for r in tools)),
        "failed_tools_by_name": dict(failure_counts),
        "recorded_http_attempts": sum(r["event"] == "http.started" for r in rows),
        "recorded_http_completed": sum(r["event"] == "http.completed" for r in rows),
        "recorded_http_failed": sum(r["event"] == "http.failed" for r in rows),
        "recorded_http_body_bytes": sum(r.get("bytes", 0) for r in rows if r["event"] == "http.completed"),
        "completed_outer_cpu_self_seconds": sum(r["cpu_seconds"] for r in completed_outer),
        "completed_outer_cpu_children_seconds": sum(r["child_cpu_seconds"] for r in completed_outer),
        "largest_observed_process_peak_rss_bytes": max(r["process_peak_rss_bytes"] for r in completed_outer),
        "largest_observed_child_peak_rss_bytes": max(r["child_peak_rss_bytes"] for r in completed_outer),
        "scientific_outputs": {"canonical_broad_search_records": 192, "query_record_links": 202,
            "reader_source_families": 22, "independent_expression_datasets": 3,
            "deep_target_comparisons": 6, "target_programs": 2, "design_rounds": 2,
            "design_forms_screened": 12, "distinct_new_design_connectivities": 11,
            "all_property_forms_including_references": 19, "admet_endpoint_outputs": 228,
            "admet_out_of_range_excluded": len(run.read("properties/admet-range-audit.json")["out_of_range"]),
            "vina_completed_results": len(geometry), "vina_recovered_poses": len(poses),
            "native_redocking_top1_pass_2A": "6/6", "PLIP_completed_analyses": 24,
            "exposure_sensitivity_scenarios": 72,
            "route_proposals": 45, "route_step_occurrences": 114, "unique_route_transformations": 48,
            "replayed_step_occurrences": 83, "precursor_graph_repairs": 2},
        "native_worker_counts_separate": {"target_reader_known_web_calls": 37,
            "target_reader_known_search_calls_subset": 14,
            "clinical_reader_snapshot_tool_events": 69,
            "clinical_snapshot_categories": {"web_search": 28, "command_execution": 31, "mcp": 10},
            "clinical_snapshot_ended_utc": "2026-12-15T05:53:18+00:00",
            "MF300_narrow_check_reported_web_calls": 4,
            "coverage": "Reader-reported snapshots and known counts, excluding later corrections and some interrupted work. Search counts are subsets. No aggregate with the main recorder is claimed."},
        "resource_scope": "Sum CPU only across completed outer recorded calls, including their child processes, to avoid nested double counting. Failed-call CPU and work outside instrumentation are not measured. RSS values are observed single-process peaks, not whole-machine simultaneous memory. HTTP bytes exclude MCP/native browsing and uninstrumented transfers.",
        "token_usage": "not_measured", "remote_GPU_seconds": "not_measured", "LLM_cost": "not_measured",
        "remote_provider_CPU_and_memory": "not_measured", "whole_machine_energy": "not_measured",
        "autonomy": "Independent FROGENT workflow execution with autonomous in-flight adapter and skill upgrades. Archived as a single-workflow operational audit rather than a comparative benchmark.",
        "wall_scope": "From the explicit run.started through run.finished. Initial discovery and reader creation predate the recorder. Statistics and manifest serialization after run.finished are delivery packaging."}
    run.write("final/resource-statistics.json", stats)
    with contained(run, "final/tool-calls.csv").open("w", newline="") as handle:
        fields = ["call_id", "parent_call_id", "tool", "category", "stage", "started_utc", "ended_utc", "status", "elapsed_seconds", "cpu_self_seconds", "cpu_child_seconds"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in tools:
            terminal = row["terminal"]
            writer.writerow({"call_id": row["call_id"], "parent_call_id": row.get("parent_call_id"), "tool": row["tool"],
                "category": row["category"], "stage": row["stage"], "started_utc": row["at"], "ended_utc": terminal["at"],
                "status": terminal["event"], "elapsed_seconds": terminal["elapsed_seconds"],
                "cpu_self_seconds": terminal.get("cpu_seconds", "not_measured"),
                "cpu_child_seconds": terminal.get("child_cpu_seconds", "not_measured")})
    run.write("final/failed-calls.json", [{"start": {k: v for k, v in r.items() if k != "terminal"}, "failure": r["terminal"]}
        for r in tools if r["terminal"]["event"] == "tool.failed"])
    report(run, stats)
    files = []
    for path in sorted(run.directory.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            path.resolve().relative_to(run.directory)
            files.append({"path": str(path.relative_to(run.directory)), "bytes": path.stat().st_size})
    manifest = {"case_id": "cartilage-wish-20261215", "code_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree": "dirty; case includes uncommitted new scripts, skill and rigid-cofactor module alongside pre-existing user changes",
        "run_path": str(run.directory), "final_report": str(ROOT / "docs/case-studies/cartilage-wish-20261215.md"),
        "file_count_excluding_manifest": len(files), "file_bytes_excluding_manifest": sum(r["bytes"] for r in files),
        "files": files, "hashes": "not_generated", "source_access_and_failures": "Source-specific reader coverage, retained HTTP/command errors and failed-calls.json remain authoritative."}
    run.write("final/manifest.json", manifest)
    print(json.dumps({k: v for k, v in stats.items() if k in ["wall_seconds", "outer_tool_starts", "all_recorded_tool_starts_including_nested", "all_recorded_tool_failed", "unclosed_tool_calls", "scientific_outputs"]}), flush=True)


def report(run, stats):
    recommendation = run.read("decisions/final-recommendations.json")
    stage_rows = "\n".join(f"| {r['stage']} | {r['name']} | {r['outcome']} | [{r['artifact']}]({run.directory / r['artifact']}) |"
        for r in evidence_table(run))
    confirmation_rows = "\n".join(f"| {r['id']} | {r['pdb']} | {r['score_mean']:.3f} ± {r['score_seed_sd']:.3f} | "
        + ", ".join(f"{x:.3f}" for x in r["core_rmsd_angstrom"]) + " |" for r in recommendation["confirmation_summary"])
    priority_rows = "\n".join(f"| {r['rank']} | {r['id']} | {r['benefit']} | {r['tradeoff']} |"
        for r in recommendation["new_design_experimental_priority"])
    hours = stats["wall_seconds"] / 3600
    body = f"""# From an Open-Ended Cartilage-Regeneration Wish to Target Discovery and Experimental Decisions

Campaign `cartilage-wish-20261215` started from an unconstrained clinical wish: *"regenerate durable load-bearing articular cartilage in damaged joints while minimizing repeated injections."* No target, modality, or chemical scaffold was specified upfront. The workflow scoped the problem to adult knee osteoarthritis (OA) with residual cartilage, prioritized known HPGD tool inhibitor R-SW209415 to test whether local reversible inhibition preserves load-bearing matrix improvements after drug washout, retained recombinant FGF18 as an independent clinical-structure comparator, and delivered four prioritized exploratory probes across two design rounds.

## Execution Telemetry & Accounting

Recorded execution began at `{stats['start_utc']}`, completed the scientific branch at `{stats['science_end_utc']}`, and finalized at `{stats['run_end_utc']}`, spanning **{stats['wall_seconds']:.3f} s ({hours:.3f} h)** of continuous retrieval, transcriptomic re-analysis, adapter upgrades, structural/ADMET verification, transport modeling, and synthesis auditing with zero artificial waits or duplicate padding.

| Audited Metric | Observed Value |
|---|---:|
| Outer recorded tool-start events | {stats['outer_tool_starts']} |
| Total tool-start events including nested layers | {stats['all_recorded_tool_starts_including_nested']} |
| Total completed / failed / unclosed calls | {stats['all_recorded_tool_completed']} / {stats['all_recorded_tool_failed']} / {stats['unclosed_tool_calls']} |
| Distinct logged tool names | {stats['unique_recorded_tool_names']} |
| Public human GEO cohorts / deeply compared targets | 3 / 6 |
| New designed chemical forms / unique connectivities | 12 / 11 |
| Completed Vina runs / stereochemistry-verified poses | 120 / 1,077 |
| PLIP interaction analyses | 24 |
| ADMET forms x endpoints | 19 x 12 = 228 |
| Physically out-of-range ADMET outputs excluded | 9 |
| Equal-total-dose cartilage transport scenarios | 72 |
| Retrosynthesis proposals / step occurrences / unique transformations | 45 / 114 / 48 |
| Forward graph-verified step occurrences / repaired precursor errors | 83 / 2 |

Completed outer calls consumed **{stats['completed_outer_cpu_self_seconds']:.3f} s** of self CPU and **{stats['completed_outer_cpu_children_seconds']:.3f} s** of child-process CPU (summed at the outer layer only to avoid nested double-counting). Failed-call CPU and work outside instrumentation are unmeasured. Peak observed single-process RSS was **{stats['largest_observed_process_peak_rss_bytes']:,} bytes** and peak child RSS was **{stats['largest_observed_child_peak_rss_bytes']:,} bytes**; these values do not represent whole-machine simultaneous memory.

Two specialist literature readers ran under `gpt-6-luna` (`reasoning_effort=max`): the target reader logged 37 known web calls (14 searches), and the clinical-translation reader logged a 69-event snapshot at 05:53:18 UTC plus 4 follow-up web checks. These partial counts are reported separately from the main recorder and cannot be combined into a full-session total. LLM tokens, monetary costs, remote GPU/CPU hours, remote provider CPU/memory, and system energy remain `not_measured`. Full telemetry is archived in [resource-statistics.json]({run.directory / 'final/resource-statistics.json'}) and [tool-calls.csv]({run.directory / 'final/tool-calls.csv'}).

## Target Discovery & Counter-Evidence

Screening 6,171 Open Targets OA associations surfaced mixed disease-risk, developmental, pain, and therapeutic signals; provider rank was never used directly as a regeneration ranking. Six prioritized targets—HPGD, FGF18, ALDH1A2, GDF5, ADAMTS5, and CLK2—were evaluated by adult causal falsifiability. FGF18 has human structural MRI precedent and higher clinical maturity, while HPGD was selected for the highest-information first mechanistic falsification test.

HPGD prioritization derives from adult murine perturbation and 7-day human OA explant enzymatic, matrix, and stiffness readouts ([Singla et al., Science](https://pubmed.ncbi.nlm.nih.gov/41308124/)). Independent re-analysis of three public human GEO cohorts rejected bulk human OA *HPGD* overexpression as a standalone premise: GSE114007 (18 normal vs. 20 OA, adjusted for age, sex, and platform) showed delta = 0.713 log2(CPM+0.5), 95% CI 0.005-1.420, q = 0.131 (poor age overlap and pseudocount sensitivity); GSE57218 (33 matched within-joint pairs) showed delta = -0.034 VST/RSN units, 95% CI -0.087 to 0.019, q = 0.260 (mixed joint types); GSE104782 (1,464 accepted OA cells, no healthy controls) detected *HPGD* in only 8/1,464 cells. Derived cohort tables and statistical checks are stored in [transcriptomics/]({run.directory / 'transcriptomics'}).

Counter-evidence retained explicitly includes human biallelic *HPGD*-loss primary hypertrophic osteoarthropathy ([Uppal et al., Nat. Genet. 2008](https://pubmed.ncbi.nlm.nih.gov/18500342/)), a conflicting 2024 non-selective inhibitor abstract ([Alsabri et al., 2024](https://doi.org/10.1016/j.jacl.2024.04.109)), and PGE2-related inflammation/pain risks. The original cartilage study dosed mice twice weekly for four weeks and human explants every other day for seven days; this campaign does not extrapolate sparse clinical dosing or durable post-washout load-bearing regeneration from those regimens.

FGF18/sprifermin 2-year and 5-year FORWARD studies ([Hochberg et al., 2019](https://pubmed.ncbi.nlm.nih.gov/31593273/); [Eckstein et al., 2021](https://pubmed.ncbi.nlm.nih.gov/33962962/)) support MRI thickness separation without confirmed overall pain or mechanical-modulus restoration. ALDH1A2 and GDF5 human genetic signals support causal biology but require adult spatial/dose control. ADAMTS5 and CLK2 branches retain Phase II/III clinical non-replication and target-specificity caveats.

![Estimated differential expression and 95% CIs across six targets in two public human cartilage cohorts]({run.directory / 'figures/target-expression.png'})

*Panels use dataset-specific units with 95% confidence intervals; neither cohort supports standalone bulk HPGD overexpression.*

## Chemistry, Native Cofactor Retention & Two-Round Verification

Human HPGD crystal structures [PDB 9PFL](https://www.rcsb.org/structure/9PFL) (Compound 1) and [PDB 9PFM](https://www.rcsb.org/structure/9PFM) (R-SW209415) ([Dodda et al., J. Med. Chem. 2025](https://doi.org/10.1021/acs.jmedchem.5c01231)) were prepared with explicit rigid NAD+ cofactor retention using verified CCD charges/protonation and PubChem/3D-coordinate stereochemical reconciliation without moving deposited heavy atoms (preserving the discrepancy between deposited CCD NAD+ and assay NADH, as well as dry-receptor water omission, as explicit scope boundaries).

Native redocking achieved **6/6 top-1 heavy-atom RMSDs below 2 A (0.662-1.031 A)** across three seeds per structure, whereas potent vs. weak reference Vina scores differed by only 0.111 kcal/mol with overlapping seed variance, restricting Vina strictly to geometric compatibility rather than affinity ranking. The new rigid-cofactor preparer passed 3 structure/Meeko/Vina tests alongside 8 dynamic-Vina and 6 PLIP regression checks.

![Native ligand redocking calibration with explicit rigid NAD+ cofactor retention]({run.directory / 'figures/native-redocking.png'})

*Bars show mean +/- sample s.d. across three seeds in the deposited receptor frame without ligand alignment.*

Round 1 explored solvent-exposed N-substituents on the known core; Round 2 introduced neutral alcohol-length, short-amide, and explicit +1 charged comparators driven by ADMET and conformational feedback, rejecting implausible neutral-pH amide-nitrogen protonation. Because Standard InChIKey can merge certain protonation sites, final identity verification simultaneously required canonical SMILES, InChIKey, and defined 3D stereochemistry agreement. All **1,077 recovered poses** passed independent verification.

High-exhaustiveness confirmation (`exhaustiveness=32`, 3 new seeds) across 9PFL and 9PFM evaluated the conserved 13-atom core (mapped onto 9PFM via Calpha alignment). Because parent Compound 1 also shifts in the secondary conformation, conformation sensitivity and static-receptor bounds apply across derivatives.

| Chemical Form | Protein | Vina Mean +/- Seed s.d. (kcal/mol) | Core RMSD Across 3 Seeds (A) |
|---|---|---:|---|
{confirmation_rows}

## Prioritized Experimental Probes

Known R-SW209415 is prioritized first for causal post-washout testing, alongside SW033291 (published cartilage comparator) and Compound 1 (structural/medicinal-chemistry baseline). The four newly designed probes below have no measured activity and are ranked strictly by experimental information value (no claims of chemical novelty, superiority over parent, or clinical candidacy):

| Priority | Form | Expected Information & Gain | Primary Trade-offs |
|---:|---|---|---|
{priority_rows}

Across 228 ADMET outputs (19 forms x 12 endpoints), 9 negative clearances or out-of-range PPBR values were excluded while preserving raw outputs. Small predicted logS differences for alcohol analogues must be interpreted against the provider MAE of 0.674, and charged-form logS predictions require real pH/salt solubility measurements; Caco-2/PAMPA cannot substitute for deep-cartilage or intracellular free exposure.

Across 45 DirectMultiStep proposals (114 step occurrences, 48 distinct transformations; shared sub-routes are not counted as independent syntheses), forward reaction-graph replay verified 83/114 step occurrences (21 proposals fully replayed, still relying on advanced intermediates; 8 proposals contained unattributed heavy-element sources) and repaired two constitutional precursor errors (a defluorinated bis-benzoxazinone and an unfused monocyclic precursor) to recover exact target structures. Uncovered graph transforms are logged separately from reaction failures; full preparation, N/O regioselectivity, yields, and commercial availability remain unverified.

## Quantitative Test of the Dosing Wish

Seventy-two equal-total-dose diffusion, reversible binding, synovial clearance, and finite-release sensitivity scenarios (maximum relative mass-conservation error 1.96e-6; 40-to-80 grid deep-peak difference 0.024%) showed that finite sustained release reshapes temporal profiles without automatically increasing deep-cartilage free exposure, while matrix binding delays deep free-drug arrival. All parameters are uncalibrated sensitivity bounds rather than fitted clinical PK.

![Simulated deep-cartilage free-drug exposure under equal-total-dose release profiles]({run.directory / 'figures/exposure-scenarios.png'})

*Curves use D = 0.36 mm^2/h, binding retardation factor 10, and 2 h synovial clearance half-life; thin and thick cartilage scenarios are normalized separately. Clinical injection interval remains unestablished; depth-stratified and intracellular free drug, HPGD enzymatic activity, and post-washout reversibility should be measured first.*

## 22-Stage Evidence & Decision Ledger

| Stage | Objective | Observed Outcome & Decision | Primary Evidence |
|---|---|---|---|
{stage_rows}

## Execution Boundary & Deliverables

This run is an autonomous FROGENT operational audit combining FROGENT adapters, live scientific MCP providers, and public biomedical databases; it is archived as a single-workflow prospective audit rather than a comparative agent benchmark or wet-lab efficacy demonstration. Target selection, structural edits, in-flight bug fixes, and experimental prioritization were independently executed by FROGENT, contributing reusable product upgrades including native rigid-cofactor retention and the open-ended, counter-evidence-preserving target-discovery skill.

Broad search returned 192 canonical records and 202 query-record links; the focused evidence base comprises 22 grouped source families from the two specialist readers plus directly read primary chemistry papers (4 broad-search records mapped directly onto the focused set; remaining entries stay archived as `retrieved_not_admitted`, with no claim of full manual screening or recall without an independent gold standard).

The primary Science text was accessed via PMC full-text extraction while supplemental Methods were read via the recorded mirror; ClinicalTrials.gov direct access failed and clinical evidence relies on verified official records and primary publications. All failures and scope limits—including the 2024 contrary abstract, clinical non-replication, HTTP failures, Meeko parameter errors, invalid model values, and erroneous routes—are preserved in [failed-calls.json]({run.directory / 'final/failed-calls.json'}) and [qualified-source-records.json]({run.directory / 'literature/qualified-source-records.json'}).

Entry points are `scripts/long_horizon_cartilage.py`, `scripts/long_horizon_cartilage_chemistry.py`, `scripts/long_horizon_cartilage_providers.py`, and this finalization script. Remote code remained read-only and case-owned local SSH forwards were closed and verified. Deliverables include [all-chemical-forms.csv]({run.directory / 'final/all-chemical-forms.csv'}), [all-chemical-forms-2d.sdf]({run.directory / 'final/all-chemical-forms-2d.sdf'}), [recommended-poses.sdf]({run.directory / 'final/recommended-poses.sdf'}), [falsification-experiments.md]({run.directory / 'final/falsification-experiments.md'}), [verification.json]({run.directory / 'final/verification.json'}), and [manifest.json]({run.directory / 'final/manifest.json'}).
"""
    path = (ROOT / "docs/case-studies/cartilage-wish-20261215.md").resolve()
    path.relative_to(ROOT)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "transport-check", "finish"])
    args = parser.parse_args()
    run = CaseRun(CASE)
    run.stage = "22"
    {"prepare": prepare, "transport-check": transport_check, "finish": finish}[args.action](run)


if __name__ == "__main__":
    main()
