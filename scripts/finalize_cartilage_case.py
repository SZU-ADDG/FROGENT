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
        ("protocol.json", "将愿望限定为成人 OA、停药后承重基质与减少给药偏好。"),
        ("protocol.json", "限定残留软骨患者；分别评价疼痛、功能、滑膜与骨。"),
        ("targets/open-targets-ranked.json", "6171 个疾病关联用于发现候选；保留提供方顺序。"),
        ("reviews/target-evidence.json", "独立核查人类遗传与成年期干预方向。"),
        ("transcriptomics/GSE114007-analysis.json", "18 正常与20 OA，校正年龄、性别、平台并做敏感性分析。"),
        ("transcriptomics/GSE104782-localization.json", "结合33对供者内比较与1464个接受细胞；不支持稳健HPGD过表达结论。"),
        ("decisions/target-modality-decision.json", "六靶点排序；HPGD机制实验与FGF18临床结构比较方案。"),
        ("reviews/translation-evidence.json", "保留相反干预、临床阴性及运输证据范围。"),
        ("exposure/model-and-numerical-checks.json", "先测游离深层暴露；局部短脉冲与重复暴露比较。"),
        ("targets/standardized-hypotheses.json", "六个reviewed人蛋白身份与HPGD NAD依赖机制。"),
        ("structures/9PFL/binding.json", "9PFL/9PFM、原生配体、NAD、CCD电荷及坐标核查。"),
        ("references/reference-activities.json", "786条活动记录中精确匹配16条，保留10种assay上下文。"),
        ("calibration/redocking.json", "两结构各三种子原生配体首位RMSD均低于2Å；打分不作活性判别器。"),
        ("candidates/round1-panel.json", "六个明确第一轮设计形式，保持已知结合母核。"),
        ("interactions/round1-summary.json", "36次第一轮对接、性质与14份PLIP结果交叉验证。"),
        ("decisions/round1-review.json", "由性质反证、构象差异和具体质子化身份决定修改。"),
        ("candidates/round2-panel.json", "六个第二轮形式；排除不合理酰胺氮质子化。"),
        ("decisions/final-recommendations.json", "30次新种子、更高搜索强度复核；逐姿态图、手性、接触核查。"),
        ("exposure/scenario-results.csv", "72项等总剂量扩散/清除敏感性情景，含守恒与网格收敛检查。"),
        ("synthesis/explicit-precursor-repairs.json", "45条提案、114步次、48种独立变换；修正两处具体前体图并正向复算。"),
        ("final/falsification-experiments.md", "先用已知工具化合物检验机制；新设计按实验信息价值排序。"),
        ("final/resource-statistics.json", "全部科研结束后按事件边界统计，分开嵌套调用及未测资源。")]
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
        "autonomy": "Codex-supervised FROGENT adapters and scientific judgment; adapters and skill were improved during the case. No untouched-agent autonomy or comparative benchmark success-rate claim.",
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
    body = f"""# 从软骨再生愿望到靶点发现与实验决策

案例 `cartilage-wish-20261215` 从“让受损关节重新长出有承重能力的软骨，尽量减少反复注射”开始。起始时靶点、干预方式和化合物均未指定；本案例选择成人膝关节 OA 及残留软骨作为可检验范围。最终优先使用已知 R-SW209415 等 HPGD 工具化合物，检验局部、可逆抑制能否在洗脱后维持承重基质改善，同时将 FGF18 作为具有临床结构证据的独立比较方案。两轮新分子设计保留四个按实验信息价值排序的探针。

## 实际执行与统计

记录开始于 `{stats['start_utc']}`，科研分支结束于 `{stats['science_end_utc']}`，任务结束于 `{stats['run_end_utc']}`。记录区间为 **{stats['wall_seconds']:.3f} 秒（{hours:.3f} 小时）**，包含实际检索、数据分析、代码修复、验证与科学判断；没有为增加时长而加入等待或重复实验。

| 统计项目 | 实际结果 |
|---|---:|
| 外层工具开始事件 | {stats['outer_tool_starts']} |
| 含嵌套层的全部工具开始事件 | {stats['all_recorded_tool_starts_including_nested']} |
| 全部完成 / 失败 / 未闭合调用 | {stats['all_recorded_tool_completed']} / {stats['all_recorded_tool_failed']} / {stats['unclosed_tool_calls']} |
| 不同记录工具名称 | {stats['unique_recorded_tool_names']} |
| 独立公开表达数据集 / 深度比较靶点 | 3 / 6 |
| 新设计形式 / 不同新设计连接结构 | 12 / 11 |
| 完成的 Vina 结果 / 恢复并核查的姿态 | 120 / 1,077 |
| PLIP 分析 | 24 |
| ADMET 形式 × 端点 | 19 × 12 = 228 |
| 排除的物理范围无效性质输出 | 9 |
| 等总剂量运输敏感性情景 | 72 |
| 合成路线提案 / 步骤出现次数 / 不同变换 | 45 / 114 / 48 |
| 限定变换精确恢复步骤次数 / 具体前体修正 | 83 / 2 |

完成的外层调用记录了自身 CPU **{stats['completed_outer_cpu_self_seconds']:.3f} 秒**和子进程 CPU **{stats['completed_outer_cpu_children_seconds']:.3f} 秒**。只累加外层调用，避免嵌套计算重复。失败调用及记录外工作的 CPU 未测量。观察到的单个进程最大 RSS 为 **{stats['largest_observed_process_peak_rss_bytes']:,} 字节**，子进程最大 RSS 为 **{stats['largest_observed_child_peak_rss_bytes']:,} 字节**；这些数值不能作为全机并发内存。

两个文献 reader 使用明确配置的 `gpt-6-luna/max`。靶点 reader 已知 37 次网页调用，其中 14 次检索；临床 reader 的 05:53:18 UTC 快照记录 69 次工具事件，后续窄查另报告 4 次网页调用。这些部分统计与主 recorder 分开，不能合并为完整会话总次数。Token、LLM 费用、远端 GPU 时间、远端 provider 的 CPU/内存及整机能耗均为 `not_measured`。完整定义与逐次记录见 [resource-statistics.json]({run.directory / 'final/resource-statistics.json'})、[tool-calls.csv]({run.directory / 'final/tool-calls.csv'})。

## 靶点发现与反证

Open Targets 的 6,171 个 OA 关联用于候选发现，其中混合疾病风险、发育、疼痛与既有治疗信息。提供方顺序没有直接充当再生靶点排序。最终比较 HPGD、FGF18、ALDH1A2、GDF5、ADAMTS5 和 CLK2，并按成人修复机制的可证伪性作出实验优先级判断。FGF18 具有人体结构终点证据，临床成熟度高于新 HPGD 再生假设；HPGD 被选为本案例最先进行的机制证伪实验。

HPGD 优先级来自成年小鼠干预及七日人 OA 外植体的酶活、基质与硬度读数。[Science 原始研究](https://pubmed.ncbi.nlm.nih.gov/41308124/) 公开表达数据没有提供稳健过表达复现：GSE114007 的 18 正常/20 OA 在年龄、性别、平台校正后，HPGD 差异为 0.713 log2(CPM+0.5)，95%CI 0.005–1.420，选择基因族 q=0.131；年龄重叠不足且伪计数敏感。GSE57218 的 33 对同关节组织中 HPGD 差异为 −0.034 VST/RSN 单位，95%CI −0.087–0.019，q=0.260；关节类型混合，不能全部标为膝关节。GSE104782 的 1,464 个接受细胞中仅 8 个检出 HPGD，且没有正常对照，只能用于定位和技术检出范围判断。计算方法和逐基因结果见[独立分析目录]({run.directory / 'transcriptomics'})。

HPGD 终身双等位基因缺失的人类骨关节表型、2024 年低选择性抑制剂摘要中的相反结果，以及 PGE2 相关炎症/痛敏问题均保留。原始软骨研究的小鼠局部方案每周两次、连续四周；人外植体连续七日、隔日补药。本案例没有据此推断稀疏注射或停药后长期承重修复。[人类 HPGD 缺失研究](https://pubmed.ncbi.nlm.nih.gov/18500342/)、[相反干预摘要](https://doi.org/10.1016/j.jacl.2024.04.109)

FGF18/sprifermin 的 FORWARD 研究支持持续到五年的 MRI 厚度差异，总体疼痛分离与材料力学恢复仍需分别评价。ALDH1A2 与 GDF5 的遗传优先级支持疾病因果机制，治疗方向还需要成年组织的剂量和空间控制。ADAMTS5 与 CLK2 分支保留临床阴性和靶点特异性问题，未将一个多靶点化合物的结果直接推广为所有干预方式的结论。[FORWARD 二年研究](https://pubmed.ncbi.nlm.nih.gov/31593273/)、[五年随访](https://pubmed.ncbi.nlm.nih.gov/33962962/)

![六靶点在两个公开数据集中的估计差异及95%区间]({run.directory / 'figures/target-expression.png'})

图中两个面板使用不同单位。误差线为各分析的 95% 区间，年龄混杂、供者配对及多重比较范围见原始分析文件。两种分析均不支持将 HPGD 过表达作为本案例的独立结论。

## 化学、结构与两轮验证

采用人 HPGD 的 9PFL/9PFM 实验结构，分别核对化合物 1、R-SW209415、NAD、CCD 图与原始坐标。9PFM 的 SWL 沉积表示与发表的 R-sulfoxide 不同，使用 PubChem 精确身份恢复键级/电荷，并由原有三维坐标独立核对手性；没有移动沉积重原子。NAD 按官方 CCD 的明确电荷和质子化图保留，论文 NADH 孵育与沉积 NAD 状态的差异进入限制条件。水分子移除的对接不能用于水置换自由能判断。[9PFL](https://www.rcsb.org/structure/9PFL)、[9PFM](https://www.rcsb.org/structure/9PFM)、[结构与药化原始论文](https://doi.org/10.1021/acs.jmedchem.5c01231)

两结构各三个种子的原生配体首位 RMSD 为 **0.662–1.031 Å**，均达到预定 2 Å 门槛。已知强弱配对的平均 Vina 分差只有 0.111 kcal/mol，种子波动重叠；后续只将其用于几何兼容性。没有把分数转换为亲和力。保留 NAD 的新 preparer 通过 3 项真实结构/Meeko/Vina 测试，既有 dynamic Vina 与 PLIP 分别通过 8 项和 6 项回归检查。

![保留NAD的原生配体重对接校准]({run.directory / 'figures/native-redocking.png'})

柱形为三个种子的均值，误差线为种子间样本 SD，范围反映搜索随机性。RMSD 在沉积蛋白坐标系中计算，没有对配体拟合。

第一轮改变已知结构的溶剂侧 N 取代基；第二轮依据真实性质输出、构象分歧及离子化问题生成短酰胺、醇链长度和带电比较方案。标准 InChIKey 会合并部分质子化位置，最终身份检查因此同时要求规范 SMILES、InChIKey 和指定三维手性一致。近中性 pH 下不合理的酰胺氮质子化没有进入选择。所有 **1,077 个**恢复姿态通过独立终检。

高强度复核使用两个结构、三个新种子和 exhaustiveness=32。下表中的 Vina 数值只用于复查搜索结果，核心 RMSD 使用保留的 13 原子骨架；9PFM 的参照由同源蛋白 Cα 配准转移。已知母体在第二构象中也出现偏移，构象差异与静态模型限制会影响所有衍生物。

| 结构形式 | 蛋白 | Vina均值 ± 种子SD，kcal/mol | 三个种子的核心RMSD，Å |
|---|---|---:|---|
{confirmation_rows}

## 后续实验探针优先级

已知 R-SW209415 优先承担功能因果检验，SW033291 用于接近已发表软骨研究的比较，化合物 1 保持结构和药化基线。以下四项是尚无实测活性的新设计探针；不作化学新颖性、优于母体或候选药物成立的结论。

| 优先级 | 结构形式 | 预期信息与收益 | 主要代价 |
|---:|---|---|---|
{priority_rows}

19 种明确形式的 228 项 ADMET 输出中，9 项负清除率或超范围蛋白结合率被排除，原值保留。醇侧链的小幅 logS 差异需结合 provider 的 0.674 MAE；带电结构的较高预测 logS 需要真实 pH/盐型与溶解度测量。Caco2/PAMPA 不能替代软骨深层或细胞内游离暴露。

两种合成 provider 的 45 条提案共享步骤，包含 48 种不同变换。83/114 步次由明确的反应图变换精确恢复，21 条提案的所有已列步骤均可恢复，但仍依赖复杂高级中间体。8 条提案存在未列明重元素来源。对错误的无氟双苯并噁嗪酮前体、以及缺少稠合环原子的单环前体分别作出具体修正，两项正向图重建均恢复精确产物。未覆盖的图变换与反应失败分开记录；完整制备、N/O 区域选择性、产率和前体可购性没有验证。原始论文也说明该 triazolopyridone 片段的合成限制，并将中间体制备导向本次未读取的 SI。

## 给药愿望的定量检验

完成 72 项扩散、可逆结合、滑液清除和等总剂量释放情景。最大相对质量守恒误差 1.96×10⁻⁶；40 到 80 网格的深层峰值相对差异 0.024%。这些为敏感性模拟，全部参数未拟合具体候选或患者。相同总剂量下，有限释放改变峰值与时间分布，不能自动增加深层有效暴露。基质结合也会延缓游离药物到达深层。

![等总剂量下的软骨深层游离暴露模拟]({run.directory / 'figures/exposure-scenarios.png'})

图中 D=0.36 mm²/h、结合迟滞系数10、滑液清除半衰期2小时。薄、厚软骨情景分别归一化，不代表跨物种等剂量。临床注射间隔保持未确定。最先测量深度分层与细胞内游离药物、HPGD 酶活和洗脱可逆性，再决定脉冲、重复或有限释放方案。

## 22阶段证据与决策

| 阶段 | 工作 | 实际结果及决策 | 主要证据 |
|---|---|---|---|
{stage_rows}

## 执行边界与复盘

本案例是 Codex 监督下调用 FROGENT adapters、既有科研 provider 与公开数据库的实际工作。靶点判断、结构修改、错误修复与实验排序包含人工智能专家判断，尚未测量未改动 FROGENT 的自主任务成功率，也没有与基线 Agent 作性能比较。所有湿实验均为提案。此次可直接复用的产品改善是原生刚性辅因子保留能力，以及从治疗愿望开始、保留冲突证据的靶点发现技能。

广泛检索产生 192 条规范记录和 202 条 query–record 连接。最终采用两个 reader 的22个分组来源记录和单独读取的化学原始来源，阅读范围逐项记录；广泛检索中仅4条与聚焦集合精确关联，其余保留为 retrieved_not_admitted，未宣称全部经过人工摘要筛选。没有计算缺少独立金标准的文献召回率。

Science 正文通过 PMC 索引全文抽取读取；直接全文及官方补充访问受阻，补充 Methods 由记录中的镜像读取。ClinicalTrials.gov 的 Main 直连失败，临床信息采用 reader 已核查的官方记录和原始研究。保留 2024 相反摘要、临床阴性、HTTP失败、Meeko参数错误、无效模型值与错误路线。所有失败事件见 [failed-calls.json]({run.directory / 'final/failed-calls.json'})，来源覆盖见 [qualified-source-records.json]({run.directory / 'literature/qualified-source-records.json'})。

运行入口为 `scripts/long_horizon_cartilage.py`、`scripts/long_horizon_cartilage_chemistry.py`、`scripts/long_horizon_cartilage_providers.py`，独立分析与终检入口见当前脚本。执行中复用了前一案例的本地工具环境，没有将前一案例的科研结果计入统计。远端源码保持只读；本案例拥有的 Mac SSH 转发已关闭，共享 SSH master 未作停止操作。

交付文件包括 [全部19种形式CSV]({run.directory / 'final/all-chemical-forms.csv'})、[二维SDF]({run.directory / 'final/all-chemical-forms-2d.sdf'})、[五个复核形式及已知配体坐标SDF]({run.directory / 'final/recommended-poses.sdf'})、[证伪实验方案]({run.directory / 'final/falsification-experiments.md'})、[验证结果]({run.directory / 'final/verification.json'})及[最终manifest]({run.directory / 'final/manifest.json'})。manifest 记录代码提交、当前 dirty 状态、运行路径和文件清单，没有生成 SHA 链。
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
