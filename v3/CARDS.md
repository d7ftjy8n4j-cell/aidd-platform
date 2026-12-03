# 任务小卡（V3.0 剩余 P0 缺口）

> 建立于 2026-12-03。承接 GAPS.md 的七类缺口，拆成可独立验收的小卡。
> 每张卡的原则：**单卡可在一次会话内完成并验证**；完成标志是「测试跑过 + 实跑归档」，
> 不是「代码写完」。
>
> 状态值：`未开始` / `进行中` / `已完成（附证据）` / `阻塞（附原因）`

## 前置变更（本轮环境核实）

| 事实 | 证据 |
|---|---|
| `torch 2.5.1` + `torch-geometric 2.8.1` 已在 `ycg-v3` 环境 | `python -c "import torch, torch_geometric"` → 2.5.1 / 2.8.1 |
| torch 为 CPU 构建（`torch.version.cuda is None`） | RTX 5060 Laptop 8 GB 存在但不可用；本卡全部按 CPU 设计 |
| 因此 GAPS.md 中「缺 torch / 缺 PyG」两条**已过期** | 需在 GAPS.md 改正，不能留旧结论 |

---

## A 组 · GNN 靶点专属训练（§09，最高优先）

原 GAPS 记「未开始，只有 `utils/teach_lab.py` 教学模块」。审计结论：**该教学实现不能直接接入**。

| 问题 | 位置 | 为什么不能接入 |
|---|---|---|
| 随机分层 8:2 划分 | `utils/teach_lab.py::train_gnn_model(test_size=0.2)` | 同一骨架会同时出现在训练与测试，属 P0-A 禁止的数据泄漏 |
| 原子特征用原始原子序数/质量当连续值 | `smiles_to_graph` | 13 维标量输入，量纲不可比，不是可复现的特征定义 |
| 模型以 pickle 形式留在进程内 | `TrainingResult.extra["model"]` | 归档无法脱离环境重放，评审无法核验 |

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **G-01** | 图特征化：38 维原子 + 7 维键特征，one-hot + 布尔，无流式依赖 | `v3/gnn.py` | `featurize()` 返回形状稳定；两原子分子/单原子分子/含卤素分子均成立；同输入两次结果逐位相同 | `pytest v3/tests/test_gnn.py -k featurize` | 已完成 |
| **G-02** | 骨架划分与 `v3/model.py` **同一过程**：非手性 Murcko + `GroupShuffleSplit(seed=42)`，并输出可对比的 `split_signature` | `v3/gnn.py` | 留出集 ChEMBL ID 与 `model.benchmark` 完全一致；骨架交集为 0 | `pytest v3/tests/test_gnn.py -k split` | 已完成 |
| **G-03** | GINE 训练：残差 + BN + mean/max 池化，验证集只从**训练骨架**里切，早停 | `v3/gnn.py` | 训练不触碰测试集；seed 固定；记录 best_epoch / 实际轮数 / 耗时 | `pytest v3/tests/test_gnn.py -k train` | 已完成 |
| **G-04** | 权重以**纯数字**导出与重载（非 pickle），归档可脱离 torch 打开 | `v3/gnn.py` | 导出→重载→打分与内存模型一致（≤1e-6）；JSON 内无二进制 | `pytest v3/tests/test_gnn.py -k weights` | 已完成 |
| **G-05** | 诚实评估：与 RF 同名指标（ROC-AUC / AP / 平衡准确率 / 阈值混淆计数），另报最近邻 Tanimoto 分布 | `v3/gnn.py` | 指标全部来自本次预测；`shared_scaffolds==0`；不声称前瞻性能 | `pytest v3/tests/test_gnn.py -k metrics` | 已完成 |
| **G-06** | `gnn` 研究路线接入：science / handoff / planner / 前端 / 文档五处同步 | `v3/science.py`、`v3/handoff.py`、`v3/planner.py`、`frontend/src/main.tsx`、`STATE.md` | 路线可选、计划可审核、归档含模型卡与权重、复算通过 | `pytest v3/tests/test_gnn_route.py -q` | 已完成（10 项通过；归档复算 `byte-identical`，8 成员全一致） |
| **G-07** | GNN vs RF 同划分对比：测试集相同前提下并排报告，差异不做因果解释 | `v3/figures_model.py` + 归档 | 同 split_signature 断言；两模型指标写在同一张表 | `pytest v3/tests/test_gnn_route.py -k compare` | 未开始 |

## B 组 · LSTM 分子生成（§09）

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **S-01** | 字符级 SMILES LSTM：训练/采样/温度控制，权重纯数字导出 | `v3/generate.py` | 同 seed 采样可复现；词表与超参入卡 | `pytest v3/tests/test_generate.py -k lstm` | 已完成（同 seed 逐串相同；权重往返一致） |
| **S-02** | 生成评估口径：有效性 / 唯一性 / 相对训练集新颖性 / 内部 Tanimoto 多样性 / 骨架新颖率 | 同上 | 每个比例都给分子数与分母；非法 SMILES 计入分母不丢弃 | `pytest v3/tests/test_generate.py -k metrics` | 已完成（分母显式；非法计入 validity 分母） |
| **S-03** | `generate` 路线：生成分子过既有 `alerts` + Lipinski + 适用域，**明确不输出活性预测** | 路线 + 前端 | 报告中出现「生成≠活性」的显式声明；无活性分数列 | `pytest v3/tests/test_generate_route.py` | 已完成（13 项通过；无活性列；复算 `byte-identical`） |

## C 组 · 可视化与图表

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **O-01** | UMAP 化学空间（可选依赖，缺失时如实降级为 PCA 并说明） | `v3/cheminformatics.py` | umap 缺失 → `method="pca"` + 原因；存在 → 轴标注写明 UMAP 且参数入摘要 | `pytest v3/tests/test_cheminformatics.py -k umap` | 已完成（缺依赖退回 PCA 并记录请求；注入桩覆盖真实 UMAP 分支；轴标签随方法变） |
| **O-02** | GSEA 富集图（由 `tables/gsea.csv` 渲染，四格式） | `v3/figures*.py` | 柱/点图按 NES 排序；无表不出图 | `pytest v3/tests/test_omics_extensions.py -k figure` | 已完成（`figures.gsea` 前 15 按 \|NES\|，q≤0.05 高亮；无表不出图） |
| **O-03** | 湿实验统计图（剂量响应/效应量 CI/预测-实测对比） | `v3/wetlab.py` + figures | 只画回流真实数据；无数据不出图 | `pytest v3/tests/test_wetlab.py -k figure` | 已完成（配对哑铃图 + 均值差 CI；**仅对已审核记录出图**；无方差写 `CI not estimable`） |

## D 组 · 数据与复现基础设施

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **D-01** | PDF 文本抽取（可选 `pypdf`），扫描件/加密件明确拒绝 | `v3/pdf.py` 或 `v3/rag_index.py` | 文本 PDF 可入库；无文本层 → 明确报错不静默空文本 | `pytest v3/tests/test_pdf.py` | 已完成（pypdf 7.2.0 实装；真实 PDF 抽出 125 字符、无文本层拒绝、损坏件 422；10 项桩 + 3 项真实用例） |
| **D-02** | 离线包路线级拆分：按 run 实际读取的条目导出子包 | `v3/offline_pack.py` | 子包只含该路线读过的 URL；verify 逐条哈希 | `pytest v3/tests/test_offline_pack.py -k route` | 已完成（范围取自归档 `source-index.json`；缺条目即失败点名；8 项测试） |

## E 组 · 前端编排

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **F-01** | React Flow 科研工作流可视化：节点=路线步骤，状态来自真实任务 | `frontend/src/` | 不硬编码状态；无任务时显示空态而非假进度 | `npm run build` + 手测 | 已完成（`@xyflow/react` 13.0.3；节点取 `/api/routes`；明写不做步骤级推断；tsc+vite 构建通过，产物含组件） |

---

## 执行顺序

1. **G-01…G-05**（引擎，纯本地可验证）→ 2. **G-06**（接路线）→ 3. **G-07**（对比）
→ 4. **S-01…S-03** → 5. **O-01…O-03** → 6. **D-01/D-02** → 7. **F-01**

每完成一卡：跑对应测试 → 更新 GAPS/FEATURE_MATRIX/STATE/CHANGELOG → 记一行证据。

---

# 第二批：证据优先，然后补剩余章节

> 建立于 2026-12-03。第一批（G/S/O/D/F 二十张卡）已完成并标在原文里。
> 本批先做**可被第三方验证的证据**（E 组），再做原始指令剩下没实现的章节（M/R/C/N/S/W/P/Z）。
> 顺序理由：先有证据，后面的新功能才有地方挂账；先加功能，台账会一直过期。

## E 组 · 证据（优先）

| 卡号 | 目标 | 涉及文件 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|---|
| **E-01** | 端到端演示脚本：起真实服务（uvicorn + worker）→ 建项目 → 人工审核 → 运行 → 归档 → **逐成员复算** → 下载科研包，全程 HTTP | `v3/e2e_demo.py` | 独立进程、临时工作区、离线可跑；失败即非零退出；退出后不留孤儿进程 | `python -m v3.e2e_demo` | 已完成（实跑 258 s，`byte-identical`，6 成员全一致） |
| **E-02** | 演示转录文档：把 E-01 的真实输出落成 `docs/E2E-DEMO.md` | `docs/E2E-DEMO.md` | 每步含状态码/耗时/关键返回值；复算结论为 `byte-identical` | 由 E-01 输出直接生成 | 已完成（含"不证明什么"清单与两处缺陷复盘） |
| **E-03** | 25 条 P0 门禁台账：P0-01…P0-25 逐条判定 | `docs/GATES.md` | 每条：状态（通过/部分/未通过）+ 证据路径 + 复现命令；不允许"看起来完成" | 人工核对 + 引用已有测试 | 已完成（通过 18 · 部分 7 · 未通过 0；11 条复现命令本轮逐条实跑） |
| **E-04** | 演示回归测试（CI 友好）：TestClient + 单次 worker，断言同一批不变量 | `v3/tests/test_e2e_flow.py` | 不进子进程即覆盖全链路；断点失败可定位 | `pytest v3/tests/test_e2e_flow.py -q` | 已完成（10 项，80 s，含归档复算与源哈希核对） |

## M 组 · §11 多角色 Agent

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **M-01** | 8 个专业角色（Literature/Hypothesis/Pharmacology/Omics/DrugDiscovery/Structure/WetLab/Reviewer），共用既有工具注册表与预算 | 角色只能调用注册表内工具；无密钥时降级为本地；每次调用入 `llm-ledger.jsonl` | `pytest v3/tests/test_agents.py` | 已完成（16 项；越权调用被拒；账本记账；`GET /api/agents`） |
| **M-02** | 主调度：按科研问题选择角色序列，并说明跳过某角色的理由 | 计划里显式记录 chosen/skipped + 理由；审核门禁仍生效 | 同上 | 已完成（18 项；`steps ∪ skipped` 覆盖全部角色；`role_plan` 入归档） |

## R 组 · §12 语义检索

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **R-01** | 本地 embedding（离线模型或缺依赖时明确拒绝，不装假向量） | 有模型→向量入库；无模型→明确报错 + 安装指引，BM25 仍可用 | `pytest v3/tests/test_semantic.py` | 已完成（改用 **LSA** 而非神经嵌入：本机无 `sentence-transformers` 且 HF 不可达；`mode="neural"` 明确拒绝） |
| **R-02** | 向量索引 + 混合检索（词法 + 语义 + 重排），保留原文回溯 | 每条命中带 chunk_id 与原文；混合排序可复现（固定种子） | 同上 | 已完成（RRF 融合；逐条给出 lexical_rank / semantic_rank；`literature` 路线已接入） |
| **R-03** | 检索效果评估：融合是否真的比词法好，用数字回答 | 可复跑脚本 + 漏检计入分母 + 写明口径限制 | `pytest v3/tests/test_eval_retrieval.py` | 已完成（`v3/eval_retrieval.py` → `v3/docs/RAG-EVAL.md`；实测两模式全指标相同、top-1 10/10、1 条强同义两族均漏检、LSA 7 维/0.877；**并列被解释为语料规模的限制**，不当作 LSA 有效或无效的证据） |

## C 组 · §13 组学补强

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **C-01** | 批次效应校正（报告 + 校正两态，校正方法写明） | 校正前后 PCA/差异表都归档；未校正时明确标注 | `pytest v3/tests/test_omics_batch.py` | 已完成（8 项 + 路线断言；位移 = 单元均值 − 分组跨批次均值，`group_mean_max_shift` 实测 0.0；单批次分组不可分离且原样不动；完全混杂时结果与原始数据逐位相同；归档含 `tables/pca_uncorrected.csv` 与 `tables/batch_cells.csv` 两态证据） |
| **C-02** | GEO / Expression Atlas 取数（走既有取数层：缓存/限流/重试/来源） | 每次取数留 URL+sha256；离线缺缓存即报错点名 URL | `pytest v3/tests/test_omics_geo.py v3/tests/test_omics_geo_live.py` | 已完成（GEO 检索/下载/解析/分组规则全链；18 项单测 + 3 项联网；`GET /api/geo/search`、`GET /api/geo/series/{gse}`、`POST /api/projects/{key}/geo`。Expression Atlas 未接，原因见 GAPS） |

## N 组 · §10 标识

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **N-01** | EFO / MONDO 实际接入（不再只用 DOID） | 疾病标识三库可查、冲突可见；映射失败不猜 | `pytest v3/tests/test_resolve.py` | 已完成（OLS4 + `exact=true` 同名精确标签；`obo_id` 前缀必须属于所查本体，EFO→MONDO 记为跨本体引用而不写入 EFO 字段；同名多条→`ambiguous` 不选定；实跑 T2D = DOID:9352 + MONDO:0005148） |
| **N-02** | Ensembl / ChEMBL Target ID 自动解析写入身份块 | 解析失败留 `problems`，不静默补值 | `pytest v3/tests/test_resolve.py v3/tests/test_resolve_live.py` | 已完成（`resolve.target`：UniProt→符号/物种、Ensembl→ENSG、ChEMBL→CHEMBL*（仅 SINGLE PROTEIN）；多候选不选定；失败记 `source_unavailable` 并点名 URL；17 项单测 + 5 项联网实测；`GET /api/resolve/{target,disease}`） |

## S 组 · §14 结构与模拟补强

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **S-04** | PLIP 相互作用接入路线（需安装） | 装了→真实相互作用表+图；没装→如实记录"未做"，不伪造 | `pytest v3/tests/test_figures_plip.py v3/tests/test_docking.py` | 已完成（PLIP 3.0.1 实装；5AUW/QUE 实跑 16 条＝疏水 7＋氢键 9；归档 `tables/plip_interactions.csv`、`plip/report.txt`、`figures/docking-interactions.*`；受体 HETATM 剥离计数入摘要。修掉两处真 bug：argv 用的是 `-x/-y`＝XML/PyMOL 开关而非输入文件；配体重写用字符串拼接会让坐标整体左移一位） |
| **S-05** | Smina 实跑（需安装） | 与 Vina 同盒同配体可切换；缺引擎时报错列出已装引擎 | `pytest v3/tests/test_engine_parity.py` | **部分**：引擎切换与缺引擎报错早已具备；本轮补 `docking.parity`（同盒同配体、顶层姿势重原子 RMSD、原子顺序不一致则拒绝、<2 引擎拒绝冒充）+ 7 项测试。**实跑受阻**：本机无 Windows 版 smina（sourceforge windows 项为 null，gnina 仅 2.1 GB Linux/CUDA 静态包），见 `BLOCKERS.md` 第 5 条 |
| **S-06** | MD 结合态（配体参数接入） | 有配体时声明力场与参数化路径；无参数仍跑 apo 并标注 | `pytest v3/tests/test_md_holo.py` | 未开始 |
| **S-07** | MM-GBSA 完整项 + 自由能图 | 给总数时标明采样与收敛；不足以支撑时不出图 | `pytest v3/tests/test_free_energy.py` | **部分**（估计器 + 收敛门禁 + 图 + CLI 完成，16 项测试：未收敛拒绝给数、拒绝出图；**MD 侧未接线**——需要 S-06 配体参数化产出三条能量序列） |

## W 组 · §15 湿实验

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **W-01** | 剂量-响应分析（4PL/曲线拟合 + CI） | 只用回流真实数据；拟合失败给出原因而非默认曲线 | `pytest v3/tests/test_wetlab.py -k dose` | 已完成（EC50 非参数 bootstrap 区间 + 成功次数；平坦序列与不可辨识参数被拒绝；四种失败原因各有专名；`dose_curve` 实测点入结果；图只在实测浓度范围内绘制） |
| **W-02** | ELN / LIMS 导出契约（不虚构已接设备） | 导出结构化 JSON 符合约定 schema；文档写明"未接入任何设备" | `pytest v3/tests/test_eln.py` | 已完成（`ycg.eln/1`；只含已审核实测；`connected` 恒 false 且有 note；`validate` 拒绝缺字段/无审核人/声称已接设备；端点 + 10 项测试） |

## P / Z 组 · §17 / §19

| 卡号 | 目标 | 验收标准 | 测试命令 | 状态 |
|---|---|---|---|---|
| **P-01** | 论文与成果中心（独立页：归档列表 → 图表/Word/Excel/科研包下载） | 全部数据来自归档；空态不造假 | `pytest v3/tests/test_paper_outputs.py` + `npm run build` | 已完成（`paper_outputs.scan` 索引 + `/artifacts`、`/artifact` 两个端点 + `OutputsCentre.tsx`；12 项测试覆盖归并、行数、重复成员、路径穿越、内联 CSP；`tsc --noEmit` 与 `vite build` 通过） |
| **Z-01** | 竞赛材料（作品说明、技术亮点、演示脚本、软著材料） | 全部引用真实测试与归档证据；不写未验证结论 | 人工核对 `v3/docs/COMPETITION.md` | 已完成（`v3/docs/COMPETITION.md`：五个技术贡献逐项附复现命令、能力清单分「能说/不能说」两列、15 分钟演示脚本、**不主张一节**列出未做到的 7 项、软著与原创性材料待办清单） |

## 本批执行顺序

**E-01 → E-02 → E-04 → E-03**（先把证据做实）→ **M-01/M-02 → R-01/R-02 → C-01/C-02 → N-01/N-02 → S-04…S-07 → W-01/W-02 → P-01 → Z-01**
