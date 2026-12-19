# 从软骨再生愿望到靶点发现与实验决策

案例 `cartilage-wish-20261215` 从“让受损关节重新长出有承重能力的软骨，尽量减少反复注射”开始。起始时靶点、干预方式和化合物均未指定；本案例选择成人膝关节 OA 及残留软骨作为可检验范围。最终优先使用已知 R-SW209415 等 HPGD 工具化合物，检验局部、可逆抑制能否在洗脱后维持承重基质改善，同时将 FGF18 作为具有临床结构证据的独立比较方案。两轮新分子设计保留四个按实验信息价值排序的探针。

## 实际执行与统计

记录开始于 `2026-12-15T04:43:22.462774+00:00`，科研分支结束于 `2026-12-15T07:12:08.357425+00:00`，任务结束于 `2026-12-15T07:13:58.251096+00:00`。记录区间为 **9035.788 秒（2.510 小时）**，包含实际检索、数据分析、代码修复、验证与科学判断；没有为增加时长而加入等待或重复实验。

| 统计项目 | 实际结果 |
|---|---:|
| 外层工具开始事件 | 451 |
| 含嵌套层的全部工具开始事件 | 852 |
| 全部完成 / 失败 / 未闭合调用 | 841 / 11 / 0 |
| 不同记录工具名称 | 52 |
| 独立公开表达数据集 / 深度比较靶点 | 3 / 6 |
| 新设计形式 / 不同新设计连接结构 | 12 / 11 |
| 完成的 Vina 结果 / 恢复并核查的姿态 | 120 / 1,077 |
| PLIP 分析 | 24 |
| ADMET 形式 × 端点 | 19 × 12 = 228 |
| 排除的物理范围无效性质输出 | 9 |
| 等总剂量运输敏感性情景 | 72 |
| 合成路线提案 / 步骤出现次数 / 不同变换 | 45 / 114 / 48 |
| 限定变换精确恢复步骤次数 / 具体前体修正 | 83 / 2 |

完成的外层调用记录了自身 CPU **30.253 秒**和子进程 CPU **4985.222 秒**。只累加外层调用，避免嵌套计算重复。失败调用及记录外工作的 CPU 未测量。观察到的单个进程最大 RSS 为 **1,052,049,408 字节**，子进程最大 RSS 为 **868,007,936 字节**；这些数值不能作为全机并发内存。

两个文献 reader 使用明确配置的 `gpt-6-luna/max`。靶点 reader 已知 37 次网页调用，其中 14 次检索；临床 reader 的 05:53:18 UTC 快照记录 69 次工具事件，后续窄查另报告 4 次网页调用。这些部分统计与主 recorder 分开，不能合并为完整会话总次数。Token、LLM 费用、远端 GPU 时间、远端 provider 的 CPU/内存及整机能耗均为 `not_measured`。完整定义与逐次记录见 [resource-statistics.json](../../runtime/long_horizon/cartilage-wish-20261215/final/resource-statistics.json)、[tool-calls.csv](../../runtime/long_horizon/cartilage-wish-20261215/final/tool-calls.csv)。

## 靶点发现与反证

Open Targets 的 6,171 个 OA 关联用于候选发现，其中混合疾病风险、发育、疼痛与既有治疗信息。提供方顺序没有直接充当再生靶点排序。最终比较 HPGD、FGF18、ALDH1A2、GDF5、ADAMTS5 和 CLK2，并按成人修复机制的可证伪性作出实验优先级判断。FGF18 具有人体结构终点证据，临床成熟度高于新 HPGD 再生假设；HPGD 被选为本案例最先进行的机制证伪实验。

HPGD 优先级来自成年小鼠干预及七日人 OA 外植体的酶活、基质与硬度读数。[Science 原始研究](https://pubmed.ncbi.nlm.nih.gov/41308124/) 公开表达数据没有提供稳健过表达复现：GSE114007 的 18 正常/20 OA 在年龄、性别、平台校正后，HPGD 差异为 0.713 log2(CPM+0.5)，95%CI 0.005–1.420，选择基因族 q=0.131；年龄重叠不足且伪计数敏感。GSE57218 的 33 对同关节组织中 HPGD 差异为 −0.034 VST/RSN 单位，95%CI −0.087–0.019，q=0.260；关节类型混合，不能全部标为膝关节。GSE104782 的 1,464 个接受细胞中仅 8 个检出 HPGD，且没有正常对照，只能用于定位和技术检出范围判断。计算方法和逐基因结果见[独立分析目录](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics)。

HPGD 终身双等位基因缺失的人类骨关节表型、2024 年低选择性抑制剂摘要中的相反结果，以及 PGE2 相关炎症/痛敏问题均保留。原始软骨研究的小鼠局部方案每周两次、连续四周；人外植体连续七日、隔日补药。本案例没有据此推断稀疏注射或停药后长期承重修复。[人类 HPGD 缺失研究](https://pubmed.ncbi.nlm.nih.gov/18500342/)、[相反干预摘要](https://doi.org/10.1016/j.jacl.2024.04.109)

FGF18/sprifermin 的 FORWARD 研究支持持续到五年的 MRI 厚度差异，总体疼痛分离与材料力学恢复仍需分别评价。ALDH1A2 与 GDF5 的遗传优先级支持疾病因果机制，治疗方向还需要成年组织的剂量和空间控制。ADAMTS5 与 CLK2 分支保留临床阴性和靶点特异性问题，未将一个多靶点化合物的结果直接推广为所有干预方式的结论。[FORWARD 二年研究](https://pubmed.ncbi.nlm.nih.gov/31593273/)、[五年随访](https://pubmed.ncbi.nlm.nih.gov/33962962/)

![六靶点在两个公开数据集中的估计差异及95%区间](../../runtime/long_horizon/cartilage-wish-20261215/figures/target-expression.png)

图中两个面板使用不同单位。误差线为各分析的 95% 区间，年龄混杂、供者配对及多重比较范围见原始分析文件。两种分析均不支持将 HPGD 过表达作为本案例的独立结论。

## 化学、结构与两轮验证

采用人 HPGD 的 9PFL/9PFM 实验结构，分别核对化合物 1、R-SW209415、NAD、CCD 图与原始坐标。9PFM 的 SWL 沉积表示与发表的 R-sulfoxide 不同，使用 PubChem 精确身份恢复键级/电荷，并由原有三维坐标独立核对手性；没有移动沉积重原子。NAD 按官方 CCD 的明确电荷和质子化图保留，论文 NADH 孵育与沉积 NAD 状态的差异进入限制条件。水分子移除的对接不能用于水置换自由能判断。[9PFL](https://www.rcsb.org/structure/9PFL)、[9PFM](https://www.rcsb.org/structure/9PFM)、[结构与药化原始论文](https://doi.org/10.1021/acs.jmedchem.5c01231)

两结构各三个种子的原生配体首位 RMSD 为 **0.662–1.031 Å**，均达到预定 2 Å 门槛。已知强弱配对的平均 Vina 分差只有 0.111 kcal/mol，种子波动重叠；后续只将其用于几何兼容性。没有把分数转换为亲和力。保留 NAD 的新 preparer 通过 3 项真实结构/Meeko/Vina 测试，既有 dynamic Vina 与 PLIP 分别通过 8 项和 6 项回归检查。

![保留NAD的原生配体重对接校准](../../runtime/long_horizon/cartilage-wish-20261215/figures/native-redocking.png)

柱形为三个种子的均值，误差线为种子间样本 SD，范围反映搜索随机性。RMSD 在沉积蛋白坐标系中计算，没有对配体拟合。

第一轮改变已知结构的溶剂侧 N 取代基；第二轮依据真实性质输出、构象分歧及离子化问题生成短酰胺、醇链长度和带电比较方案。标准 InChIKey 会合并部分质子化位置，最终身份检查因此同时要求规范 SMILES、InChIKey 和指定三维手性一致。近中性 pH 下不合理的酰胺氮质子化没有进入选择。所有 **1,077 个**恢复姿态通过独立终检。

高强度复核使用两个结构、三个新种子和 exhaustiveness=32。下表中的 Vina 数值只用于复查搜索结果，核心 RMSD 使用保留的 13 原子骨架；9PFM 的参照由同源蛋白 Cα 配准转移。已知母体在第二构象中也出现偏移，构象差异与静态模型限制会影响所有衍生物。

| 结构形式 | 蛋白 | Vina均值 ± 种子SD，kcal/mol | 三个种子的核心RMSD，Å |
|---|---|---:|---|
| compound1 | 9PFL | -13.296 ± 0.241 | 1.004, 0.382, 0.975 |
| compound1 | 9PFM | -11.606 ± 0.074 | 2.271, 0.714, 2.309 |
| r1_Nhydroxyethyl | 9PFL | -12.157 ± 0.313 | 0.639, 0.642, 0.690 |
| r1_Nhydroxyethyl | 9PFM | -10.895 ± 0.416 | 2.311, 2.384, 0.808 |
| r2_Nmethylcarbamoylmethyl | 9PFL | -12.729 ± 0.403 | 0.616, 0.350, 0.637 |
| r2_Nmethylcarbamoylmethyl | 9PFM | -10.876 ± 0.150 | 2.323, 2.312, 2.325 |
| r2_Nhydroxypropyl | 9PFL | -11.961 ± 0.417 | 0.436, 0.764, 0.511 |
| r2_Nhydroxypropyl | 9PFM | -10.390 ± 0.612 | 0.868, 0.902, 2.346 |
| r2_Ndimethylaminoethyl_Hplus | 9PFL | -11.253 ± 0.220 | 0.917, 0.599, 0.555 |
| r2_Ndimethylaminoethyl_Hplus | 9PFM | -10.421 ± 0.190 | 2.280, 2.295, 2.297 |

## 后续实验探针优先级

已知 R-SW209415 优先承担功能因果检验，SW033291 用于接近已发表软骨研究的比较，化合物 1 保持结构和药化基线。以下四项是尚无实测活性的新设计探针；不作化学新颖性、优于母体或候选药物成立的结论。

| 优先级 | 结构形式 | 预期信息与收益 | 主要代价 |
|---:|---|---|---|
| 1 | r1_Nhydroxyethyl | Small neutral polar change with all three sub-0.7A 9PFL cores; tests aqueous compatibility without introducing a strongly basic group. | Predicted solubility difference from parent is below provider MAE; 9PFM poses shift and cellular entry is unknown. |
| 2 | r2_Nhydroxypropyl | Matched alcohol-length probe predicts logS -2.867 versus parent -3.623; all three new primary cores remain below0.8A and two of three secondary cores below1A. | Extra rotor, unverified alcohol metabolism and an invalid negative predicted hepatocyte clearance; 9PFM sensitivity remains. |
| 3 | r2_Nmethylcarbamoylmethyl | Short neutral amide tests a distinct hydration/lattice tradeoff while retaining all three new primary cores below0.65A. | TPSA101 and added amide may impair cell entry or increase lattice energy. Small logS gain0.205; all three new secondary cores shift about2.3A, so initial favorable secondary poses did not persist. |
| 4 | r2_Ndimethylaminoethyl_Hplus | Explicit +1 comparator tests charge-sensitive poses and measured matrix/free-drug partition against the neutral parent. | Charge changes model outputs without establishing solubility or retention; both predicted clearance outputs are physically invalid and excluded. |

19 种明确形式的 228 项 ADMET 输出中，9 项负清除率或超范围蛋白结合率被排除，原值保留。醇侧链的小幅 logS 差异需结合 provider 的 0.674 MAE；带电结构的较高预测 logS 需要真实 pH/盐型与溶解度测量。Caco2/PAMPA 不能替代软骨深层或细胞内游离暴露。

两种合成 provider 的 45 条提案共享步骤，包含 48 种不同变换。83/114 步次由明确的反应图变换精确恢复，21 条提案的所有已列步骤均可恢复，但仍依赖复杂高级中间体。8 条提案存在未列明重元素来源。对错误的无氟双苯并噁嗪酮前体、以及缺少稠合环原子的单环前体分别作出具体修正，两项正向图重建均恢复精确产物。未覆盖的图变换与反应失败分开记录；完整制备、N/O 区域选择性、产率和前体可购性没有验证。原始论文也说明该 triazolopyridone 片段的合成限制，并将中间体制备导向本次未读取的 SI。

## 给药愿望的定量检验

完成 72 项扩散、可逆结合、滑液清除和等总剂量释放情景。最大相对质量守恒误差 1.96×10⁻⁶；40 到 80 网格的深层峰值相对差异 0.024%。这些为敏感性模拟，全部参数未拟合具体候选或患者。相同总剂量下，有限释放改变峰值与时间分布，不能自动增加深层有效暴露。基质结合也会延缓游离药物到达深层。

![等总剂量下的软骨深层游离暴露模拟](../../runtime/long_horizon/cartilage-wish-20261215/figures/exposure-scenarios.png)

图中 D=0.36 mm²/h、结合迟滞系数10、滑液清除半衰期2小时。薄、厚软骨情景分别归一化，不代表跨物种等剂量。临床注射间隔保持未确定。最先测量深度分层与细胞内游离药物、HPGD 酶活和洗脱可逆性，再决定脉冲、重复或有限释放方案。

## 22阶段证据与决策

| 阶段 | 工作 | 实际结果及决策 | 主要证据 |
|---|---|---|---|
| 01 | 愿望转为治疗目标与验收终点 | 将愿望限定为成人 OA、停药后承重基质与减少给药偏好。 | [protocol.json](../../runtime/long_horizon/cartilage-wish-20261215/protocol.json) |
| 02 | 疾病、病程与适用患者定义 | 限定残留软骨患者；分别评价疼痛、功能、滑膜与骨。 | [protocol.json](../../runtime/long_horizon/cartilage-wish-20261215/protocol.json) |
| 03 | 机制假设与候选靶点发现 | 6171 个疾病关联用于发现候选；保留提供方顺序。 | [targets/open-targets-ranked.json](../../runtime/long_horizon/cartilage-wish-20261215/targets/open-targets-ranked.json) |
| 04 | 人类遗传与因果方向核查 | 独立核查人类遗传与成年期干预方向。 | [reviews/target-evidence.json](../../runtime/long_horizon/cartilage-wish-20261215/reviews/target-evidence.json) |
| 05 | 人类软骨转录组独立分析 | 18 正常与20 OA，校正年龄、性别、平台并做敏感性分析。 | [transcriptomics/GSE114007-analysis.json](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics/GSE114007-analysis.json) |
| 06 | 细胞与组织定位及混杂检查 | 结合33对供者内比较与1464个接受细胞；不支持稳健HPGD过表达结论。 | [transcriptomics/GSE104782-localization.json](../../runtime/long_horizon/cartilage-wish-20261215/transcriptomics/GSE104782-localization.json) |
| 07 | 跨证据靶点比较与优先级决定 | 六靶点排序；HPGD机制实验与FGF18临床结构比较方案。 | [decisions/target-modality-decision.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/target-modality-decision.json) |
| 08 | 反向干预、失败机制与临床反证 | 保留相反干预、临床阴性及运输证据范围。 | [reviews/translation-evidence.json](../../runtime/long_horizon/cartilage-wish-20261215/reviews/translation-evidence.json) |
| 09 | 干预方式与给药约束选择 | 先测游离深层暴露；局部短脉冲与重复暴露比较。 | [exposure/model-and-numerical-checks.json](../../runtime/long_horizon/cartilage-wish-20261215/exposure/model-and-numerical-checks.json) |
| 10 | 靶点标准化与生化作用机制 | 六个reviewed人蛋白身份与HPGD NAD依赖机制。 | [targets/standardized-hypotheses.json](../../runtime/long_horizon/cartilage-wish-20261215/targets/standardized-hypotheses.json) |
| 11 | 结构、辅因子与口袋核查 | 9PFL/9PFM、原生配体、NAD、CCD电荷及坐标核查。 | [structures/9PFL/binding.json](../../runtime/long_horizon/cartilage-wish-20261215/structures/9PFL/binding.json) |
| 12 | 已知活性、弱活性与化学身份核查 | 786条活动记录中精确匹配16条，保留10种assay上下文。 | [references/reference-activities.json](../../runtime/long_horizon/cartilage-wish-20261215/references/reference-activities.json) |
| 13 | 对接与作用机制判别器校准 | 两结构各三种子原生配体首位RMSD均低于2Å；打分不作活性判别器。 | [calibration/redocking.json](../../runtime/long_horizon/cartilage-wish-20261215/calibration/redocking.json) |
| 14 | 第一轮候选假设生成 | 六个明确第一轮设计形式，保持已知结合母核。 | [candidates/round1-panel.json](../../runtime/long_horizon/cartilage-wish-20261215/candidates/round1-panel.json) |
| 15 | 第一轮构象、相互作用与性质验证 | 36次第一轮对接、性质与14份PLIP结果交叉验证。 | [interactions/round1-summary.json](../../runtime/long_horizon/cartilage-wish-20261215/interactions/round1-summary.json) |
| 16 | 反证驱动的候选淘汰与修改 | 由性质反证、构象差异和具体质子化身份决定修改。 | [decisions/round1-review.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/round1-review.json) |
| 17 | 第二轮候选假设生成与筛选 | 六个第二轮形式；排除不合理酰胺氮质子化。 | [candidates/round2-panel.json](../../runtime/long_horizon/cartilage-wish-20261215/candidates/round2-panel.json) |
| 18 | 独立种子、结构与化学身份复核 | 30次新种子、更高搜索强度复核；逐姿态图、手性、接触核查。 | [decisions/final-recommendations.json](../../runtime/long_horizon/cartilage-wish-20261215/decisions/final-recommendations.json) |
| 19 | 软骨暴露、滞留与给药方案评估 | 72项等总剂量扩散/清除敏感性情景，含守恒与网格收敛检查。 | [exposure/scenario-results.csv](../../runtime/long_horizon/cartilage-wish-20261215/exposure/scenario-results.csv) |
| 20 | 合成可行性与具体前体核查 | 45条提案、114步次、48种独立变换；修正两处具体前体图并正向复算。 | [synthesis/explicit-precursor-repairs.json](../../runtime/long_horizon/cartilage-wish-20261215/synthesis/explicit-precursor-repairs.json) |
| 21 | 最终优先级与可证伪实验方案 | 先用已知工具化合物检验机制；新设计按实验信息价值排序。 | [final/falsification-experiments.md](../../runtime/long_horizon/cartilage-wish-20261215/final/falsification-experiments.md) |
| 22 | 执行结束、资源统计与完整交付 | 全部科研结束后按事件边界统计，分开嵌套调用及未测资源。 | [final/resource-statistics.json](../../runtime/long_horizon/cartilage-wish-20261215/final/resource-statistics.json) |

## 执行边界与复盘

本案例是 Codex 监督下调用 FROGENT adapters、既有科研 provider 与公开数据库的实际工作。靶点判断、结构修改、错误修复与实验排序包含人工智能专家判断，尚未测量未改动 FROGENT 的自主任务成功率，也没有与基线 Agent 作性能比较。所有湿实验均为提案。此次可直接复用的产品改善是原生刚性辅因子保留能力，以及从治疗愿望开始、保留冲突证据的靶点发现技能。

广泛检索产生 192 条规范记录和 202 条 query–record 连接。最终采用两个 reader 的22个分组来源记录和单独读取的化学原始来源，阅读范围逐项记录；广泛检索中仅4条与聚焦集合精确关联，其余保留为 retrieved_not_admitted，未宣称全部经过人工摘要筛选。没有计算缺少独立金标准的文献召回率。

Science 正文通过 PMC 索引全文抽取读取；直接全文及官方补充访问受阻，补充 Methods 由记录中的镜像读取。ClinicalTrials.gov 的 Main 直连失败，临床信息采用 reader 已核查的官方记录和原始研究。保留 2024 相反摘要、临床阴性、HTTP失败、Meeko参数错误、无效模型值与错误路线。所有失败事件见 [failed-calls.json](../../runtime/long_horizon/cartilage-wish-20261215/final/failed-calls.json)，来源覆盖见 [qualified-source-records.json](../../runtime/long_horizon/cartilage-wish-20261215/literature/qualified-source-records.json)。

运行入口为 `scripts/long_horizon_cartilage.py`、`scripts/long_horizon_cartilage_chemistry.py`、`scripts/long_horizon_cartilage_providers.py`，独立分析与终检入口见当前脚本。执行中复用了前一案例的本地工具环境，没有将前一案例的科研结果计入统计。远端源码保持只读；本案例拥有的 Mac SSH 转发已关闭，共享 SSH master 未作停止操作。

交付文件包括 [全部19种形式CSV](../../runtime/long_horizon/cartilage-wish-20261215/final/all-chemical-forms.csv)、[二维SDF](../../runtime/long_horizon/cartilage-wish-20261215/final/all-chemical-forms-2d.sdf)、[五个复核形式及已知配体坐标SDF](../../runtime/long_horizon/cartilage-wish-20261215/final/recommended-poses.sdf)、[证伪实验方案](../../runtime/long_horizon/cartilage-wish-20261215/final/falsification-experiments.md)、[验证结果](../../runtime/long_horizon/cartilage-wish-20261215/final/verification.json)及[最终manifest](../../runtime/long_horizon/cartilage-wish-20261215/final/manifest.json)。manifest 记录代码提交、当前 dirty 状态、运行路径和文件清单，没有生成 SHA 链。
