# 功能矩阵

> 更新于 2026-12-02（P0 收口）。分级：**A** 所列范围有运行证据；**B** 实现已定位但完整科研案例待跑；
> **C** 部分实现；**D** 仅界面或文档；**E** 系统无此能力；**F** 科研有效性问题；**G** 许可/安全/兼容问题。
> 测试夹具只验相应边界，不代表科研用途已验收。

## 一、总体验证状态

| 项 | 实测 |
|---|---|
| V3 测试 | **588 passed, 3 skipped**（93.14 s） |
| Legacy 回归 | **76**（收口前最后实测；Streamlit 平台已移出主线，见标签 `legacy-v2-final`） |
| Pharm 回归 | **13 tests OK**（含联网开关，116.67 s） |
| 压力/容量 | `v3/tests/stress_probe.py` 5 组 10 断言全通过 |
| 容器化 | 镜像构建 22/22；`docker compose up` 后 api healthy；罐内任务复算通过 |
| 研究路线 | **10 条**：network / herb_disease / target / egfr_rf / screen / egfr_external / redock / literature / omics / **md** |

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
| 数据卡 / 模型卡 | **A** | `v3/cards.py`：`egfr_rf` 与 `screen` 归档写 `cards/dataset-card.json`、`cards/model-card.json`、`cards/model-card.md`，摘要记两者 SHA-256。靶点白名单只含 CHEMBL203（未登记靶点拒发卡）；`calibration.state=calibrated` 必须同时带 method 与 evidence；外部核验缺省 `not_run_in_this_archive`。实测 `screen` 归档 26 成员含 3 张卡、复算通过 |
| 离线数据包与离线重跑 | **A** | `v3/offline_pack.py`（export/verify/install）+ 离线读取忽略 TTL 并记录新鲜度；16 条目 / 4.0 MB 的 pack 覆盖 `target`、`literature`、`redock`、`herb_disease`、`network`、`egfr_rf`，全部离线 `complete / 复算通过` |
| KNIME 列定义导出 | **A** | `v3/knime.py` + 归档自动附加 `knime/columns.json`、`knime/README.md`；类型按归档值推断并记录理由与缺失数；无表格路线给说明。实测 egfr_rf 归档 30 成员、1606 行 6 列类型正确 |
| Venn（两侧靶点） | **A** | `tables/target_sets.csv` + `figures.venn_targets`；计数从归档表重算，表缺失即不出图（旧归档不会被估计的图污染）；实测 herb_disease 交集 42、归档 26 成员含四张图 |
| 本地文献索引（上传/分段/BM25/去重） | **A（词法）** | `v3/rag_index.py` + `POST /paper-files`；`literature` 路线实跑 1 篇 / 4 段 / 命中 3 条，归档含 `tables/passages.csv` 与 `summary.local_literature_index`，报告写明「词法检索，不是神经语义检索」 |
| 前端五中心 | **A** | `Centers.tsx` + `Workflow.tsx` + `OutputsCentre.tsx`：文献（Europe PMC 检索→PMID 核对→题录表）、论文与成果（归档索引→图表/数据表/报告/科研包）、证据（任务/模型/卡片摘要/残差/下载）、系统（`/api/system`）、编排画布；`tsc --noEmit` 与 `vite build` 通过，`/` 实测 200 |
| 系统自检接口 | **A** | `GET /api/system`：11 路线、引擎 installed=[vina] / supported=[smina,vina]、Open Babel 路径、可选组件 openmm/shap/docx/openpyxl 均 True（本机实测）、离线与缓存策略；5 项测试含「不返回密钥」 |
| 森林内分歧（不确定性口径） | **A（有限口径）** | `model.vote_stats`：64 棵树 std/分位；`tables/screen_uncertainty.csv` + `summary.model_uncertainty`；实测 20 候选最大分歧 0.0265、阈值 0.05 命中 0；口径写明「不是置信区间、未校准」 |
| 模型归因（置换 SHAP） | **A** | `v3/explain.py`：解释归档森林本身（`score_features` 同一遍历），背景 40 个训练分子等距抽样，`shap` 0.54.1；`screen` 前 3 名实跑加性残差 8.88e-16，`tables/shap_contributions.csv` + `figures/screen-shap` 四格式；口径写明「不是因果证据」 |
| 化学信息学读数（聚类 / 公共子结构 / 药效团 / 化学空间） | **A** | `v3/cheminformatics.py`；`screen` 实跑 20 候选 → 9 簇（最大簇 6、30%）、MCS 6 原子 coverage 1.0、药效团 Acceptor 111 / Aromatic 67 / Donor…；化学空间 PCA 图四格式，轴标 PC1 10.6% / PC2 6.3%；`projection="umap"` 可选，缺 `umap-learn` 时退回 PCA 并把请求与原因写入摘要 |
| 批量虚拟筛选（自定义受体/配体库） | **A** | `docking_batch` 路线 + `POST /api/projects/{key}/docking-files`：受体 5AUW 链 A（2504 原子 / 534 残基）+ 3 个真实黄酮配体（SMILES 经 ETKDGv3+MMFF 生成三维），Vina 1.2.5 实跑 3/3 成功，排序 luteolin −9.53 / kaempferol −9.12 / quercetin −9.01 kcal·mol⁻¹，归档 14 成员、复算通过；平台不猜口袋与链，二维 SDF 记录被拒 |
| 冻结模型外部核验 | **A / F** | 11 项测定、泄漏排除；阴性压力组特异度 0.0000，**筛选用途未通过**（负结果保留） |
| 模型批量筛选候选分子 | **A** | `screen` 路线：10203 条真实 ChEMBL 候选 → 排除 1606 条训练重叠 → 打分 → 适用域 81.8% → Lipinski → 候选清单；`ranking=scaffold` 按骨架配额（每骨架保底 1、其余 n^0.5）排序，报告 `score_cost` 与单骨架占比，并禁止外推富集幅度 |
| Lipinski | **A** | `screen` 路线逐候选判定并作为候选池过滤条件 |
| PAINS / Brenk 结构警报 | **A（标注，不作为过滤）** | `v3/alerts.py`（RDKit 内置目录）：逐候选 `alerts`/`alert_count` 列 + `structural_alerts` 汇总 + 报告口径；实跑 800 → 739 命中 / 61 干净 / 0 无法解析 |
| 对接引擎选择（Vina / Smina） | **A（vina 实跑；smina 待装）** | `redock` 的 `engine` 选项；服务端探测已安装引擎，缺失即失败并列出可选项；实跑 vina 9 姿势、最优 RMSD 0.7403 Å |
| PLIP 相互作用（对照） | **A（缺失时如实记录）** | `plip=true` 用共晶配体；本机未装 PLIP，归档记录「未获得…不伪造」 |
| 成果导出（Word / Excel） | **A** | `v3/exports.py`：每个归档带 `report.docx` 与 `tables.xlsx`，可被 python-docx/openpyxl 重新打开；缺库写说明；同输入字节稳定 |
| MD 时间序列与曲线 | **A** | `tables/frames.csv`、`tables/rmsf.csv`（实测 46 个 Cα）+ `md-trajectory`/`md-rmsf` 四格式；面积上界不画曲线 |
| 统一实体标识 | **A** | `v3/entities.py`：化合物/靶点/结构/疾病四类记录，格式校验 + 冲突/歧义/立体化学问题；`target` 路线归档实测含完整身份块 |
| SHAP、Butina、MCS、药效团、KNIME | **A** | 均已接入 V3 路线：`explain.py`（SHAP 加性残差 8.9e-16）、`cheminformatics.py`（Butina/MCS/药效团）、`knime.py`（列类型推断）。本行原写「模块存在、未接入」，已过期 |
| Smina、PLIP、批量对接、3D、激酶相似性 | B | `docking_utils.py`、`interaction_utils.py`、`pages/kinase_similarity.py`；V3 目前只调度 Vina |
| OpenMM 短程分子动力学 | **A / F** | `md` 路线实跑：OpenMM 8.6.1 + CPU 平台 + PME，真实 DCD 入包（460 KB，CORD 头），RMSD / Rg / 面积上界 / 势能写入观测量表；**不含配体**（Amber14 无小分子模板，明确标注）；**非逐位复现**（声明 `environment-dependent`，只比较观测量表并上报实测偏差）；未实跑长模拟 |
| 靶点专属图神经网络（GNN） | **A** | `v3/gnn.py` + `gnn` 路线：38 维原子 / 7 维键特征，3 层 GINE；与随机森林**同一骨架留出划分**（留出集签名可比对），因此两条路线指标可并排放；权重纯数字入包，`model.json` 两次独立训练逐位相同；归档复算 `byte-identical`。旧随机划分实现不接入 |
| 分子生成（字符级 LSTM） | **A** | `v3/generate.py` + `generate` 路线：字符级 SMILES LSTM，权重纯数字入包；评估给分母（有效性/唯一性/新颖性/骨架新颖/内部多样性）；漏斗：可解析 → Lipinski → 结构警报 → 不再语料中；**输出无任何活性列**。实跑 T=0.8：有效性 38.3%、唯一性 93.0%、新颖性 85.0%；归档复算 `byte-identical` |
| MM-GBSA | B/F | 模块存在；只给非极性项、不给总数；未实跑收敛采样 |
| 角色编排（选谁 / 为何跳过） | **A** | `v3/orchestrator.py`：路线 + 关键词确定性选角；`steps ∪ skipped` 覆盖全部角色且各带触发理由；`check()` 断言不变量；拦截临床疗效与「保证有效」类问题；`role_plan` 随任务记录入归档 |
| 八专业角色与权限隔离 | **A** | `v3/agents.py`：文献/假设/药理/组学/药物设计/结构/实验/审查；每角色独立允许工具集，工具表按角色过滤后再逐条复核越权调用；`text` 与 `tool_calls[].result` 分列并标注"文本未经核对"；`GET /api/agents` 只读展示 |
| Provider 抽象与预算 | **A（离线验证）** | `providers.py` + `GET /api/model`；`llm-ledger.jsonl` 记账；预算耗尽拒绝；密钥不出现在任何返回体（有测试）。真实联网调用需密钥，本轮未复测 |
| 工具注册表与权限 | **A** | `toolregistry.py`：`read` / `propose` 两级，无 `execute`；`describe_routes` 只读回灌后再出计划；未注册工具拒 |
| 可审核计划（真 LLM） | **A** | DeepSeek 两模型返回 `propose_plan`；usage 与原始 tool_call 归档；预算可配置 |
| 计划门禁 | **A** | 跳过交集 / 忽略 STRING 富集的计划在 approve 时 **409**；未注册工具被拒 |
| 持久任务、取消、重启恢复 | **A** | 8 并发 approve 恰好 1×201 + 7×409；取消可达 `cancelled`；中断标记与重提有测试 |
| 湿实验交接 | **A** | 6/6 路线产出 `ycg-handoff/1`；命题带 `falsifier`；平台不签署 |
| 实验数据回流 | **A** | 配对检验与 R 一致（1.58 / CI [0.700114, 2.459886]）；离线复算一致；错误父包被拒 |
| 统一取数层（缓存/限流/重试/版本/来源） | **A** | `v3/dataservices.py`；17 项测试（缓存命中不联网、离线缺缓存拒绝、404 不重试、429 重试、限流间隔、元数据字段齐全）；`science.fetch_source` 委托该层 |
| 证据链与分级复算 | **A** | `source-index` + `manifest`；`byte-identical` / `numerically-equivalent` / `divergent` / `uncomparable` |
| 容器化部署 | **A** | 镜像 1.28 GB、非 root、`bootstrap` 构建期校验；卷共享；hadolint exit 0 |
| 组学（表达矩阵） | **A** | `v3/omics.py` + `omics` 路线：QC（只报告不删除）、PCA、差异表达（Welch t + BH）、火山图/热图、与靶点集合交叉、GSEA、**批次位移校正**（`batch_center`，分组总均值不变、混杂与不可分离样本点名）；**计数矩阵被拒绝**（需负二项模型） |
| 语义检索（LSA）与排名融合 | **A** | `v3/semantic.py`：TF-IDF → TruncatedSVD 余弦 + BM25，RRF 融合；逐命中给出 `lexical_rank`/`semantic_rank`；少于 4 段自动退化词法并写原因；`mode="neural"` 明确拒绝（无 sentence-transformers、HF 不可达）；`literature` 路线已接入 |
| RAG 文献知识库 | **B** | `v3/rag.py` + `literature` 路线：Europe PMC 检索 → 原始响应入包 → 逐条核对 PMID/DOI（规则「全部」非「任一」）→ 按 `pubTypeList` 标注声明类型 → 证据等级 `literature`；报告与交接写明未获取全文、不判断研究空白。**剩余**：段落向量**未持久化落库**（LSA 每次随路线重建，检索重排已在上一行实现）；PDF 抽取已实现（`v3/pdf.py`，魔数路由 + 后端抽象）并有真实用例 |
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
