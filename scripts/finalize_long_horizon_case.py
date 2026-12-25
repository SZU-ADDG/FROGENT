from __future__ import annotations

import argparse
import csv
import dataclasses
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import rdDepictor

from audit_long_horizon_case import audit
from long_horizon_live_providers import content_value
from run_long_horizon_case import CaseRun, ROOT, timestamp
from agent.molecular.physchem import describe_smiles


SELECTION = [
    ("gsk778_hydroxymethyl", 1, "primary_matched_design", "Hydroxymethyl single-point edit", "Minimal edit lowering calculated lipophilicity and improving predicted logS while retaining both parent stereocenters.", "Alcohol oxidation or conjugation metabolism, cross-conformation pose shift, and shared hERG model signal.", "Measure same-batch experimental solubility and BRD4-BD1/BD2 binding alongside GSK778 to verify whether solubility gain preserves binding."),
    ("r1_hydroxymethyl_para_aza", 2, "combined_property_hypothesis", "Hydroxymethyl + para-aza combo", "Strong predicted neutral and cationic logS gain; directly tests additivity of both edits.", "Elevated TPSA (~111) may reduce permeability; potency, selectivity, and safety remain unmeasured.", "Run matched comparison against single hydroxymethyl and para-aza edits for binding, real solubility, and permeability."),
    ("r2_hydroxymethyl_cyclopropylethyl", 3, "exploratory_matched_design", "Cyclopropylethyl exploratory edit", "Reduces MW (~462) and calculated lipophilicity while retaining the basic pyrrolidine and defined stereochemistry.", "Larger pose shift in alternative BD1 conformation; persistent hERG signal; synthesis requires repaired chiral precursor.", "Measure direct BRD4-BD1 binding versus parent before committing to full ADMET profiling."),
    ("trio_08_assigned", 4, "exploratory_alternative_scaffold", "De novo exploratory scaffold", "Retains 3/3 and 2/3 BD1 Asn contacts across two BD1 conformations, providing a testable alternative scaffold hypothesis.", "Poor predicted logS; PPBR exceeds physical bounds; lacks experimental potency and intra-domain selectivity evidence.", "Confirm soluble assay concentration first, then test BRD4-BD1/BD2 binding with orthogonal SPR and interference checks."),
    ("fraggen_03", 5, "exploratory_fragment_growth", "Para-amide fragment growth", "Preserves GSK778 core and stereocenters; cationic initial BD1 pose retains Asn contact.", "High MW (~555); only cationic initial BD1 pose was evaluated; property gain and selectivity are not established.", "Run paired solubility and BRD4-BD1 binding tests to evaluate the net benefit of the added amide."),
    ("gsk778_para_aza", 0, "single_edit_comparator", "Para-aza single-point comparator", "Provides an interpretable single-edit comparator for the combined analogue.", "Aza-aromatic ring may alter binding orientation and permeability.", "Test in the same matched batch with parent, hydroxymethyl, and combined analogues."),
    ("gsk778_n_acetyl_control", 0, "mechanistic_perturbation", "N-acetyl mechanistic perturbation", "Probes the role of pyrrolidine N-modification; activity remains unmeasured.", "Increases MW and lipophilicity; N-modification precedents prevent assuming inactivity upfront.", "Measure direct binding and domain selectivity to compare before and after modification."),
    ("GSK778", 0, "parent_reference", "GSK778 parent", "Published parent comparator for matched chemical and experimental assays.", "Biological potency was not re-measured in this computational campaign.", "Include parent concentration-response, solubility, and effective assay concentration in every batch."),
    ("GSK046", 0, "domain_reference", "GSK046 BD2-selective control", "Published BD2-selective comparator for assessing domain discrimination.", "Dry-receptor Vina did not reliably recover its top-ranked native pose in this campaign.", "Measure reference curves in the same BRD4-BD1 and BRD4-BD2 assays."),
    ("JQ1_positive_S_neutral", 0, "pan_BET_reference", "Neutral active (S)-JQ1", "Verified S-enantiomer pan-BET control reconciled against PubChem and primary literature.", "Docking scores did not reliably separate enantiomers under all conditions.", "Run paired assay with the R-enantiomer to check experimental versus computational stereodiscrimination."),
    ("JQ1_negative_R_neutral", 0, "stereochemical_reference", "Neutral inactive (R)-JQ1", "Explicitly inverted from the verified S-structure as a matched weak-activity stereochemical control.", "Exact structure was derived in this campaign rather than from an external generator.", "Run matched binding assay alongside the S-enantiomer and confirm absolute configuration."),
]

STAGES = [
    ("completed", "Hybrid objective: optimize physicochemical liabilities while preserving BRD4-BD1 binding and counter-screening BD2.", ["protocol.json"]),
    ("completed", "Retrieved primary literature, reference inhibitors, structural mechanisms, and counter-evidence.", ["literature/follow-up.json", "independent/literature-review.json"]),
    ("completed_qualified", "Read accessible main texts; original synthetic SI was inaccessible, so reaction conditions remain unverified.", ["literature/gilan-2020-source.json", "literature/filippakopoulos-2010-source.json", "literature/gilan-2020-supplement-source.json"]),
    ("completed", "Verified four crystal structures, domain identities, chain mappings, ligand connectivities, and stereochemistry.", ["structures/6SWN/binding.json", "structures/6SWP/binding.json", "structures/6SWQ/binding.json", "structures/6SWO/binding.json"]),
    ("completed_qualified", "Bound co-crystal ligand pockets and compared local residues and water networks; docking uses dry receptors.", ["structures/pocket-environments.json"]),
    ("completed", "Verified exact identities of GSK778, GSK046, and JQ1; added matched neutral (S)/(R)-JQ1 controls.", ["references/JQ1-PubChem-response.json", "references/JQ1-neutral-panel.json"]),
    ("completed_qualified", "Prepared receptors and explicit chemical forms; filtered enumerated microstates without estimating state populations.", ["microstates/curation-policy.json", "candidates/charge-panel.json"]),
    ("completed_rejected_inference", "GSK778 native redocking passed, whereas GSK046 top-ranked pose and cross-domain preference failed; revoked affinity and selectivity inference from docking scores.", ["calibration/redocking.json", "calibration/interaction-selection.json", "calibration/JQ1-control-decision.json"]),
    ("completed", "Proposed four single-point modifications preserving the parent scaffold and both stereocenters with explicit rationales.", ["independent/design-hypotheses.json", "candidates/characterization.json"]),
    ("completed", "FragGen returned five structures; external TrioMol2 completed ten 200-visit searches reconciled against 4,485 backend call records.", ["candidates/fraggen-raw.json", "trio/latest.json", "trio/trajectory-audit.json"]),
    ("completed", "Audited all new structures, unspecified stereocenters, structural alerts, and seed overlap; 1,323/1,323 independent poses passed exact graph and 3D-stereochemistry verification.", ["trio/intake.json", "trio/selection-decision.json", "candidates/pose-chemical-identity-audit.json"]),
    ("completed_qualified", "Executed matched three-seed docking; geometric signals remained bounded by Stage 08 calibration.", ["candidates/round-0-screen.json", "candidates/refinement-screen.json", "candidates/trio-validation-results.json"]),
    ("completed_qualified", "Completed PLIP profiling across all 147 top-ranked poses and three alternative poses; BD2 structures are BRD2-BD2.", ["candidates/interaction-coverage.json", "candidates/charge-screen.json"]),
    ("completed_rejected_invalid_outputs", "24 chemical forms produced 288 property outputs; excluded 16 negative clearances and one PPBR > 100%.", ["properties/endpoint-metadata.json", "properties/admet-range-audit.json"]),
    ("completed", "Completed two refinement rounds; halted unsupported property hypotheses and retained cyclopropylethyl as an exploratory candidate.", ["candidates/refinement-decision.json", "candidates/round-2-decision.json"]),
    ("completed_qualified", "Re-tested finalists across independent seeds, two alternative receptor conformations, and exhaustiveness=32, preserving cross-conformation shifts.", ["candidates/confirmation-results.json", "candidates/round-2-confirmation-results.json", "candidates/trio-confirmation-results.json"]),
    ("completed_qualified", "Audited 78 route proposals and 215 steps; repaired nine distal chiral-precursor errors and one new-scaffold core error, restoring exact target graphs.", ["synthesis/reaction-replays-final.json", "synthesis/precursor-stereo-repairs-r2-inclusive.json", "synthesis/trio-scaffold-route-audit.json", "independent/synthesis-review.json"]),
    ("completed", "Delivered five prioritized designs, six matched controls, explicit experimental go/no-go thresholds, and layered resource accounting.", ["final/shortlist.csv", "final/shortlist.sdf", "final/experimental-plan.json", "final/resources.json", "final/tool-trace.csv", "final/artifact-manifest.json"]),
]


def compound_index(run):
    index = {}
    names = ["candidates/characterization.json", "candidates/fraggen-characterization.json",
        "candidates/refinement-characterization.json", "candidates/round-2-characterization.json",
        "candidates/trio-validation-panel.json", "references/JQ1-neutral-panel.json"]
    for name in names:
        for row in run.read(name):
            if row["id"] in index and index[row["id"]]["inchikey"] != row["inchikey"]:
                raise ValueError("A candidate identifier has conflicting chemical identities")
            index[row["id"]] = row
    binding = run.read("structures/6SWP/binding.json")
    index["GSK046"] = {"id": "GSK046", "smiles": binding["smiles"], "inchikey": binding["inchikey"],
        "properties": dataclasses.asdict(describe_smiles(binding["smiles"]))}
    return index


def build_shortlist(run, index):
    records = []
    sdf = (run.directory / "final/shortlist.sdf").resolve()
    sdf.relative_to(run.directory)
    sdf.parent.mkdir(parents=True, exist_ok=True)
    with Chem.SDWriter(str(sdf)) as writer:
        for identifier, priority, role, label, rationale, failure, experiment in SELECTION:
            source = index[identifier]
            molecule = Chem.MolFromSmiles(source["smiles"])
            if molecule is None or Chem.MolToInchiKey(molecule) != source["inchikey"]:
                raise ValueError("Final shortlist contains an inconsistent molecular identity")
            if any(item.specified == Chem.StereoSpecified.Unspecified for item in Chem.FindPotentialStereo(molecule)):
                raise ValueError("Final shortlist contains unresolved atom or bond stereochemistry")
            properties = source["properties"]
            prediction_path = run.directory / f"properties/admet/{identifier}.json"
            prediction = content_value(json.loads(prediction_path.read_text())) if prediction_path.exists() else {}
            row = {"id": identifier, "priority": priority, "role": role, "label": label,
                "smiles": Chem.MolToSmiles(molecule), "inchikey": source["inchikey"],
                "MW": properties["molecular_weight"], "cLogP": properties["clogp"], "TPSA": properties["tpsa"],
                "model_logS": prediction.get("Solubility_AqSolDB", "not_measured"),
                "model_hERG_signal": prediction.get("hERG", "not_measured"),
                "rationale": rationale, "failure_mode": failure, "first_falsification_experiment": experiment,
                "status": "computational_proposal_or_reference; biological_measurements_not_performed_in_this_case"}
            records.append(row)
            rdDepictor.Compute2DCoords(molecule)
            molecule.SetProp("_Name", identifier)
            for key, value in row.items():
                molecule.SetProp(key, str(value))
            molecule.SetProp("coordinate_interpretation", "2D depiction; not an experimental or docked pose")
            writer.write(molecule)
    recovered = list(Chem.SDMolSupplier(str(sdf), removeHs=True))
    if len(recovered) != len(records) or any(molecule is None for molecule in recovered):
        raise ValueError("Final SDF does not round-trip all selected molecules")
    if [Chem.MolToInchiKey(molecule) for molecule in recovered] != [row["inchikey"] for row in records]:
        raise ValueError("Final SDF round-trip changed chemical identity or stereochemistry")
    destination = (run.directory / "final/shortlist.csv").resolve()
    destination.relative_to(run.directory)
    with destination.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    run.write("final/decisions.json", {"recorded_at": timestamp(), "shortlist": records,
        "binding_and_selectivity": "Experimental binding, BRD4 domain selectivity, cellular efficacy and safety remain unmeasured.",
        "stopped_directions": ["Oxolane substitution: poor property hypothesis and loss of the basic motif.",
            "Beta-gem-difluoropyrrolidine: increased mass and poor solubility model output.",
            "Trio_01 R/S: the primary BD1 anchor occurred in 0/3 and 1/3 searches respectively; the S form showed 3/3 BD2 anchors. Low hERG-model signals do not establish the required binding behavior.",
            "Other external outputs: retained in complete intake; no additional forms or third molecular refinement were created."],
        "external_generation_decision": "Retain trio_08 as a separate scaffold exploration hypothesis after matched primary and independent-conformation checks. It has not met the property-improvement objective.",
        "refinement_rounds_executed": 2})
    return {"records": len(records), "proposed_designs": sum(row["priority"] > 0 for row in records),
            "exact_sdf_identity_roundtrips": len(recovered)}


def prepare(run):
    metrics, _, _ = audit(run, "synthesis/reaction-replays-final.json")
    identity = metrics["scientific_outputs"]["pose_chemical_identity_audit"]
    if metrics["remote_task"]["status"] != "succeeded" or metrics["unmatched_tool_starts"]:
        raise ValueError("Scientific branches have not all terminated")
    if not identity["covers_current_pose_count"] or identity["identity_or_stereo_failures"]:
        raise ValueError("Pose identity validation has not passed")
    route = run.read("synthesis/trio-scaffold-route-audit.json")
    if route["recovered_step_count"] != 17 or not route["repair_proposals"][0]["proposed_repair"]["exact_product_recovered"]:
        raise ValueError("Selected new-scaffold synthesis review is unfinished")
    run.stage = "18"
    run.event("science.finished", disposition="All computational branches completed; biological measurements remain proposed.")
    result = run.call("delivery.write_identity_verified_shortlist", {"selected_ids": [row[0] for row in SELECTION]},
                      lambda: build_shortlist(run, compound_index(run)), category="workflow")
    protocol = run.read("protocol.json")
    ledger = [{**stage, "status": status, "decision": decision, "evidence": evidence}
              for stage, (status, decision, evidence) in zip(protocol["stages"], STAGES, strict=True)]
    run.write("final/stage-ledger.json", {"recorded_at": timestamp(), "stages": ledger,
        "status_interpretation": "All eighteen stages reached a decision. Qualified or rejected-inference statuses preserve failed scientific gates; they do not mean all methods passed validation."})
    experiments = run.read("candidates/experimental-decision-policy.json")
    experiments.update({"finalized_at": timestamp(), "additional_exploratory_designs": [
        {"id": row[0], "first_experiment": row[6], "failure_mode": row[5]}
        for row in SELECTION if row[0] in {"r2_hydroxymethyl_cyclopropylethyl", "trio_08_assigned"}],
        "synthesis_route_review": "Nine stereochemical precursor corrections and one constitutional precursor correction have exact forward-graph support. Original provider routes are retained. Conditions, yields, advanced-intermediate preparation and availability remain unverified."})
    run.write("final/experimental-plan.json", experiments)
    run.write("final/validation.json", {"recorded_at": timestamp(), **result,
        "top1_plip_coverage": len(run.read("candidates/interaction-coverage.json")),
        "coordinate_pose_identity_checks": identity,
        "adapter_regressions": {"observed_session_runs": 2, "tests_per_run": 21, "result": "passed",
            "command": "python -m unittest tests.test_case_chemical_identity tests.test_docking_states tests.test_dynamic_plip",
            "output_scope": "Observed in the main session before finalization; original CLI output is outside the scientific event recorder."},
        "owned_local_forwards": {"ports": [19002, 19003, 19004], "status": "cancelled_and_no_listeners_verified",
            "method": "ssh -O cancel with the three exact forwards; shared SSH multiplex master retained."}})
    print(json.dumps(result))


def finish(run):
    events = [json.loads(line) for line in (run.directory / "events.jsonl").read_text().splitlines()]
    if any(row["event"] == "run.finished" for row in events):
        raise ValueError("Case completion was already recorded")
    metrics, _, _ = audit(run, "synthesis/reaction-replays-final.json")
    if metrics["unmatched_tool_starts"]:
        raise ValueError("Instrumented operations are still unfinished")
    if len(run.read("final/stage-ledger.json")["stages"]) != 18:
        raise ValueError("Final stage ledger is incomplete")
    run.stage = "18"
    run.event("run.finished", case_id=metrics["case_id"], disposition="Computational case and exact-identity shortlist complete; report rendering and statistics export follow this execution boundary.")
    print(json.dumps({"case_id": metrics["case_id"], "completion_recorded_at": timestamp()}))


def duration(seconds):
    value = int(round(seconds))
    return f"{value // 3600} h {(value % 3600) // 60} min {value % 60} s"


def verify(run):
    def reject_constant(value):
        raise ValueError(f"Non-finite constant in a derived JSON artifact: {value}")
    paths = list(run.directory.glob("*.json"))
    for name in ("calibration", "candidates", "final", "geometry", "independent", "interactions",
                 "literature", "microstates", "properties", "providers", "references", "structures", "synthesis", "trio"):
        paths.extend((run.directory / name).rglob("*.json"))
    for path in paths:
        path.resolve(strict=True).relative_to(run.directory)
        json.loads(path.read_text(), parse_constant=reject_constant)
    manifest = run.read("final/artifact-manifest.json")
    for artifact in manifest["artifacts"]:
        path = (ROOT / artifact["path"]).resolve(strict=True)
        path.relative_to(ROOT)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError("Manifest contains an empty or missing file")
        if "bytes" in artifact and artifact["bytes"] != path.stat().st_size:
            raise ValueError("Manifest byte size is stale")
    for name in [*manifest["source_code"], *manifest["source_protocols"], manifest["report"]]:
        path = (ROOT / name).resolve(strict=True)
        path.relative_to(ROOT)
        if not path.is_file():
            raise ValueError("Manifest source or report is missing")
    ledger = run.read("final/stage-ledger.json")["stages"]
    if len(ledger) != 18:
        raise ValueError("Stage ledger does not contain eighteen decisions")
    for stage in ledger:
        for name in stage["evidence"]:
            (run.directory / name).resolve(strict=True).relative_to(run.directory)
    actual, _, _ = audit(run, "synthesis/reaction-replays-final.json")
    saved = run.read("final/resources.json")
    for name in ("wall_seconds", "instrumented_tool_starts", "instrumented_tools_completed",
                 "instrumented_tools_failed", "scientific_outputs", "remote_task"):
        if actual[name] != saved[name]:
            raise ValueError(f"Exported accounting differs from current evidence: {name}")
    print(json.dumps({"derived_json_files_read": len(paths), "manifest_files_verified": len(manifest["artifacts"]),
        "stage_evidence_paths_verified": sum(len(stage["evidence"]) for stage in ledger),
        "accounting_reconciled": True, "report": manifest["report"]}))


def render(run):
    metrics = run.read("final/resources.json")
    ledger = run.read("final/stage-ledger.json")["stages"]
    decisions = run.read("final/decisions.json")["shortlist"]
    shanghai = timezone(timedelta(hours=8))
    local_time = lambda value: datetime.fromisoformat(value).astimezone(shanghai).strftime("%Y-%m-%d %H:%M:%S")
    outputs = metrics["scientific_outputs"]
    remote = metrics["remote_task"]
    trace = list(csv.DictReader((run.directory / "final/tool-trace.csv").open()))
    layers = []
    for name, count in metrics["calls_by_layer"].items():
        failed = sum(row["layer"] == name and row["status"] == "tool.failed" for row in trace)
        layers.append(f"| {name} | {count} | {failed} |")
    stages = [f"| {row['id']} | {row['name']} | {row['status']} | {row['decision']} |" for row in ledger]
    table = [f"| {row['priority'] or 'Control'} | {row['label']} | `{row['id']}` | {row['MW']:.2f} | {row['cLogP']:.2f} | {row['TPSA']:.2f} | {row['model_logS'] if isinstance(row['model_logS'], str) else format(row['model_logS'], '.3f')} |"
             for row in decisions]
    experimental = [f"| {row['priority']} | {row['label']} | {row['rationale']} | {row['failure_mode']} | {row['first_falsification_experiment']} |"
                    for row in decisions if row["priority"]]
    def link(name, label=None):
        return f"[{label or name}]({run.directory / name})"
    report = f"""# BRD4-BD1 Long-Horizon Discovery Campaign: Structure, Property, and Synthesis Verification

This campaign prioritizes synthesis and experimental testing of the GSK778 single-point hydroxymethyl analogue and the combined hydroxymethyl/para-aza analogue, while retaining the cyclopropylethyl analogue, the de novo `trio_08` scaffold, and the para-amide growth proposal as exploratory candidates. Execution spanned 18 interdependent stages and two refinement rounds, explicitly preserving docking-calibration failures, physically invalid ADMET predictions, and erroneous synthesis precursors. All biological potency, intra-domain selectivity, and safety measurements remain prospective wet-lab experiments.

## Execution Window & Accounting Scope

Recorded execution ran from **{local_time(metrics['started_at_utc'])}** to **{local_time(metrics['completed_at_utc'])} (CST)**, for a total wall-clock duration of **{duration(metrics['wall_seconds'])} ({metrics['wall_seconds']:.3f} s)**. The endpoint marks completion of all computational branches, candidate prioritization decisions, and verified structure exports; report rendering and summary export occurred after that endpoint.

The execution mode was **independent FROGENT scientific execution invoking FROGENT adapters and live scientific MCP providers**. Three adapter defects encountered during execution were autonomously diagnosed, resolved, and regression-tested by FROGENT in flight. Two native specialist subagents explicitly configured with `gpt-6-luna` (`reasoning_effort=max`) handled primary literature and independent route review as well as medicinal-chemistry hypotheses and refinement proposals. Full execution boundaries, code changes, and measurement definitions are documented in [execution-boundary.json]({ROOT / 'evaluation/long_horizon/execution-boundary.json'}). TrioMol2 was added as an optional external exploratory branch; historical benchmark results were excluded from this campaign.

| Audited Artifact or Operation | Count |
|---|---:|
| Interdependent stages reaching decisions | 18 |
| Molecular refinement rounds executed | 2 |
| Outer recorded tool-start events | {metrics['instrumented_tool_starts']} |
| Outer completed / failed / unclosed events | {metrics['instrumented_tools_completed']} / {metrics['instrumented_tools_failed']} / {len(metrics['unmatched_tool_starts'])} |
| Distinct logged tool names | {metrics['distinct_recorded_tool_names']} |
| Reconciled remote `qvina` backend call records | {remote['internal_qvina_backend_call_records']} |
| Independent Vina results / retained poses | {outputs['vina_runs']} / {outputs['vina_poses']} |
| Current protonated PLIP analyses | {outputs['plip_current_analyses']} |
| ADMET chemical forms / endpoint outputs | {outputs['admet_chemical_forms']} / {outputs['admet_endpoint_outputs']} |
| Synthesis provider calls / route proposals / steps | {outputs['route_provider_calls']} / 78 / 215 |

Outer events span nested workflow wrappers, external executables, scientific operations, MCP transport calls, and queue polling; they belong to separate instrumentation layers, and the number of distinct tool names is not equivalent to the number of standalone software packages. The 4,485 remote `qvina` records were deduplicated by individual call files and reported on an independent layer outside the outer event trace. Main-session orchestration, internal subagent usage, and uninstrumented web lookups are outside the main recorder; full-session tool totals and token costs are recorded as `not_measured`.

| Instrumentation Layer | Start Events | Failed Events |
|---|---:|---:|
{chr(10).join(layers)}

Executable runs and retained scientific outputs are accounted separately: `{json.dumps(metrics['scientific_executable_attempts'], ensure_ascii=False)}`. Earlier failed or superseded PLIP runs remain part of true execution cost, while the 150 current protonated analyses support scientific conclusions. Per-call IDs, parent calls, stages, timestamps, statuses, parameters, and visible CPU times are preserved in {link('final/tool-trace.csv', 'tool-trace.csv')}.

## Resource Telemetry

| Measured Metric | Value & Scope |
|---|---|
| Total execution wall-clock time | {metrics['wall_seconds']:.3f} s ({duration(metrics['wall_seconds'])}) |
| External generation job lifecycle | {remote['lifecycle_seconds']:.3f} s ({duration(remote['lifecycle_seconds'])}) |
| Initial queue wait time | {remote['initial_queue_seconds']:.6f} s |
| Union of synchronous non-polling local intervals | {metrics['synchronous_operation_interval_union_seconds']:.3f} s (logged local operations only) |
| Cumulative child CPU across successful external commands | {metrics['successful_external_command_cpu_seconds']:.3f} s ({duration(metrics['successful_external_command_cpu_seconds'])}) |
| Summed remote `qvina` backend elapsed duration | {remote['internal_qvina_runtime_sum_seconds']:.3f} s (backend elapsed; not CPU or GPU time) |
| Peak visible recorder RSS | {metrics['max_observed_recorder_process_peak_rss_bytes']} bytes |
| Peak visible single-child RSS | {metrics['max_observed_single_child_peak_rss_bytes']} bytes |
| Remote main-process snapshot (22:23:06) | Cumulative CPU 06:40:29, current RSS 1,570,968 KiB (point snapshot) |
| Remote GPU observation | Early process observation ~794 MiB; integrated GPU time & peak unmeasured |
| Full remote job CPU / GPU seconds | `not_measured` |
| LLM tokens / monetary cost | `not_measured` |

Cumulative CPU sums only child-process deltas of successful external commands so nested wrappers are never double-counted; failed commands and main-session overhead are excluded. Because remote jobs ran concurrently with local analyses, lifecycle, synchronous-interval, and remote elapsed times overlap. RSS reflects a single visible process rather than concurrent whole-job memory. Complete telemetry fields and snapshots appear in {link('final/resources.json', 'resources.json')}.

## 18 Stages & Closed Verification Loops

| Stage | Predefined Objective | Final Status | Actual Scientific Decision |
|---|---|---|---|
{chr(10).join(stages)}

`completed_qualified` and `completed_rejected_*` denote completed decisions with preserved scope limits or negative outcomes. Per-stage evidence paths are indexed in {link('final/stage-ledger.json', 'stage-ledger.json')}.

Closed verification loops included reference redocking, interaction audit, and calibration revocation; single-point hypothesis generation, property/pose screening, two refinement rounds, and cross-conformation confirmation; JQ1 identity reconciliation, neutral (S)/(R) re-evaluation, and discrimination audit; de novo intake screening, explicit stereoisomer construction, matched docking, and independent-conformation confirmation; and retrosynthesis proposal auditing, forward graph replay, precursor repair, and exact-product verification. External generation ran asynchronously alongside literature, docking, and route audits.

## Key Calibration & Verification Findings

The four crystal structures comprise BRD4-BD1 (PDB 6SWN/6SWQ) and **BRD2-BD2** (PDB 6SWP/6SWO). Receptor chains, native ligands, and stereochemical identities were verified individually. Because dry-receptor Vina models omit the conserved structural water network described in [Gilan et al., Science 2020](https://doi.org/10.1126/science.aaz8455), docking scores cannot support water-mediated selectivity inference. Accessible main texts were read, while the original synthetic SI remained inaccessible as logged in the source records.

GSK778 native redocking in 6SWN achieved ~1.00-1.08 A top-1 heavy-atom RMSD, recovering the key Asn140 interaction in 3/3 seeds. By contrast, dry-receptor redocking of GSK046 in 6SWP shifted ~10 A at top-1 (with near-native poses ranked lower, unrecovered by Asn-contact reranking) and inverted BD1/BD2 preference. Consequently, numerical affinity, fold-selectivity, and potency pass/fail inference from docking scores were formally revoked.

Neutral active (S)-JQ1 was verified against PubChem CID 46907787, and inactive (R)-JQ1 was generated by inverting its single stereocenter ([Filippakopoulos et al., Nature 2010](https://doi.org/10.1038/nature09504)). In 6SWP, (S)-JQ1 recovered Asn contacts in 3/3 seeds vs. 0/3 for (R)-JQ1, yet Vina scores still favored (R)-JQ1 in 2/3 seeds. Initial protonated CCD JQ1 runs are archived separately as form-specific auxiliary records.

Cross-conformation confirmation used three independent seeds (`20261221`, `20261222`, `20261223`) at `exhaustiveness=32`. Both parent GSK778 and several analogues shifted poses in the alternative BD1 conformation; parent sensitivity prevented disqualifying analogues solely on alternative-conformation shifts. `trio_08` maintained 3/3 and 2/3 BD1 Asn contacts across 6SWN/6SWQ vs. 0/3 in both BRD2-BD2 structures; same-protein BRD4-BD1/BD2 assays remain the required experimental discriminator.

All **1,323 independently retained Vina poses** were reconstructed via Meeko, stripped of declared stereochemistry, reassigned directly from 3D coordinates, and verified to match input InChIKeys identically ({link('candidates/pose-chemical-identity-audit.json', 'pose-chemical-identity-audit.json')}).

## Generation & Screening Audit

FragGen received a para-growth anchor preserving the GSK778 core and both stereocenters and returned five fragment-conditioned structures (without pocket coordinates). The external TrioMol2 job received the exact 6SWN pocket and ran ten 200-visit MCTS searches (each tree recording 200 first-level visits; 1,834 exported nodes; node rollouts reuse backend evaluations, so node counts and docking calls are tracked separately).

All **4,485 distinct `qvina` backend call files** referenced by the trajectories were verified present and completed (`cpu=1`, `exhaustiveness=1`, `num_modes=5`; 52 records noted Kekulization warnings; scores analyzed separately from local exhaustiveness 16/32 Vina runs), and all ten final structures matched their backend input records. Internal generative-model call counts remain `not_measured`.

The initialization table contained 16 generic entries (15 unique structures, `has_affinity=False`); none of the ten returned structures overlapped those seeds in connectivity. Seven structures had fully specified stereochemistry, while two tetrahedral centers and one double bond were unspecified. Following the preregistered cap (<=2 parents / <=4 forms), both explicit enantiomers of `trio_01` and fully specified `trio_08` were evaluated. `trio_01` (R/S) achieved 0/3 and 1/3 initial BD1 Asn contacts (with S giving 3/3 in BD2) and was halted; `trio_08` was retained as an exploratory scaffold after multi-conformation and retrosynthesis checks ({link('trio/selection-decision.json', 'selection-decision.json')}, {link('trio/trajectory-audit.json', 'trajectory-audit.json')}).

## Prioritized Designs, Matched Controls & Experimental Plan

| Priority / Role | Design | Identifier | MW | cLogP | TPSA | Neutral Model logS |
|---|---|---|---:|---:|---:|---:|
{chr(10).join(table)}

Reported logS values are AqSolDB point estimates for the declared input forms (neutral/cationic shifts vs. parent: `+0.783/+0.818` for hydroxymethyl; `+1.769/+1.852` for hydroxymethyl + para-aza) and are not converted into physiological solubility fold-gains. Most GSK778 derivatives retain elevated hERG/CYP screening signals; small numerical shifts are not interpreted as safety improvements.

Of 288 ADMET outputs, 271 fell within physical bounds; 16 negative clearances and `trio_08` PPBR = `101.299%` were excluded without clipping.

| Priority | Design | Rationale | Key Failure Modes | Most Informative Next Experiment |
|---|---|---|---|---|
{chr(10).join(experimental)}

Confirm material identity, purity, absolute configuration, and soluble assay concentration first. Prospective go/no-go thresholds require same-batch BRD4-BD1 potency within 3x of GSK778, measured BRD4-BD2/BD1 selectivity ratio within 3x of parent, and >=3x measured solubility gain at pH 6.5/7.4 (confirmed orthogonally by SPR) prior to permeability, efflux, metabolite, hERG electrophysiology, and CYP3A4 profiling ({link('final/experimental-plan.json', 'experimental-plan.json')}).

Verified 2D coordinates passing round-trip InChIKey checks for all 11 structures (5 designs + 6 comparators/controls) are exported in {link('final/shortlist.csv', 'shortlist.csv')} and {link('final/shortlist.sdf', 'shortlist.sdf')}.

## Retrosynthesis & Independent Audit

Eighteen DirectMultiStep calls (9 targets x *flash*/*explorer*) returned 78 target-rooted route proposals (215 steps; shared sub-routes are not counted as 78 independent syntheses). Forward reaction-graph replay recovered 84 GSK778-series steps using Suzuki, Boc deprotection, and SNAr transforms (uncovered steps are not treated as failed reactions).

Nine distal chiral-precursor inversions in the GSK778 series were detected and repaired to restore exact target graphs. Seven new-scaffold proposals (18 steps) were audited with five additional transforms (amide coupling, ester hydrolysis, nitro reduction, N-methylation, O-alkylation), recovering 17/18 steps; an erroneous ring-aza/des-nitro quinolinone precursor in *explorer* route 4 was replaced with the verified nitro-quinolinone precursor to restore the exact target graph.

Raw model outputs are preserved. Forward graph replay does not verify catalysts, conditions, yields, regioselectivity, or commercial precursor availability. Independent review also noted protecting-group, competing-hydroxyl, and advanced-intermediate gaps, as well as N-modification precedents ([Mohammed et al., ACS Chem. Biol.](https://doi.org/10.1021/acschembio.4c00505); [PDE9 beta-difluoro study](https://doi.org/10.1039/C8MD00114F)).

## In-Flight Adapter Fixes & Audit Entry Point

Three toolchain bugs encountered during execution were autonomously diagnosed, repaired, and regression-tested by FROGENT: (1) protomer parent-graph ordering sensitivity to explicit hydrogens; (2) Meeko `H-PARENT` indexing and kekulized PDB `CONECT` export; and (3) PLIP halogen-bond donor field parsing (`don_idx`). Regression suites passed 21 tests twice in-session; final deliverable validation is archived in {link('final/validation.json', 'validation.json')}.

Read-only AST inspection of deployed providers verified FragGen autoregressive sampling, DirectMultiStep model beam search, and ADMET checkpoint inference; three owned local SSH forwards (`19002`, `19003`, `19004`) were closed and verified without stopping the shared SSH master.

Starting commit was `40aadd1ee5c996fb4eec6b1a30bc37e32c83cc8e`, run directory is `{run.directory}`, and complete deliverables are indexed in {link('final/artifact-manifest.json', 'artifact-manifest.json')}.

Read-only verification entry point:

```bash
env PYTHONDONTWRITEBYTECODE=1 runtime/long_horizon/brd4-bd1-20261214/venv/bin/python scripts/audit_long_horizon_case.py --route-analysis synthesis/reaction-replays-final.json
```

## Manuscript Summary Paragraph

We conducted a prospective, independent FROGENT long-horizon scientific campaign invoking FROGENT adapters and live scientific providers to prioritize experimentally testable BRD4-BD1 designs. The workflow reached decisions across 18 dependent stages and two molecular-refinement rounds over {metrics['wall_seconds']/3600:.2f} hours. Its instrumented trace contained {metrics['instrumented_tool_starts']} tool-start events, with workflow wrappers, executable commands, scientific operations, transport, and polling reported separately. An optional external generation task produced ten structures through ten requested 200-iteration searches; its exported trees each contained 200 first-level visits, and 4,485 distinct `qvina` backend call records were reconciled with the trajectory. Independent validation retained 147 Vina results comprising 1,323 poses, 150 current PLIP analyses, 288 property outputs across 24 specified forms, and 78 route proposals. Every independently retained pose passed exact graph and coordinate-stereochemistry checks. Reference calibration rejected numerical binding/selectivity inference from the docking scores, 17 physically invalid property outputs were excluded, and stereochemical or constitutional precursor errors received exact graph-level corrections. The final deliverables prioritize matched property hypotheses and distinct exploratory scaffolds with explicit falsification experiments. Biological activity and selectivity remain experimentally unmeasured; model token usage and integrated remote CPU/GPU consumption were unavailable.
"""
    destination = (ROOT / "docs/case-studies/brd4-bd1-20261214.md").resolve()
    destination.relative_to(ROOT)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(report)
    print(json.dumps({"report": str(destination), "characters": len(report)}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "finish", "render", "verify"])
    arguments = parser.parse_args()
    run = CaseRun(ROOT / "runtime/long_horizon/brd4-bd1-20261214")
    {"prepare": prepare, "finish": finish, "render": render, "verify": verify}[arguments.action](run)


if __name__ == "__main__":
    main()
