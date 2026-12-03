# 参赛材料（Z-01）：作品说明 · 技术亮点 · 演示脚本

> **写作规则**：本文件只引用**本仓库里可执行的测试、可下载的归档与可复跑的脚本**。
> 没有实跑证据的一律写进「不主张」一节，宁可不写，也不做宣传话术。
> 数字随手会过期，所以每条都附了复现命令；评审时以命令输出为准，不以本文件为准。

---

## 1. 作品定位（一句话）

**药尘光 V3.0** 是一个**可复现的计算药学科研工作站**：从自然语言科学问题出发，
经文献、网络药理学、组学、靶点专属模型、分子筛选、结构模拟，到湿实验方案交接与
论文级成果导出，**每一步都留下可被第三方重算的证据**。

它刻意不做的事：不做通用聊天机器人，不做第三方网站导航，不用随机数伪装计算，
不把对接分数说成亲和力，不把随机划分 AUC 说成前瞻性预测性能。

## 2. 五个自主技术贡献（都以代码与测试为依据）

| # | 贡献 | 落地物 | 证据 |
|---|---|---|---|
| 1 | **科学问题 → 可审核研究计划** | `v3/planner.py`、`v3/agents.py`（8 专业角色，逐角色工具白名单）、`v3/orchestrator.py`（每个角色恰好出现一次，`steps ∪ skipped` 带理由）；计划必须经人工审核才排队 | `pytest v3/tests/test_agents.py v3/tests/test_orchestrator.py -q`；越权调用抛 `RoleError`；跳过交集/忽略 STRING 的计划审核返回 409 |
| 2 | **跨引擎标准化数据流转** | 13 条研究路线共用一套取数层（内容寻址缓存、按主机限流、有界重试、来源+摘要记录）与一套实体标识（化合物/靶点/结构/疾病，含歧义与立体化学报告） | `pytest v3/tests/test_dataservices.py v3/tests/test_entities.py v3/tests/test_resolve.py -q` |
| 3 | **全流程证据追溯与分级复算** | 归档含 `source-index.json`（逐文件 URL+SHA-256）与 `manifest.json`（版本+实现哈希）；复算分级 `byte-identical / numerically-equivalent / divergent / uncomparable` | `python -m v3.e2e_demo`（复算结论 `byte-identical`，偏差 0.0）；`pytest v3/tests/test_replay_compare.py -q` |
| 4 | **计算任务的质量门禁** | 科学前置条件写在入口：计数矩阵拒绝 t 检验、模型绑定靶点/终点/特征版本、未校准不冒充置信区间、未收敛不给自由能、单批次分组拒绝校正、PLIP/引擎缺失如实记录 | `pytest v3/tests/test_free_energy.py v3/tests/test_omics_batch.py v3/tests/test_cards.py -q` |
| 5 | **计算 → 湿实验的可审核交接** | `ycg-handoff/1`：每条命题带 `falsifier`，`signed_by_platform` 恒为 false；实测回流只接受已审核数据；`ycg.eln/1` 导出给 ELN/LIMS，`connected` 恒 false | `pytest v3/tests/test_handoff.py v3/tests/test_feedback.py v3/tests/test_eln.py -q` |

## 3. 科学能力清单（每项都注明"能说/不能说"）

| 能力 | 实跑或测试证据 | **不能**据此说的 |
|---|---|---|
| 网络药理学（成分→靶点→疾病交集、STRING、GO/KEGG 分库 BH） | `herb_disease` 归档：交集 42 基因；`network` 路线实跑 | 不能说成"证明了对该疾病有效" |
| 靶点专属随机森林（骨架留出） | `egfr_rf`：骨架留出，卡记录靶点白名单与 12 个描述符顺序 | 不能说成前瞻性预测性能 |
| 靶点专属 GNN（GINE，与森林同一骨架划分） | 留出 278 分子，ROC-AUC 0.8894 / AP 0.9731；归档**逐位复算通过** | 不能说跨靶点通用 |
| 冻结模型外部核验（含阴性结果） | 11 项 ChEMBL 测定；阴性压力组特异度 0 的负结果**保留** | 不能删掉负结果只报好的 |
| 分子生成（SMILES LSTM） | 20 轮训练，T=0.8、300 条采样：有效性 38.3%（115/300）、唯一性 93.0%、骨架新颖 58.2% | **不产出任何活性数值** |
| 批量筛选 | 800 候选：Lipinski + PAINS/Brenk（命中 739、干净 61）+ 适用域 + 骨架配额；SHAP 加性残差 8.9e-16 | 集成内分歧不是置信区间 |
| 参考重对接 | 5AUW/QUE：9 姿势，重原子 RMSD **0.7403 Å**（Vina 1.2.5） | 对接分数不是实验亲和力 |
| PLIP 相互作用 | 实跑 **16 条**（疏水 7 + 氢键 9），归档 `tables/plip_interactions.csv` + `plip/report.txt` + `figures/docking-interactions.*` | 单结构几何判据不代表溶液构象 |
| 短程分子动力学（apo） | crambin 46 个 Cα 的 RMSF、RMSD/Rg/面积上界；**声明不可逐位复现** | 单次短轨迹不能证明复合物稳定 |
| 表达矩阵分析 | QC/PCA/差异/火山/热图/GSEA/**批次位移校正**（分组总均值实测不变，`group_mean_max_shift` 0.0） | 只有两组比较，多组需另行设计 |
| GEO 取数 | GSE10072：检索→下载→解析→按**研究者给定规则**分组，直接喂组学路线 | 分组不自动推断 |
| MM-GBSA 估计 + 收敛门禁 | `usable=false` 时拒绝给数、拒绝出图；synthetic 120 帧实测 -100.22 ± 0.19 kJ/mol | 未接 MD 复合物，尚无真实体系结果 |
| 文献检索与本地索引 | Europe PMC 题录 + PMID/DOI 核对 + 撤稿标记；BM25+LSA 融合，每命中带来源与名次 | 不是神经语义检索；检索评估在构造语料上**并列**，不能宣称融合更优 |

## 4. 演示脚本（第三方可在 15 分钟内跑完）

```bash
# 0) 环境（Windows / Linux 均可；Python 3.12）
conda activate ycg-v3
python -m v3.bootstrap                     # 克隆固定版本 Pharm-Lab 并校验哈希

# 1) 测试：确定性口径（不联网）
python -m pytest v3/tests -q -m "not network"

# 2) 端到端：建项目 → 审核 → 运行 → 归档 → 逐成员复算（全程 HTTP，不改源码）
python -m v3.e2e_demo

# 3) 起服务，人工看四个中心：工作台 / 论文与成果 / 证据 / 系统
YCG_OFFLINE=1 python -m v3.start --port 8000
#   浏览器打开 http://127.0.0.1:8000

# 4) 单项能力复跑（各 1 分钟内）
python -m v3.eval_retrieval                # 检索评估，输出即 docs/RAG-EVAL.md
python -m v3.free_energy --series energies.csv --unit kJ/mol   # 收敛则退出 0，否则 2
python -m pytest v3/tests/test_gnn_route.py -q                # GNN 归档与复算
python -m pytest v3/tests/test_figures_plip.py -q             # PLIP 真跑（装了才有）
```

演示时的**关键动作**（评委最容易验证的三点）：

1. 在工作台提交一个超出数据能力的问句（例如"保证对该患者有效"）→ 平台**拒答并说明原因**；
2. 审核一份计划时不写审核人 → 提交按钮禁用；写审核人后才进队列；
3. 打开任一归档的"论文与成果"页 → 图表与表格行数全部来自 zip，页面不重算；
   点"下载 ZIP"→ 用 `archive.verify` 复算，得到 `byte-identical`。

## 5. 不主张（写在这里，避免被读成成果）

- **没有**任何湿实验由本平台完成；所有实测数值都来自研究者上传或公开数据集。
- **没有**真实复合物的 MM-GBSA 结果；估计器与门禁已就绪，MD 侧待配体参数化。
- **没有** Smina 实跑（本机无可用的 Windows 构建，`BLOCKERS.md` 有探测证据）；
  引擎对照工具已实现并测试。
- **没有**神经嵌入语义检索；LSA 是共现分解，评估结果在构造语料上与词法并列。
- **没有**多租户鉴权；当前定位单研究者、回环部署。
- **没有** Docker / 多用户部署的本机实跑验收。
- **没有**获得任何竞赛奖项；本文件只是材料，不代表评审结论。

## 6. 软著与原创性材料清单（待办，按需逐项准备）

| 材料 | 现状 | 需要补什么 |
|---|---|---|
| 软件说明书 | 可用 `docs/GATES.md` + `STATE.md` + 本文件组合 | 按登记要求裁成一册（功能、流程、界面截图） |
| 源代码清单 | 仓库即清单（`v3/` 60 个模块 + 63 个测试文件） | 按登记格式导出前 N 页 / 后 N 页 |
| 原创性边界 | `ORIGINALITY.md` + `THIRD_PARTY_NOTICES.md` 已区分 V1/V2/Pharm-Lab/V3 与第三方 | 参赛周期（2026-07-01 至 2027-06-30）内的提交记录需单独导出 |
| 第三方许可 | ChEMBL/TCMSP 授权状态、PLIP 打包义务已记录 | 权利人确认；镜像分发前补 NOTICE |
| 界面截图 | 未生成 | 起服务后截四个中心 |

> 提交前提醒：`git log` 是原创性最硬的证据。本仓库提交信息逐条写了「改了什么、为什么、
> 哪条测试是判决书」，比任何宣传页都更能说明工作量与判断力。
