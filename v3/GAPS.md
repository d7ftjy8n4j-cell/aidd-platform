# 未实现清单（按原指令章节）

> 建立于 2026-12-02。每条都标注核实方式与当前状态，避免用「README 写了」代替「已经能跑」。
> 状态：**未开始** / **进行中** / **已具备（有实跑证据）**。
> 本文件只列**没做到**的与**部分做到**的；已具备项见 [FEATURE_MATRIX.md](FEATURE_MATRIX.md)。

## 一、总览

原指令 24 节、25 条 P0 门禁。已具备的主体：审计九件套、前后端分离、八条研究路线、
证据链与分级复算、湿实验交接与统计、任务生命周期、容器化。

未做到的集中在**深度能力**：结构警报与生成模型、语义检索、多智能体、统一实体标识、
专业前端中心化、论文级图表与文档导出。

| 章节 | 缺口数 | 下一优先 |
|---|---|---|
| §09 AIDD 深度功能 | 7 | 高 |
| §10 统一实体标识 | 1（部分完成） | 高 |
| §11 多智能体与工具注册表 | 4 | 高 |
| §12 RAG 语义层 | 6 | 高 |
| §13 组学方法 | 3 | 中 |
| §17 前端功能中心 | 4 | 中 |
| §18 图表与文档导出 | 3 | 中 |

## 二、逐条清单

### §09 AI 药物设计

| 要求 | 状态 | 核实方式 |
|---|---|---|
| GNN 图神经网络（靶点专属训练） | **未开始** | `grep -ril GraphConv v3/*.py` 为空；只有 `utils/teach_lab.py`（V1/V2 教学模块，未接入 V3 路线） |
| PAINS / Brenk 结构警报 | **已具备（本轮）** | `v3/alerts.py`：RDKit 内置 PAINS 480 条 + BRENK 105 条；`screen` 路线为每个候选加 `alerts`/`alert_count` 列，summary 记 `structural_alerts`，报告写出命中数与「不是结论」的口径；实跑 800 候选：命中 739、干净 61、无法解析 0 |
| SHAP 模型解释 | **未开始** | v3/ 内无 `import shap`；此前 grep 命中的 "shap" 是 "shape" 误匹配 |
| 模型不确定性、适用域之外的报告 | 部分 | 适用域已有（`screen` 路线 `in_domain`）；不确定性区间未实现 |
| 药效团、UMAP、Butina 聚类、最大公共子结构 | **未开始** | 四个关键词在 v3/ 内均无 |
| LSTM 分子生成 | **未开始** | `grep -ri LSTM v3/*.py` 为空 |
| KNIME 兼容导出、数据卡、模型卡 | **未开始** | 无对应文件；`evidence/` 下无 card |
| Smina 引擎 | **已接入（本轮）** | `redock` 路线新增 `engine=vina|smina`，服务端校验 `docking.available_engines()`；未安装时任务明确失败并列出已安装引擎，不换引擎冒充。本机只装了 vina，smina 分支经单测（缺引擎报错、选项校验）验证 |
| PLIP 相互作用分析 | **已实现，未接入路线** | `docking.plip_interactions`，未安装时如实报「未安装 PLIP」而非伪造；有 2 项测试；同样没有路线调用 |

### §10 数据库服务层

| 要求 | 状态 | 说明 |
|---|---|---|
| 请求超时 / 重试 / 原始响应保存 | **已具备** | 原有 `fetch_source`，本轮迁入数据服务 |
| 缓存 / 限流 / 版本记录 / 来源记录 | **本轮完成** | `v3/dataservices.py`：内容寻址缓存、按主机限流、ETag/Last-Modified 记为 `version`、每份文档带 url/method/params/sha256/attempts/cache；17 项测试 |
| 统一实体标识（化合物 / 靶点 / 结构 / 疾病） | **已具备（本轮）** | `v3/entities.py`：四类记录 + 格式校验 + 冲突/歧义/立体化学问题；`target`/`herb_disease` 路线把身份写入 `reference.json` 与 `summary.json`，报告在有问题时给出「标识核对提示」；31 项测试 + 1 项路线级断言 |
| 疾病标识 DOID / EFO / MONDO | **已具备校验（覆盖仍限 DOID 使用）** | `entities.disease` 校验三种格式；实际路线仍只用 DOID:9352，EFO/MONDO 数据接入未做 |
| Ensembl ID、ChEMBL Target ID 统一解析 | **未开始** | 无 |
| 映射失败 / 多候选 / 立体化学差异可见 | **已具备（本轮）** | `problems` 以 `invalid/conflict/stereo/ambiguous/missing` 编码记录；`same_entity` 在只有名称时返回 `None` 而不是 `True` |

### §11 AI 科研智能体

| 要求 | 状态 | 说明 |
|---|---|---|
| LLM Provider 统一接口（OpenAI / DeepSeek / 本地） | **已具备（本轮）** | `v3/providers.py`：三家预设（DeepSeek / OpenAI / 本地 llama.cpp server），选择顺序固定并可报出；`GET /api/model` 返回 provider/模型/工具权限/预算余额，**不含密钥**。注：三家都走 OpenAI chat-completions 协议，模块里如实写明，不假装三套协议 |
| 8 个专业角色 Agent | **未开始** | 仍是单一调度调用；本轮只把工具层与 provider 层分开 |
| 工具注册表 + JSON Schema + 结构化输出 | **已具备（本轮）** | `v3/toolregistry.py`：注册表 + 权限模型（`read` / `propose`，无 `execute`），schema 由注册表生成；已注册 `describe_routes`（只读，返回真实路线）与 `propose_plan`；未注册工具被拒，非只读工具不得在对话中执行 |
| 成本与资源预算 | **已具备（本轮）** | 每次调用写 `llm-ledger.jsonl`（provider/模型/purpose/prompt/completion/total/预算余额）；`YCG_LLM_TOKEN_BUDGET` 用尽后拒绝下一次调用；单次上限 `YCG_LLM_MAX_TOKENS` |
| 任务状态机、暂停/取消、失败恢复 | **已具备** | 任务生命周期与取消有实跑证据 |
| 中间结果持久化、证据绑定 | **已具备** | 归档与 handoff |

### §12 RAG 科研知识库

| 要求 | 状态 | 说明 |
|---|---|---|
| 文献关键词检索、PMID/DOI 校验、证据等级 | **已具备** | `v3/rag.py` |
| 用户上传论文 | **未开始** | 无上传入口与解析 |
| 文献分段、向量索引、语义检索、重排序 | **未开始** | 无 embedding、无向量库（pgvector 未引入） |
| 撤稿 / 更正状态提示 | **未开始** | 无 |
| 文献去重 | **未开始** | 无 |

### §13 组学

| 要求 | 状态 | 说明 |
|---|---|---|
| 表达矩阵 QC / PCA / 差异表达 / 火山 / 热图 / GO / KEGG | **已具备** | `omics` 路线实跑 |
| GSEA | **未开始** | `grep -ci gsea v3/omics.py` = 0 |
| 批次效应与协变量处理 | **部分** | 只解析 batch 字段并报告，未做校正 |
| 效应量 | **未开始** | `effect_size` / `cohen` 在 omics 内为 0 |

### §14 分子结构与计算模拟

| 要求 | 状态 | 说明 |
|---|---|---|
| 单分子对接（Vina）、口袋确认、重对接 RMSD | **已具备** | `redock` 路线实跑，最佳重原子 RMSD 0.7389 Å |
| Smina 统一引擎接口 | **已实现，未接入** | 见上；`available_engines()` 会如实报告哪些引擎已安装 |
| 批量虚拟筛选 | **已实现，未接入** | `docking.batch` 有并发/批量上限与失败隔离，但没有路线把候选集交给它 |
| PLIP 蛋白-配体相互作用 | **已接入（本轮）** | `redock` 选项 `plip=true` 时用共晶配体作对照；本机未装 PLIP，实测记录「未获得（服务器未安装 PLIP…）；姿势与分数仍然可用；相互作用表缺失且不伪造」 |
| 批量虚拟筛选 | **已实现，未接入** | `docking.batch` 有并发/批量上限与失败隔离，仍无路线把候选集交给它 |
| 分子动力学 | **已具备（apo）** | 见 §09 与 STATE；不含配体、声明为环境相关复现 |

### §17 前端

| 要求 | 状态 | 说明 |
|---|---|---|
| 工作台 / 计划审核 / 结果查看 / 下载 | **已具备** | 单页工作台 `main.tsx` |
| 12 个功能中心 | **未开始** | 现为单页 + 路线选择，无中心划分 |
| React Flow 科研工作流可视化 | **未开始** | 无 |
| 论文与成果中心、系统与模型管理 | **未开始** | 无 |
| PPI 节点交互、分子三维交互 | **已具备** | `ScienceViews.tsx`（Cytoscape + 3Dmol） |

### §18 论文级成果输出

| 要求 | 状态 | 说明 |
|---|---|---|
| SVG/PDF/PNG/TIFF/CSV/JSON/ZIP | **已具备** | `figures.py`、`archive.py` |
| Word、Excel 导出 | **已具备（本轮）** | `v3/exports.py`：每个归档附 `report.docx`（摘要表 + 报告正文 + 结果表）与 `tables.xlsx`（每表一页；无表时回落为摘要页）；同输入字节稳定；缺库时写 `export-unavailable.txt` 说明缺哪个库与安装命令，而不是静默缺失 |
| Venn | **未开始（有明确原因）** | 归档里只有交集表 `tables/intersection.csv`，没有交集两侧的集合级表；画 Venn 会成为估计。需先新增 `tables/target_sets.csv`（成分侧/疾病侧各自靶点）再画 |
| GSEA、SHAP、化学空间、相互作用图 | **未开始** | 无 |
| RMSD / RMSF / Rg 曲线 | **已具备（本轮）** | `md.py` 逐帧采样 → `tables/frames.csv`；逐残基涨落 → `tables/rmsf.csv`（实测 crambin 46 个 Cα）；`figures_md.py` 出 `md-trajectory` 与 `md-rmsf` 各 4 种格式。面积上界**故意不画时间曲线**（只取决于组成，画出来是直线） |
| 自由能图 | **未开始** | 仍无充分采样的自由能计算 |
| 湿实验统计图 | **未开始** | 无 |

## 三、执行顺序（按依赖与 P0 优先级）

1. **§10 统一实体标识**（部分完成）：化合物/靶点/结构/疾病标识记录 + 歧义报告，
   接到现有 `target`、`herb_disease` 的身份核对上。
2. **§09 结构警报**（PAINS/Brenk）：纯本地计算、可离线验证，先补科学安全网。
3. **§11 工具注册表 + Provider 抽象**：把单工具扩展为注册表，provider 接口化。
4. **§12 语义检索**：上传、分段、向量、重排；需先定 embedding 来源（本地或 API）。
5. **§09 GNN 训练接入**：`utils/teach_lab.py` 的模型迁入 V3 引擎并绑定靶点/终点。
6. **§18 Word/Excel 与缺失图表**（含 MD 多帧曲线与 RMSF）。
7. **§17 前端中心化**：按使用频率拆分，不做空壳页面。
8. **§13 GSEA 与批次校正**。

## 四、本轮完成的一项

| 项 | 证据 |
|---|---|
| §10 缓存 / 限流 / 重试 / 版本 / 来源记录 | `v3/dataservices.py`；`v3/tests/test_dataservices.py` 17 项通过；`v3/science.py::fetch_source` 委托该服务，原 404 不重试的契约测试仍通过 |
| §10 统一实体标识 | `v3/entities.py` + `v3/tests/test_entities.py` 31 项 + `test_identity_route.py` 路线级断言；归档实测 `reference.json` 含 EGFR/P00533/CHEMBL203/1956 与槲皮素 InChIKey、connectivity |
| §09 PAINS / Brenk | `v3/alerts.py` + 8 项测试；`screen` 路线实跑 800 候选 → 命中 739、干净 61；全量 **405 passed / 3 skipped** |
| §14 引擎与 PLIP 接线 | `redock` 路线：真实端到端 9 姿势、最优 RMSD **0.7403 Å**、PLIP 缺失如实记录；新增 `test_redock_engine.py` 5 项 |
| §11 Provider 抽象 + 工具注册表 + 预算 | `v3/providers.py`、`v3/toolregistry.py`、`GET /api/model`；新增 `test_llm_layer.py` 20 项 |
| §18 MD 时间序列 + 曲线 + Word/Excel | `md.py` 逐帧采样与 RMSF、`figures_md.py`、`v3/exports.py`；归档实测含 `report.docx`/`tables.xlsx` 并可被 python-docx/openpyxl 重新打开；新增 `test_exports.py` 12 项；全量 **442 passed / 3 skipped** |
