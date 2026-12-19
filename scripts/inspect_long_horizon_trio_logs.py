from __future__ import annotations

import collections
import csv
import json
import math
import subprocess
import sys
from pathlib import Path


TASK_ID = "task-bfddef1ee209d16fe265d611"


def remote_records():
    root = Path(f"/work/doomx/TrioWorkspace/runtime/jobs/triomol2/{TASK_ID}/internal/docking-logs/calls").resolve(strict=True)
    rows = []
    for path in sorted(root.glob("*.json")):
        path.resolve(strict=True).relative_to(root)
        source = json.loads(path.read_text())
        diagnostics = source.get("ligand_diagnostics", {})
        runtime = source.get("runtime_seconds")
        affinity = source.get("affinity_kcal_mol")
        command = source.get("command", [])
        settings = {name: command[command.index(name) + 1] for name in
                    ("--cpu", "--num_modes", "--exhaustiveness") if name in command}
        rows.append({"record_name": path.name, "backend_name": source.get("backend_name"),
            "ligand_source_class": source.get("ligand_source_class"),
            "canonical_smiles": diagnostics.get("canonical_smiles"),
            "affinity_kcal_mol": affinity if isinstance(affinity, (int, float)) and math.isfinite(affinity) else None,
            "runtime_seconds": runtime if isinstance(runtime, (int, float)) and math.isfinite(runtime) else None,
            "success": source.get("success"), "return_code": source.get("return_code"),
            "timed_out": source.get("timed_out"), "segfaulted": source.get("segfaulted"),
            "prefilter_rejected": source.get("prefilter_rejected"),
            "prefilter_reason": source.get("prefilter_reason"), "command_recorded": bool(command),
            "settings": settings,
            "receptor_bond_perception_warning": "Failed to kekulize aromatic bonds" in source.get("stderr", "")})
    return rows


def main():
    if "--remote" in sys.argv:
        print(json.dumps(remote_records(), allow_nan=False))
        return
    from rdkit import Chem
    from run_long_horizon_case import CaseRun, ROOT, timestamp

    run = CaseRun(ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    run.stage = "10"
    task = run.read("trio/latest.json")
    if task["id"] != TASK_ID or task["status"] != "succeeded":
        raise ValueError("Inspect only the completed owned generation task")
    def inspect():
        result = subprocess.run(["ssh", "-o", "BatchMode=yes", "doomx_3nd", "python3", "-", "--remote"],
            input=Path(__file__).read_text(), capture_output=True, text=True, check=True)
        return json.loads(result.stdout)
    if "--reuse-backend-records" in sys.argv:
        saved = run.read("trio/backend-call-records.json")
        if saved["task_id"] != TASK_ID:
            raise ValueError("Saved backend records identify another task")
        records = saved["records"]
    else:
        records = run.call("trio.inspect_owned_backend_call_records", {"task_id": TASK_ID,
            "scope": "Read-only structured fields from each current-task calls/*.json file; no remote writes."}, inspect)
        run.write("trio/backend-call-records.json", {"recorded_at": timestamp(), "task_id": TASK_ID, "records": records})
    by_name = {row["record_name"]: row for row in records}
    if len(by_name) != len(records):
        raise ValueError("Backend call record identifiers are duplicated")
    artifacts = [json.loads(path.read_text()) for path in (run.directory / "trio").glob("artifact-*.json")]
    def artifact(filename):
        matches = [row for row in artifacts if row["filename"] == filename and row["task_id"] == TASK_ID]
        if len(matches) != 1:
            raise ValueError("Owned trajectory audit needs exactly one matching artifact")
        path = Path(matches[0]["local_path"]).resolve(strict=True)
        path.relative_to(ROOT)
        if TASK_ID not in path.parts:
            raise ValueError("Trajectory artifact has the wrong task owner")
        return path
    samples = collections.defaultdict(collections.Counter)
    referenced = set()
    missing_references = set()
    for line in artifact("search_trajectory.jsonl").open():
        row = json.loads(line)
        summary = samples[row["sample_index"]]
        summary["node_rows"] += 1
        summary["terminal_node_rows"] += bool(row["is_terminal"])
        summary["maximum_depth"] = max(summary["maximum_depth"], row["depth"])
        if row["depth"] == 1:
            summary["root_child_visits"] += row["visit_count"]
        reward = row.get("reward_info") or {}
        state_candidates = reward.get("per_state_candidates")
        if state_candidates is None:
            state_candidates = []
        if not isinstance(state_candidates, list):
            raise ValueError("Trajectory per-state candidates must be a list or an explicit null")
        for evidence in [reward, *state_candidates]:
            path = evidence.get("docking_call_log_path")
            if path:
                if TASK_ID not in Path(path).parts:
                    raise ValueError("Trajectory references another task's docking record")
                name = Path(path).name
                referenced.add(name)
                if name not in by_name:
                    missing_references.add(name)
    selected = []
    with artifact("generated_molecules.csv").open(newline="") as stream:
        for source in csv.DictReader(stream):
            record = by_name[Path(source["docking_call_log_path"]).name]
            expected = Chem.MolToInchiKey(Chem.MolFromSmiles(source["smiles"]))
            actual = Chem.MolToInchiKey(Chem.MolFromSmiles(record["canonical_smiles"]))
            selected.append({"sample_index": int(source["sample_index"]),
                "exact_graph_and_stereo_match": actual == expected,
                "reported_inchikey": expected, "backend_input_inchikey": actual,
                "reported_affinity": float(source["raw_affinity_kcal_mol"]),
                "backend_affinity": record["affinity_kcal_mol"],
                "affinity_matches": abs(float(source["raw_affinity_kcal_mol"]) - record["affinity_kcal_mol"]) < 1e-8,
                "elapsed_minutes": float(source["elapsed_minutes"]), "record_name": record["record_name"]})
    summary = {"recorded_at": timestamp(), "task_id": TASK_ID,
        "backend_call_records": len(records),
        "records_with_backend_command": sum(row["command_recorded"] for row in records),
        "successful_backend_records": sum(row["success"] is True for row in records),
        "prefilter_rejected_records": sum(row["prefilter_rejected"] is True for row in records),
        "timed_out_records": sum(row["timed_out"] is True for row in records),
        "segfaulted_records": sum(row["segfaulted"] is True for row in records),
        "by_ligand_source_class": dict(collections.Counter(row["ligand_source_class"] for row in records)),
        "backend_runtime_sum_seconds": sum(row["runtime_seconds"] or 0 for row in records),
        "records_missing_runtime": sum(row["runtime_seconds"] is None for row in records),
        "settings_counts": dict(collections.Counter(json.dumps(row["settings"], sort_keys=True) for row in records)),
        "kekulization_warning_records": sum(row["receptor_bond_perception_warning"] for row in records),
        "trajectory_node_rows": sum(row["node_rows"] for row in samples.values()),
        "trajectory_samples": dict(samples), "distinct_trajectory_referenced_calls": len(referenced),
        "missing_referenced_call_records": sorted(missing_references),
        "selected_output_identity_checks": selected,
        "interpretation": "Backend counts deduplicate actual owned-task call-record filenames. Trajectory nodes can carry propagated rollout evidence and are not separate docking calls. Root-child visit totals describe exported trees; requested search iterations are reported separately. Summed backend runtime is recorded elapsed time, not CPU or GPU time. Other internal model/tool calls remain unmeasured."}
    run.write("trio/trajectory-audit.json", summary)
    print(json.dumps(summary, indent=2), flush=True)
    if missing_references or any(not row["exact_graph_and_stereo_match"] or not row["affinity_matches"] for row in selected):
        raise ValueError("External generation provenance failed its backend-record check")


if __name__ == "__main__":
    main()
