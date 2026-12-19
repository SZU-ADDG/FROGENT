from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

from run_long_horizon_case import CaseRun, ROOT, timestamp


def seconds_between(first, last):
    return (datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()


def interval_union(intervals):
    total = 0.0
    right = None
    for start, end in sorted(intervals):
        if end < start:
            raise ValueError("Recorded operation ends before it starts")
        if right is None or start > right:
            total += end - start
        elif end > right:
            total += end - right
        right = max(right, end) if right is not None else end
    return total


def layer(record):
    if "argv" in record["arguments"]:
        return "external_command"
    if record["tool"].startswith("mcp."):
        return "mcp_transport"
    if record["category"] == "queue_poll":
        return "queue_poll"
    if record["category"] == "workflow":
        return "workflow_wrapper"
    return record["category"]


def audit(run, route_analysis="synthesis/reaction-replays.json"):
    events = [json.loads(line) for line in (run.directory / "events.jsonl").read_text().splitlines()]
    starts = {row["call_id"]: row for row in events if row["event"] == "tool.started"}
    endings = {row["call_id"]: row for row in events if row["event"] in {"tool.completed", "tool.failed"}}
    if len(starts) != sum(row["event"] == "tool.started" for row in events):
        raise ValueError("Duplicate tool call identifiers")
    if len(endings) != sum(row["event"] in {"tool.completed", "tool.failed"} for row in events):
        raise ValueError("Duplicate terminal tool events")
    if set(endings) - set(starts):
        raise ValueError("Terminal tool event has no matching start")
    trace = []
    intervals = []
    for call_id, start in starts.items():
        end = endings.get(call_id)
        trace.append({"call_id": call_id, "tool": start["tool"], "stage": start["stage"],
                      "layer": layer(start), "parent_call_id": start.get("parent_call_id"),
                      "started_at": start["at"], "ended_at": end["at"] if end else None,
                      "status": end["event"] if end else "unmatched_start",
                      "elapsed_seconds": end.get("elapsed_seconds") if end else None,
                      "child_cpu_seconds": end.get("child_cpu_seconds") if end else None,
                      "arguments": json.dumps(start["arguments"], ensure_ascii=False)})
        if end and layer(start) != "queue_poll":
            intervals.append((datetime.fromisoformat(start["at"]).timestamp(),
                              datetime.fromisoformat(end["at"]).timestamp()))
    completed = [row for row in events if row["event"] == "tool.completed"]
    command_counts = collections.defaultdict(collections.Counter)
    scientific_commands = collections.defaultdict(collections.Counter)
    stage_counts = collections.defaultdict(collections.Counter)
    for call_id, start in starts.items():
        ending = endings.get(call_id)
        outcome = "completed" if ending and ending["event"] == "tool.completed" else "failed" if ending else "unfinished"
        stage_counts[start["stage"]][outcome] += 1
        if "argv" in start["arguments"]:
            argv = start["arguments"]["argv"]
            executable = Path(argv[0]).name
            command_counts[executable][outcome] += 1
            if executable == "vina" and "--receptor" in argv:
                scientific_commands["vina_docking"][outcome] += 1
            if executable == "plip" and "-f" in argv:
                scientific_commands["plip_complex_analysis"][outcome] += 1
    command_cpu = sum(row.get("child_cpu_seconds", 0) for row in completed
                      if "argv" in starts[row["call_id"]]["arguments"])
    run_start = next(row["at"] for row in events if row["event"] == "run.started")
    run_end = next((row["at"] for row in reversed(events) if row["event"] == "run.finished"), None)
    task = run.read("trio/latest.json")
    task_lifecycle = seconds_between(task["startedAt"], task["completedAt"]) if task.get("completedAt") and task.get("startedAt") else "not_complete"
    metrics = {
        "case_id": run.read("protocol.json")["case_id"], "started_at_utc": run_start,
        "completed_at_utc": run_end, "observed_at_utc": timestamp(),
        "wall_seconds": seconds_between(run_start, run_end or timestamp()),
        "wall_status": "final" if run_end else "in_progress",
        "instrumented_tool_starts": len(starts),
        "instrumented_tools_completed": len(completed),
        "instrumented_tools_failed": sum(row["event"] == "tool.failed" for row in events),
        "unmatched_tool_starts": sorted(set(starts) - set(endings)),
        "calls_by_layer": dict(collections.Counter(layer(row) for row in starts.values())),
        "calls_by_tool": dict(collections.Counter(row["tool"] for row in starts.values())),
        "distinct_recorded_tool_names": len({row["tool"] for row in starts.values()}),
        "external_command_attempts_by_executable": dict(command_counts),
        "scientific_executable_attempts": dict(scientific_commands),
        "instrumented_calls_by_stage": dict(stage_counts),
        "raw_http_requests": sum(row["event"] == "http.started" for row in events),
        "raw_http_failures": sum(row["event"] == "http.failed" for row in events),
        "raw_http_non_success_responses": sum(row["event"] == "http.completed" and not 200 <= row["status_code"] < 300 for row in events),
        "synchronous_operation_interval_union_seconds": interval_union(intervals),
        "successful_external_command_cpu_seconds": command_cpu,
        "max_observed_recorder_process_peak_rss_bytes": max(row.get("process_peak_rss_bytes", 0) for row in completed),
        "max_observed_single_child_peak_rss_bytes": max(row.get("child_peak_rss_bytes", 0) for row in completed),
        "remote_task": {"id": task["id"], "status": task["status"], "created_at": task["createdAt"],
                        "started_at": task.get("startedAt"), "completed_at": task.get("completedAt"),
                        "initial_queue_seconds": seconds_between(task["createdAt"], task["startedAt"]) if task.get("startedAt") else "not_measured",
                        "lifecycle_seconds": task_lifecycle,
                        "cpu_seconds": "not_measured", "gpu_seconds": "not_measured", "internal_tool_calls": "not_measured"},
        "native_workers": {"count": 2, "model": "gpt-6-luna", "reasoning_effort": "max", "tokens": "not_measured", "cost": "not_measured"},
        "measurement_notes": [
            "Layer counts separate wrappers, executable commands, scientific operations, MCP transport and queue polling; their sum is an event count, not independent scientific experiments.",
            "CPU sums include successful recorded external-command child deltas only; wrapper deltas are excluded to avoid duplicate accounting. Failed-command CPU and main-agent CPU are not measured.",
            "Synchronous elapsed coverage is the union of instrumented non-polling intervals. Remote lifecycle overlaps local work; the values must not be added as serial active time.",
            "Observed maximum RSS describes one recorder or child process, not total concurrent memory. Scientific provider and native-worker resources are not exposed.",
            "Main-session orchestration and browser invocations are outside the scientific event recorder; no estimate is substituted for missing usage.",
            "Raw HTTP counts cover CaseRun.get only. MCP POST requests are represented by their recorded transport calls; curl retrievals are executable commands.",
            "Retained Vina results and current PLIP analyses are scientific artifact counts. Executable attempt counts also retain failed executions and superseded analyses.",
            "The explicit gpt-6-luna/max configuration describes the two native workers. Main-session model and token usage are not exposed by this recorder."
        ]}
    metrics["remote_resource_snapshots"] = [run.read(str(path.relative_to(run.directory)))
        for path in sorted((run.directory / "trio").glob("resource-observation*.json"))]
    trajectory = run.read("trio/trajectory-audit.json")
    metrics["remote_task"].update({
        "internal_qvina_backend_call_records": trajectory["backend_call_records"],
        "internal_qvina_successful_records": trajectory["successful_backend_records"],
        "internal_qvina_runtime_sum_seconds": trajectory["backend_runtime_sum_seconds"],
        "internal_qvina_runtime_interpretation": "Sum of backend-record elapsed runtimes; not CPU or GPU seconds, and not added to the overlapping task lifecycle.",
        "internal_other_tool_calls": "not_measured"})
    docking_paths = sorted((run.directory / "docking").glob("*/*/seed-*.json"))
    poses = 0
    missing_interactions = []
    artifacts = []
    for path in docking_paths:
        data = json.loads(path.read_text())
        poses += len(data["batch"]["poses"])
        for pose in data["batch"]["poses"]:
            target = Path(pose["artifact"]["uri"]).resolve(strict=True)
            target.relative_to(run.directory)
            if not math.isfinite(pose["score"]) or not target.stat().st_size:
                raise ValueError("Docking pose is empty or has a non-finite score")
        expected = run.directory / "interactions" / data["batch"]["target_identifier"] / data["compound_id"] / f"{path.stem}-rank-1-with-hydrogens.json"
        if not expected.is_file():
            missing_interactions.append(str(expected))
        artifacts.append({"kind": "docking", "path": str(path.relative_to(ROOT)), "pose_count": len(data["batch"]["poses"])})
    interaction_paths = sorted((run.directory / "interactions").glob("*/*/*-with-hydrogens.json"))
    for path in interaction_paths:
        data = json.loads(path.read_text())
        report = Path(data["report"]).resolve(strict=True)
        report.relative_to(run.directory)
        artifacts.append({"kind": "interaction", "path": str(path.relative_to(ROOT)), "rank": data["pose_rank"]})
    admet_paths = sorted((run.directory / "properties/admet").glob("*.json"))
    route_paths = sorted((run.directory / "synthesis").glob("*/generate_routes_*.json"))
    for kind, paths in (("admet", admet_paths), ("retrosynthesis", route_paths)):
        artifacts.extend({"kind": kind, "path": str(path.relative_to(ROOT))} for path in paths)
    metrics["scientific_outputs"] = {"vina_runs": len(docking_paths), "vina_poses": poses,
        "plip_current_analyses": len(interaction_paths), "missing_top1_interactions": missing_interactions,
        "admet_chemical_forms": len(admet_paths), "admet_endpoint_outputs": 12 * len(admet_paths),
        "route_provider_calls": len(route_paths), "route_graph_audit_source": route_analysis, "route_graph_audit": {
            key: run.read(route_analysis)[key]
            for key in ("route_count", "root_exact_identity_count", "step_count", "recovered_step_count")}}
    pose_identity = run.read("candidates/pose-chemical-identity-audit.json")
    metrics["scientific_outputs"]["pose_chemical_identity_audit"] = {
        "audited_poses": pose_identity["pose_count"],
        "identity_or_stereo_failures": pose_identity["identity_or_stereo_failures"],
        "covers_current_pose_count": pose_identity["pose_count"] == poses}
    metrics["scientific_outputs"]["external_generation"] = run.read("trio/intake.json")
    metrics["scientific_outputs"]["admet_range_audit"] = run.read("properties/admet-range-audit.json")
    scaffold_routes = run.read("synthesis/trio-scaffold-route-audit.json")
    metrics["scientific_outputs"]["additional_scoped_route_audit"] = {
        key: scaffold_routes[key] for key in ("route_count", "step_count", "recovered_step_count")}
    for path in sorted((run.directory / "trio").glob("artifact-*.json")):
        metadata = json.loads(path.read_text())
        target = Path(metadata["local_path"]).resolve(strict=True)
        target.relative_to(ROOT)
        if metadata["task_id"] != task["id"] or task["id"] not in target.parts:
            raise ValueError("External artifact has inconsistent task ownership")
        payload = target.read_bytes()
        if len(payload) != metadata["byte_size"] or hashlib.sha256(payload).hexdigest() != metadata["sha256"]:
            raise ValueError("External artifact integrity changed after download")
        artifacts.append({"kind": "external_generation_raw", "path": str(target.relative_to(ROOT)), "bytes": len(payload)})
    evidence_patterns = {
        "protocol": ["*.json"],
        "decision": ["candidates/*.json", "calibration/*.json", "confirmation/*.json", "microstates/*.json"],
        "reference": ["references/*.json", "literature/*.json", "literature/*-main.txt", "literature/*-supplement.pdf", "literature/*-supplement.txt", "literature/*-supplement.*-response.*"],
        "independent_review": ["independent/*.json", "independent/*source-notes*"],
        "provider_provenance": ["providers/*.json"],
        "structure_identity": ["structures/*.json", "structures/*/*.json", "structures/*/*.sdf", "structures/*/*.cif", "structures/*/*.pdb", "pdbj-*.cif.gz"],
        "property_review": ["properties/*.json"],
        "external_generation": ["trio/*.json", "trio/artifacts/*"],
        "synthesis_review": ["synthesis/reaction-replays*.json", "synthesis/precursor-stereo-repairs*.json", "synthesis/trio-scaffold-route-audit.json"],
        "delivery": ["final/stage-ledger.json", "final/shortlist.csv", "final/shortlist.sdf", "final/decisions.json", "final/experimental-plan.json", "final/validation.json"],
        "execution_trace": ["events.jsonl"],
    }
    included = {item["path"] for item in artifacts}
    for kind, patterns in evidence_patterns.items():
        for pattern in patterns:
            for path in sorted(run.directory.glob(pattern)):
                if not path.is_file():
                    continue
                path.resolve(strict=True).relative_to(run.directory)
                relative = str(path.relative_to(ROOT))
                if relative not in included:
                    artifacts.append({"kind": kind, "path": relative, "bytes": path.stat().st_size})
                    included.add(relative)
    return metrics, trace, artifacts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", type=Path, default=ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--route-analysis", default="synthesis/reaction-replays.json")
    arguments = parser.parse_args()
    run = CaseRun(arguments.run_root)
    metrics, trace, artifacts = audit(run, arguments.route_analysis)
    if arguments.export:
        if metrics["wall_status"] != "final" or metrics["unmatched_tool_starts"] or metrics["scientific_outputs"]["missing_top1_interactions"]:
            raise ValueError("Only a completed and reconciled case can be exported")
        if metrics["remote_task"]["status"] not in {"succeeded", "failed", "cancelled"}:
            raise ValueError("The owned external task is still active")
        identity = metrics["scientific_outputs"]["pose_chemical_identity_audit"]
        if not identity["covers_current_pose_count"] or identity["identity_or_stereo_failures"]:
            raise ValueError("Final pose chemical-identity audit is incomplete or failed")
        run.write("final/resources.json", metrics)
        run.write("final/artifact-manifest.json", {"case_id": metrics["case_id"], "run_root": str(run.directory),
            "code_commit_at_start": run.read("protocol.json")["code_commit"], "artifacts": artifacts,
            "source_code": ["scripts/run_long_horizon_case.py", "scripts/long_horizon_brd4.py", "scripts/long_horizon_live_providers.py", "scripts/long_horizon_reference_sources.py", "scripts/inspect_long_horizon_providers.py", "scripts/inspect_long_horizon_trio_logs.py", "scripts/audit_long_horizon_case.py", "scripts/audit_long_horizon_trio_synthesis.py", "scripts/finalize_long_horizon_case.py", "agent/docking/docking_microstates.py", "agent/docking/docking_pose_complex.py", "agent/docking/vina_plip_adapters.py", "tests/test_case_chemical_identity.py"],
            "source_protocols": ["evaluation/long_horizon/brd4-bd1.json", "evaluation/long_horizon/execution-boundary.json", "evaluation/long_horizon/external-generation-followup.json", "evaluation/long_horizon/jq1-reference.json"],
            "accounting_outputs": ["final/resources.json", "final/tool-trace.csv", "final/artifact-manifest.json"],
            "report": "docs/case-studies/brd4-bd1-20261214.md"})
        destination = (run.directory / "final/tool-trace.csv").resolve()
        destination.relative_to(run.directory)
        with destination.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(trace[0]))
            writer.writeheader()
            writer.writerows(trace)
    text = {key: metrics[key] for key in ("wall_status", "wall_seconds", "instrumented_tool_starts", "instrumented_tools_failed", "unmatched_tool_starts", "calls_by_layer", "successful_external_command_cpu_seconds", "remote_task")}
    outputs = dict(metrics["scientific_outputs"])
    outputs["admet_range_audit"] = {"valid_endpoint_outputs": outputs["admet_range_audit"]["valid_endpoint_outputs"],
                                    "excluded_endpoint_outputs": len(outputs["admet_range_audit"]["out_of_range"])}
    text["scientific_outputs"] = outputs
    print(json.dumps(text, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
