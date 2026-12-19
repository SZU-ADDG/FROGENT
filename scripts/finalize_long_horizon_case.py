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
    ("gsk778_hydroxymethyl", 1, "primary_matched_design", "羟甲基单点修改", "以最小结构修改降低计算脂溶性并提高溶解度模型输出；保留原有两个立体中心。", "醇氧化或结合代谢、跨构象姿态变化及共同的 hERG 模型信号。", "与 GSK778 同批测定真实溶解度和 BRD4 BD1/BD2 结合；验证溶解度增益是否伴随结合保留。"),
    ("r1_hydroxymethyl_para_aza", 2, "combined_property_hypothesis", "羟甲基与对位氮组合", "中性与阳离子形式均提供较强溶解度模型增益，可检验两个修改的加和性。", "TPSA 增至约 111，可能损失通透性；亲和力、选择性和安全性仍待测定。", "与羟甲基和单独对位氮修改作匹配比较，联合测定结合、真实溶解度及通透性。"),
    ("r2_hydroxymethyl_cyclopropylethyl", 3, "exploratory_matched_design", "环丙基乙基探索方案", "分子量降至约 462，计算脂溶性下降，保留碱性吡咯烷和明确手性。", "独立 BD1 构象中的位置变化较大，hERG 模型信号仍高；合成路线使用经修正的手性前体。", "先测 BRD4 BD1 直接结合并与母体比较，再决定是否投入完整性质测试。"),
    ("trio_08_assigned", 4, "exploratory_alternative_scaffold", "外部生成的新骨架", "两个 BD1 构象分别出现 3/3 和 2/3 次 Asn 接触，为不同骨架提供可检验的识别假设。", "溶解度模型输出较差，PPBR 超出物理范围；缺少实验活性及同蛋白域选择性证据。", "先确认溶解的实际测定浓度，再测 BRD4 BD1/BD2 结合并作正交 SPR 与干扰排查。"),
    ("fraggen_03", 5, "exploratory_fragment_growth", "对位酰胺生成方案", "保留 GSK778 化学骨架与手性，阳离子形式的初始 BD1 姿态保留 Asn 接触。", "分子量约 555；仅阳离子形式完成初始 BD1 姿态检查，性质改善及选择性尚未建立。", "先作溶解度与 BRD4 BD1 结合的匹配测试，再判断新增酰胺的净收益。"),
    ("gsk778_para_aza", 0, "single_edit_comparator", "对位氮单点比较", "为组合修改提供可解释的单点比较。", "氮杂芳环可能改变结合方向和通透性。", "与母体、羟甲基及组合修改构成同批匹配实验。"),
    ("gsk778_n_acetyl_control", 0, "mechanistic_perturbation", "N-乙酰机制扰动", "检验吡咯烷氮修饰的作用；活性状态尚未测定。", "质量和脂溶性增加；N-修饰先例使其不能预先标注为失活对照。", "直接测定结合和域选择性，比较修改前后的实测差异。"),
    ("GSK778", 0, "parent_reference", "GSK778 母体", "匹配化学和实验比较的已发表母体。", "本案例未重新测定其生物活性。", "每批实验实测母体曲线、溶解度和有效浓度。"),
    ("GSK046", 0, "domain_reference", "GSK046 域对照", "已发表的 BD2 选择性参考，用于检查域区分能力。", "Vina 在本案例中未可靠恢复其最高评分原生姿态。", "在同批 BRD4 BD1 和 BRD4 BD2 实验中测量参考曲线。"),
    ("JQ1_positive_S_neutral", 0, "pan_BET_reference", "中性 JQ1 活性构型", "经 PubChem 与原始主文核实的 S 构型泛 BET 对照。", "本案例的评分未在全部条件下可靠区分对映体。", "与 R 构型配对测定，检查实验与计算的构型区分。"),
    ("JQ1_negative_R_neutral", 0, "stereochemical_reference", "中性 JQ1 反向构型", "由核实的 S 结构显式反转唯一立体中心，作为已发表弱活性构型的精确结构对照。", "该精确结构由本案例推导，不能归因于原始生成器。", "与 S 构型作匹配结合测定，并确认材料的绝对构型。"),
]

STAGES = [
    ("completed", "hybrid 任务：在保留 BRD4 BD1 结合的前提下提出性质优化与域反筛方案。", ["protocol.json"]),
    ("completed", "检索原始研究、参考化合物、结构机制及相反证据。", ["literature/follow-up.json", "independent/literature-review.json"]),
    ("completed_qualified", "阅读可获得的原始主文；原始合成补充文件未取得，相关条件保持未核实。", ["literature/gilan-2020-source.json", "literature/filippakopoulos-2010-source.json", "literature/gilan-2020-supplement-source.json"]),
    ("completed", "核实四个晶体结构、蛋白域、链映射、配体连接及手性。", ["structures/6SWN/binding.json", "structures/6SWP/binding.json", "structures/6SWQ/binding.json", "structures/6SWO/binding.json"]),
    ("completed_qualified", "确定原配体中心口袋并比较局部残基和水环境；当前对接使用干燥受体。", ["structures/pocket-environments.json"]),
    ("completed", "核实 GSK778/GSK046 和 JQ1 的精确形式；补充中性 JQ1 S/R 配对对照。", ["references/JQ1-PubChem-response.json", "references/JQ1-neutral-panel.json"]),
    ("completed_qualified", "准备受体和显式分子形式；枚举微状态后进行化学筛选，未估计实际状态布居。", ["microstates/curation-policy.json", "candidates/charge-panel.json"]),
    ("completed_rejected_inference", "GSK778 原生重对接通过，GSK046 最高评分姿态与域区分失败；撤销从分数推断亲和力或数值选择性的用途。", ["calibration/redocking.json", "calibration/interaction-selection.json", "calibration/JQ1-control-decision.json"]),
    ("completed", "提出四个单点修改，并记录保留原始骨架与手性的设计依据。", ["independent/design-hypotheses.json", "candidates/characterization.json"]),
    ("completed", "FragGen 返回五个结构；独立外部任务完成十个搜索，轨迹与 4485 条后端调用记录互相核对。", ["candidates/fraggen-raw.json", "trio/latest.json", "trio/trajectory-audit.json"]),
    ("completed", "核查全部新结构、未指定手性、警报及种子复用；1323 个独立复算姿态的精确结构和三维手性检查通过。", ["trio/intake.json", "trio/selection-decision.json", "candidates/pose-chemical-identity-audit.json"]),
    ("completed_qualified", "执行相同条件的三随机种子候选对接；结构信号受参考校准结论约束。", ["candidates/round-0-screen.json", "candidates/refinement-screen.json", "candidates/trio-validation-results.json"]),
    ("completed_qualified", "完成全部 147 个最高排名姿态及三个替代姿态的 PLIP 检查；BD2 结构属于 BRD2。", ["candidates/interaction-coverage.json", "candidates/charge-screen.json"]),
    ("completed_rejected_invalid_outputs", "24 种分子形式产生 288 项性质输出；排除 16 项负清除率和一项超过 100% 的 PPBR。", ["properties/endpoint-metadata.json", "properties/admet-range-audit.json"]),
    ("completed", "完成两轮结构修改与筛选；停止性质假设未获支持的方向，保留环丙基方案为探索候选。", ["candidates/refinement-decision.json", "candidates/round-2-decision.json"]),
    ("completed_qualified", "使用独立随机种子、两个额外受体构象和更高 exhaustiveness 检查最终候选；保留跨构象失败信息。", ["candidates/confirmation-results.json", "candidates/round-2-confirmation-results.json", "candidates/trio-confirmation-results.json"]),
    ("completed_qualified", "检查 78 条路线提案和 215 个步骤；修正九种手性前体错误及一处新骨架母核错误，均恢复精确目标图。", ["synthesis/reaction-replays-final.json", "synthesis/precursor-stereo-repairs-r2-inclusive.json", "synthesis/trio-scaffold-route-audit.json", "independent/synthesis-review.json"]),
    ("completed", "交付五个设计优先级、六个匹配参考或对照、明确实验判据及分层资源记录。", ["final/shortlist.csv", "final/shortlist.sdf", "final/experimental-plan.json", "final/resources.json", "final/tool-trace.csv", "final/artifact-manifest.json"]),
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
    return f"{value // 3600} 小时 {(value % 3600) // 60} 分钟 {value % 60} 秒"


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
    table = [f"| {row['priority'] or '对照'} | {row['label']} | `{row['id']}` | {row['MW']:.2f} | {row['cLogP']:.2f} | {row['TPSA']:.2f} | {row['model_logS'] if isinstance(row['model_logS'], str) else format(row['model_logS'], '.3f')} |"
             for row in decisions]
    experimental = [f"| {row['priority']} | {row['label']} | {row['rationale']} | {row['failure_mode']} | {row['first_falsification_experiment']} |"
                    for row in decisions if row["priority"]]
    def link(name, label=None):
        return f"[{label or name}]({run.directory / name})"
    report = f"""# BRD4 BD1 长程科研案例：结构、性质与合成验证

最终优先合成并测试 GSK778 羟甲基单点修改及羟甲基/对位氮组合修改；环丙基乙基修改、新生成的 `trio_08` 骨架及对位酰胺增长方案列为探索候选。执行覆盖 18 个相互依赖的阶段和两轮结构修改，保留了评分校准失败、无效性质预测和错误合成前体。所有生物活性、同蛋白域选择性及安全性测量均为后续实验。

## 执行区间与统计范围

执行记录从北京时间 **{local_time(metrics['started_at_utc'])}** 至 **{local_time(metrics['completed_at_utc'])}**，实际墙钟时间 **{duration(metrics['wall_seconds'])}**。结束点对应全部计算分支、候选决策及精确结构交付完成；本报告渲染和统计导出位于该结束点之后。

本次模式为 **Codex 监督下使用 FROGENT adapters 和真实科学 MCP providers 执行科研任务**。执行中修复了 adapters。两位原生子代理显式使用 `gpt-6-luna`、`reasoning_effort=max`，分别承担原始文献与独立路线审查、药化假设与修改建议。该模式、软件改动和测量边界见 [执行边界]({ROOT / 'evaluation/long_horizon/execution-boundary.json'})。TrioMol2 是本次新增的外部探索分支；原稿件组件归属见相同文件，历史任务结果未进入此次案例。

| 实际产物或操作 | 数量 |
|---|---:|
| 已到达决策的阶段 | 18 |
| 已执行的分子修改轮次 | 2 |
| 外层记录的工具调用开始事件 | {metrics['instrumented_tool_starts']} |
| 外层记录完成 / 失败 / 未闭合 | {metrics['instrumented_tools_completed']} / {metrics['instrumented_tools_failed']} / {len(metrics['unmatched_tool_starts'])} |
| 不同记录工具名称 | {metrics['distinct_recorded_tool_names']} |
| 远端 qvina 后端调用记录 | {remote['internal_qvina_backend_call_records']} |
| 独立 Vina 结果 / 保留姿态 | {outputs['vina_runs']} / {outputs['vina_poses']} |
| 当前带氢 PLIP 分析 | {outputs['plip_current_analyses']} |
| ADMET 分子形式 / 端点输出 | {outputs['admet_chemical_forms']} / {outputs['admet_endpoint_outputs']} |
| 合成 provider 调用 / 路线提案 / 步骤 | {outputs['route_provider_calls']} / 78 / 215 |

外层调用包括嵌套 workflow、实际可执行程序、科学操作、MCP 传输和轮询。它们属于不同记录层级；工具名称数量也不等于独立软件包数量。远端 4485 条 qvina 记录以独立调用文件去重，单列于外层事件。主会话编排、原生代理内部使用量和部分网页操作未进入主记录器，全会话工具总量与 Token 成本记为 `not_measured`。

| 记录层级 | 开始事件 | 失败事件 |
|---|---:|---:|
{chr(10).join(layers)}

实际可执行程序调用与保留产物分别统计：{json.dumps(metrics['scientific_executable_attempts'], ensure_ascii=False)}。早期失败或已替代的 PLIP 分析仍属于真实执行成本，当前 150 份带氢分析用于科学结论。{link('final/tool-trace.csv', '逐次工具记录')} 保留调用 ID、父调用、阶段、开始和结束时间、状态、参数及可见 CPU。

## 资源

| 测量项目 | 结果与含义 |
|---|---|
| 整个执行区间墙钟时间 | {metrics['wall_seconds']:.3f} 秒，即 {duration(metrics['wall_seconds'])} |
| 外部生成任务生命周期 | {remote['lifecycle_seconds']:.3f} 秒，即 {duration(remote['lifecycle_seconds'])} |
| 任务最初排队时间 | {remote['initial_queue_seconds']:.6f} 秒 |
| 非轮询同步操作的区间并集 | {metrics['synchronous_operation_interval_union_seconds']:.3f} 秒；仅覆盖已记录操作 |
| 成功外部命令的子进程 CPU 累计 | {metrics['successful_external_command_cpu_seconds']:.3f} 秒，即 {duration(metrics['successful_external_command_cpu_seconds'])} |
| 远端 qvina 记录的耗时累计 | {remote['internal_qvina_runtime_sum_seconds']:.3f} 秒；属于后端 elapsed，不能当作 CPU 或 GPU 时间 |
| 记录器单进程最高可见 RSS | {metrics['max_observed_recorder_process_peak_rss_bytes']} bytes |
| 单个子进程最高可见 RSS | {metrics['max_observed_single_child_peak_rss_bytes']} bytes |
| 远端主进程运行中快照 | 22:23:06 时累计 CPU 06:40:29，当前 RSS 1570968 KiB；这是一张快照 |
| 远端 GPU | 早期观察到该任务进程占用约 794 MiB；积分 GPU 时间和峰值未测量 |
| 整个远端任务 CPU / GPU 秒数 | `not_measured` |
| LLM Token / 货币成本 | `not_measured` |

CPU 累计只汇总成功的外部命令子进程增量，嵌套 wrapper 的 CPU 增量不重复相加；失败命令和主会话开销未覆盖。远端任务与本地分析并行，生命周期、同步区间和后端累计时间存在重叠。RSS 表示一个进程的可见值，全任务并发总内存未测量。完整字段与运行中快照见 {link('final/resources.json', '资源统计')}。

## 18 个阶段及闭合的验证循环

| 阶段 | 预先定义的工作 | 最终状态 | 实际判断 |
|---|---|---|---|
{chr(10).join(stages)}

`completed_qualified` 和 `completed_rejected_*` 表示完成了判断并保留适用范围或否定结果。阶段证据路径逐项列于 {link('final/stage-ledger.json', '18 阶段证据表')}。

实际循环包括：参考结构重对接、相互作用复查与校准用途调整；单点假设、性质/姿态筛选、两轮结构修改与独立构象检查；JQ1 形式复核、中性 S/R 重算与判别能力复审；生成结构检查、显式立体形式构建、匹配复算与独立构象确认；合成提案、正向图重建、错误前体修正及精确结构复核。外部生成在文献、对接与路线检查期间异步运行，阶段间存在并行依赖。

## 决定最终解释的验证结果

四个结构为 6SWN/6SWQ 的 BRD4 BD1，以及 6SWP/6SWO 的 **BRD2 BD2**。受体、链映射、原配体和立体身份逐一核实。干燥 Vina 受体未模拟论文描述的结构水网络，因此其分数不支持水介导的数值选择性推断。[Gilan 等，Science 2020](https://doi.org/10.1126/science.aaz8455) 的可获得主文已阅读；原始合成补充文件未取得，读取范围见保存的来源记录。

GSK778 在 6SWN 的最高排名重对接重原子 RMSD 为约 1.00–1.08 Å，三个随机种子均恢复 Asn140 接触。GSK046 在 6SWP 的最高排名姿态偏离原生姿态约 10 Å，接近原生的姿态出现在较低排名；按 Asn 接触重排仍未恢复可靠最高排名。GSK046 的跨域评分还给出错误的域偏好。由此拒绝从当前分数换算亲和力、倍数选择性或候选活性通过。

中性 JQ1 活性 S 构型从 PubChem CID 46907787 核实，R 构型由该结构唯一立体中心反转得到。[Filippakopoulos 等，Nature 2010](https://doi.org/10.1038/nature09504) 的完整可获得主文支持这对构型作为活性/弱活性参考。6SWP 的 S 构型 Asn 接触为 3/3，R 构型为 0/3；评分有两组仍偏好 R 构型。最初 CCD 带正电的 JQ1 结果单独保留为特定形式的辅助结果。

两个新增受体构象使用 20261221/22/23 三个独立随机种子及 exhaustiveness 32。GSK778 母体和部分设计在替代 BD1 构象中出现较大姿态变化，母体同时失败使其不能直接判定新分子失活。`trio_08` 在 6SWN/6SWQ 的 Asn 接触分别为 3/3、2/3，在两种 BRD2 BD2 构象中均为 0/3；这些属于结构信号。同蛋白 BRD4 BD1/BD2 实验仍是域选择性判定依据。

所有 **1323 个独立 Vina 保留姿态**经 Meeko 重建，再清除声明的手性并由实际三维坐标重新分配手性，精确 InChIKey 全部与输入相同。此检查验证化学身份和指定构型，结合正确性由前述校准与实验边界约束。{link('candidates/pose-chemical-identity-audit.json', '逐姿态身份结果')} 保留全部明细。

## 生成与筛选

FragGen 接收一个保留 GSK778 骨架及两个立体中心的对位增长位点，实际返回五个结构；该调用使用片段条件，未输入口袋坐标。外部 TrioMol2 任务接收精确的 6SWN 口袋并执行十个请求预算为 200 的搜索。最终十棵树的第一层访问次数各合计 200，共导出 1834 个节点记录；节点携带的 rollout 证据会重复引用计算，节点数与对接调用数分别统计。

最终轨迹引用的 **4485 个不同 qvina 调用文件**均在当前任务中找到，后端记录均返回成功，52 条记录保留 Kekulization 警告。qvina 使用 CPU=1、exhaustiveness=1、num_modes=5；其源分数与本地 exhaustiveness 16/32 的 Vina 分数分开分析。十个最终结构和对应分数全部与各自的后端输入记录一致。内部生成模型调用次数及全部内部操作总数未测量。

初始化表有 16 条通用记录、15 个不同结构，亲和力字段为空，`has_affinity=False`。返回十个不同结构与这些种子的连接结构均不重复；这项检查的范围限于初始化表。七个返回结构无未指定的立体要素，另有两个四面体中心和一个双键构型待定。选择 `trio_01` 的两个显式对映体和无待定手性的 `trio_08`，共两个母体、三种形式，符合输出查看前记录的最多两个母体/四种形式预算。明确构型的 `trio_01_R/S` 是本案例新增假设。

`trio_01` 的 R/S 形式在初始 BD1 中的 Asn 接触分别为 0/3、1/3，S 形式在 BD2 为 3/3。较低的 hERG 模型信号未解决其目标识别问题，因此停止追加该方向。`trio_08` 经六次独立构象复算和两种路线模型检查后保留为探索候选；性质优化目标尚未由该骨架满足。来源、选择时点和原始轨迹见 {link('trio/selection-decision.json', '选择依据')} 与 {link('trio/trajectory-audit.json', '轨迹核查')}。

## 最终结构与实验排序

| 优先级/角色 | 设计 | 精确标识 | MW | cLogP | TPSA | 中性形式模型 logS |
|---|---|---|---:|---:|---:|---:|
{chr(10).join(table)}

logS 为指定输入形式的 AqSolDB 模型点估计；缺少分子特异的误差分布和实际状态布居，不据此报告生理溶解度倍数。羟甲基相对母体的中性/阳离子模型差值约为 +0.783/+0.818，组合修改约为 +1.769/+1.852。大多数 GSK778 衍生物的 hERG/CYP 模型筛查信号仍高，不能把小幅数值差异解释为安全性改善。

全部 288 项性质输出中 271 项位于已部署端点的物理取值范围内；16 项负清除率和 `trio_08` 的 PPBR=101.299% 被排除。原值保持保留，未裁剪为物理边界。

| 优先级 | 设计 | 推荐依据 | 核心失败模式 | 最有信息量的下一实验 |
|---|---|---|---|---|
{chr(10).join(experimental)}

首先确认材料身份、纯度、绝对构型和有效溶解浓度。同批测定 GSK778、GSK046 与匹配修改的 **BRD4 BD1 和 BRD4 BD2** 浓度响应，并以 SPR 等正交方法核查。项目提出的判据为：BD1 结合在母体三倍以内，实测 BRD4 BD2/BD1 比值在母体比值三倍范围内，羟甲基在匹配 pH 6.5/7.4 条件下达到至少三倍实测溶解度增益。它们属于待执行的项目判据。结合与溶解度符合要求后，再进行通透性、外排、代谢物、hERG 电生理和 CYP3A4 测定。完整方案见 {link('final/experimental-plan.json', '实验判据与顺序')}。

{link('final/shortlist.csv', '短名单 CSV')} 与 {link('final/shortlist.sdf', '精确结构 SDF')} 包含五个设计及六个比较/参考结构。SDF 使用明确标注的二维展示坐标，11 个结构均通过读回后的精确 InChIKey 校验。

## 合成路线与独立审查

九个目标各调用 Flash 和 Explorer，合计 18 次调用，返回 78 条路线提案、215 个步骤。78 个路线根节点均对应精确目标结构；这些条目可能共享路线，不能作为 78 条互相独立的化学路线。原先声明的 Suzuki、Boc 去保护及芳醚 SNAr 三种图变换覆盖并恢复 84 个步骤，剩余步骤中的未覆盖部分不等于反应失败。

在 GSK778 系列中识别出九种远端前体手性错误。逐一反转相应前体并正向重建，九种修正均恢复精确目标图。新骨架另有七条提案、18 个步骤，使用新增的酰胺偶联、酯水解、硝基还原、N-甲基化及 O-烷基化五种图变换单独核查：17 个步骤恢复预期结构。Explorer 路线 4 的第三步使用了额外含环氮且缺少硝基的错误母核，甲基化无法完成该变化；采用另一条提案中已有的正确硝基喹啉酮前体后，精确目标图得到恢复。

原始模型输出保持保留。上述正向图恢复不提供催化剂、条件、收率或制备成功率。新骨架的酰胺断键在图层面成立，喹啉酮/杂环前体的 N/O 化学选择性和高级中间体制备仍需建立。GSK778 原始补充合成材料未取得；高级母核及手性前体的完整制备未核实。独立 Luna 审查还指出保护基、竞争性羟基以及高级中间体的缺口。N-修饰已有保留体外结合的先例，因此 N-乙酰化结构保持为未验证机制扰动对照。[Mohammed 等，ACS Chemical Biology](https://doi.org/10.1021/acschembio.4c00505) 的可获得主文及方法已阅读，补充材料未读。β-二氟修改依据[相关 PDE9 原始研究](https://doi.org/10.1039/C8MD00114F)形成位置假设，未移用其数值 pKa。

## FROGENT 行为改善与复核入口

执行中修正三个实际工具链问题：微状态父图排序对显式氢计数敏感；Meeko H-PARENT 映射中的索引被误作 PDBQT 原子序号，且 PDB 连接需提供正确 Kekulé 键阶；PLIP 卤键字段需要支持实际 `don_idx` 名称。这些改动分别改善状态身份判断、含氢复合物重建及相互作用读取。相关测试在会话中两次各通过 21 项，原始测试输出位于主会话工具记录之外；科学输出的最终验证另见 {link('final/validation.json', '交付验证')}。

部署源码的只读 AST 检查确认 FragGen 使用实际自回归采样、DirectMultiStep 使用模型加载和 beam search、ADMET 使用 checkpoint 和预测路径；监听服务的工作目录与所查源码对应。实际运行权重版本及训练来源未暴露。三个本地转发端口 19002/19003/19004 已用精确取消操作关闭，并核实无监听；共享 SSH master 保留。

起始代码提交为 `40aadd1ee5c996fb4eec6b1a30bc37e32c83cc8e`，此次 adapter 和执行脚本改动尚未提交。运行目录为 `{run.directory}`。{link('final/artifact-manifest.json', '最终 manifest')} 列出产物和代码入口，保留原始任务数据及来源，不生成额外 bundle SHA 文件。

可只读复核最终统计：

```bash
env PYTHONDONTWRITEBYTECODE=1 runtime/long_horizon/brd4-bd1-20261214/venv/bin/python scripts/audit_long_horizon_case.py --route-analysis synthesis/reaction-replays-final.json
```

## 可用于稿件的方法与案例段落

We conducted a prospective, Codex-supervised scientific case using FROGENT adapters and live scientific providers to prioritize experimentally testable BRD4 BD1 designs. The workflow reached decisions across 18 dependent stages and two molecular-refinement rounds over {metrics['wall_seconds']/3600:.2f} hours. Its instrumented trace contained {metrics['instrumented_tool_starts']} tool-start events, with workflow wrappers, executable commands, scientific operations, transport and polling reported separately. An optional external generation task produced ten structures through ten requested 200-iteration searches; its exported trees each contained 200 first-level visits, and 4,485 distinct qvina backend call records were reconciled with the trajectory. Independent validation retained 147 Vina results comprising 1,323 poses, 150 current PLIP analyses, 288 property outputs across 24 specified forms, and 78 route proposals. Every independently retained pose passed exact graph and coordinate-stereochemistry checks. Reference calibration rejected numerical binding/selectivity inference from the docking scores, 17 physically invalid property outputs were excluded, and stereochemical or constitutional precursor errors received exact graph-level corrections. The final deliverables prioritize matched property hypotheses and distinct exploratory scaffolds with explicit falsification experiments. Biological activity and selectivity remain experimentally unmeasured; model token usage and integrated remote CPU/GPU consumption were unavailable.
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
