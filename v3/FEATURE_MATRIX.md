# 功能矩阵

> 更新于 2026-12-02（P0 收口）。分级：**A** 所列范围有运行证据；**B** 实现已定位但完整科研案例待跑；
> **C** 部分实现；**D** 仅界面或文档；**E** 系统无此能力；**F** 科研有效性问题；**G** 许可/安全/兼容问题。
> 测试夹具只验相应边界，不代表科研用途已验收。

## 一、总体验证状态

| 项 | 实测 |
|---|---|
| V3 测试 | **307 passed, 2 skipped** |
| Legacy 回归 | **76**（收口前最后实测；Streamlit 平台已移出主线，见标签 `legacy-v2-final`） |
| Pharm 回归 | **13 tests OK**（含联网开关，116.67 s） |
| 压力/容量 | `v3/tests/stress_probe.py` 5 组 10 断言全通过 |
| 容器化 | 镜像构建 22/22；`docker compose up` 后 api healthy；罐内任务复算通过 |
| 研究路线 | **9 条**：network / herb_disease / target / egfr_rf / **screen** / egfr_external / redock / **literature** / **omics** |

## 二、逐功能

| 归属 / 功能 | 级别 | 证据、边界 |
|---|---|---|
| Pharm 成分、OB/DL、UniProt、Hetionet、交集 | A | 甘草 280 → 92 → 交集 42；离线复算通过；保留未映射与筛选记录 |
| STRING v12、PPI 排名、GO/KEGG、分库 BH | **A（已并入 V3）** | `network` 路线实跑：42/42 身份核对、179 边、GO q<0.05 284、KEGG 101；功能关联非物理作用 |
| 黄芪文献表 1、Open Targets 分页与离线重用 | A | `tests/test_public_contract.py` 联网实跑通过（19 化合物 / 156 药物基因 / 15 疾病基因 / OT release 26.09） |
| 结构在线选择、PDB/SDF 转换、Vina 对接 | **A（已并入 V3）** | `redock` 路线：5AUW + CID 5280343 在线获取，Vina 1.2.5 得 9 姿势，最佳重原子 RMSD **0.7389 Å**；`native/run.log` 保留 |
| 比较与旧版 ZIP 全表复算 | A | `tests/test_extended.py`；跨版本用 `replay_compare` 分级判定 |
| AIDD ChEMBL / PubChem / 描述符 | A | `target`、`herb_disease` 实跑；12 描述符与 PubChem 完整 InChIKey 核对 |
| 靶点专属 RF 训练（骨架留出） | A | 1328/278，骨架交集 0，ROC-AUC 0.8768，平衡准确率 0.5500；`model_id` 与 PHASE4 一致 |
| 冻结模型外部核验 | **A / F** | 11 项测定、泄漏排除；阴性压力组特异度 0.0000，**筛选用途未通过**（负结果保留） |
| 模型批量筛选候选分子 | **A** | `screen` 路线：10203 条真实 ChEMBL 候选 → 排除 1606 条训练重叠 → 打分 → 适用域 81.8% → Lipinski → 候选清单；`ranking=scaffold` 按骨架配额（每骨架保底 1、其余 n^0.5）排序，报告 `score_cost` 与单骨架占比，并禁止外推富集幅度 |
| Lipinski / PAINS / Brenk | B/F | `chem_filter.py`；旧 Brenk 未覆盖完整规则库；未接入 V3 路线 |
| SHAP、不确定性、UMAP、Butina、MCS、药效团、KNIME | B | 模块存在（`utils/*`），端到端科研输出待验；未接入 V3 |
| Smina、PLIP、批量对接、3D、激酶相似性 | B | `docking_utils.py`、`interaction_utils.py`、`pages/kinase_similarity.py`；V3 目前只调度 Vina |
| OpenMM、MM-GBSA、LSTM 生成 | B/F | 模块存在；apo 轨迹局限保留；未实跑长模拟或生成训练 |
| 可审核计划（真 LLM） | **A** | DeepSeek 两模型返回 `propose_plan`；usage 与原始 tool_call 归档；预算可配置 |
| 计划门禁 | **A** | 跳过交集 / 忽略 STRING 富集的计划在 approve 时 **409**；未注册工具被拒 |
| 持久任务、取消、重启恢复 | **A** | 8 并发 approve 恰好 1×201 + 7×409；取消可达 `cancelled`；中断标记与重提有测试 |
| 湿实验交接 | **A** | 6/6 路线产出 `ycg-handoff/1`；命题带 `falsifier`；平台不签署 |
| 实验数据回流 | **A** | 配对检验与 R 一致（1.58 / CI [0.700114, 2.459886]）；离线复算一致；错误父包被拒 |
| 证据链与分级复算 | **A** | `source-index` + `manifest`；`byte-identical` / `numerically-equivalent` / `divergent` / `uncomparable` |
| 容器化部署 | **A** | 镜像 1.28 GB、非 root、`bootstrap` 构建期校验；卷共享；hadolint exit 0 |
| 组学（表达矩阵） | **A** | `v3/omics.py` + `omics` 路线：QC（只报告不删除）、PCA、差异表达（Welch t + BH）、火山图/热图、与靶点集合交叉；**计数矩阵被拒绝**（需负二项模型）；批次信息记录但未校正 |
| RAG 文献知识库 | **B** | `v3/rag.py` + `literature` 路线：Europe PMC 检索 → 原始响应入包 → 逐条核对 PMID/DOI（规则「全部」非「任一」）→ 按 `pubTypeList` 标注声明类型 → 证据等级 `literature`；报告与交接写明未获取全文、不判断研究空白。**剩余**：向量索引、检索重排、全文解析（R-07） |
| 论文级图表导出（SVG/PDF/TIFF） | **A** | `v3/figures.py`：富集气泡图、核心靶点条形图、分数分布、成药性面板，各出 SVG/PDF/TIFF；作为 `captures` 归档（完整性校验、复算不重渲染）；复算仍为 `byte-identical` |
| 通用工作流编辑器 | **C** | 计划可编辑，但无节点式编排 |
| 多用户认证与多租户 | **E** | 定位单研究者本地；回环 + TrustedHost + 本地变异头 |
| PostgreSQL / 对象存储 / GPU 队列 | **E** | 当前 SQLite + 本地卷 + 单 Worker |

## 三、需随功能说明的科研限制

1. `egfr_external` 的负结果不可省略：校准后特异度 0，31 个阴性全部误判。
2. STRING 边为功能关联，可含间接关系；拓扑中心性不等于生物学重要性。
3. 对接分数与 RMSD 只描述本次搜索与本次结构，不等于实验亲和力。
4. 富集结果依赖快照版本、背景选择与多重检验范围，跨版本比较须说明差异。
5. 单次骨架留出不能替代前瞻性验证。
