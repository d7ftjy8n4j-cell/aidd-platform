# 当前状态

## 验收判定

25 条 P0 门禁的逐条判定、证据路径与复现命令见 **[docs/GATES.md](docs/GATES.md)**
（通过 20 · 部分 5 · 未通过 0，2026-12-03 复测）。端到端演示见 [docs/E2E-DEMO.md](docs/E2E-DEMO.md)。

## 概览

V3.0（YCG Research Studio）是 FastAPI + React 的科研工作站。V1/V2 的 Streamlit
教学平台已于 V3 收口后从主线移除，代码保留在标签 `legacy-v2-final` 与 Git 历史中，
不再参与构建、测试与部署。`v3/` 不导入 `streamlit`（`test_core_is_headless` 断言）。

历史阶段记录见 [PHASE2.md](PHASE2.md)、[PHASE3.md](PHASE3.md)、[PHASE4.md](PHASE4.md)；
验收台账与证据见 [ACCEPTANCE.md](ACCEPTANCE.md)。

## 环境（实测）

| 组件 | 版本 | 说明 |
|---|---|---|
| Python（V3） | **3.12** | `numpy==2.5.5` 要求 ≥3.12，3.11 无法安装 |
| Node（前端） | 22 / 26 | `v3/frontend`，`npm ci && npm run build` |
| AutoDock Vina | 1.2.5 | 仅 `redock` 路线需要；置于 PATH |
| Open Babel | **3.1.0（conda-forge 实装）** | 结构制备。Windows 下二进制位于 `%CONDA_PREFIX%\Library\bin\obabel.exe`；非激活 shell 需把该目录加入 PATH。旧机上的 `obabel.exe` 是 shim，其目标二进制缺失 |
| Docker | 29.1.3 | 容器化部署需要 |

## 快速开始（本地，无需 Docker）

```bash
conda create -n ycg-v3 python=3.12 -y && conda activate ycg-v3
pip install -r v3/requirements.txt
python -m v3.bootstrap                 # 克隆固定版本 Pharm-Lab 并校验哈希
cd v3/frontend && npm ci && npm run build && cd ../..
python -m v3.start --port 8000         # API + 已构建前端 + 单 Worker
```

访问 `http://localhost:8000`。`TrustedHost` 只放行 `localhost`/`127.0.0.1`/`[::1]`。

## 端到端演示（第三方可直接跑）

```bash
python -m v3.e2e_demo          # 结束即清理临时工作区
python -m v3.e2e_demo --keep   # 保留工作区与 transcript.txt
```

脚本起真实的 `uvicorn v3.api:app` 与 `v3.worker` 两个进程，在**全新临时工作区 + 离线**条件下走完
建项目 → 审核 → 执行 → 读结果 → 下载科研包 → 逐成员复算；失败非零退出并打印子进程日志。
实测 258 s，`archive.verify` 判定 `byte-identical`（6 成员、偏差 0.0）。转录见 `docs/E2E-DEMO.md`，
其中列明它**不证明**什么（未点浏览器、未联网调用 LLM、无真实湿实验数据、只覆盖一条路线）。

同一条链路的 pytest 版为 `v3/tests/test_e2e_flow.py`（10 项、约 80 s）。

## 离线重跑（第三方）
```bash
python -m v3.offline_pack export v3/local/offline-packs/all-routes-pack   # 从当前缓存导出
python -m v3.offline_pack verify v3/local/offline-packs/all-routes-pack   # 逐条校验 SHA-256
python -m v3.offline_pack install v3/local/offline-packs/all-routes-pack  # 装回工作区缓存
YCG_OFFLINE=1 python -m v3.start --port 8000                       # 之后可按路线重跑
```
离线模式下缓存即使超过 TTL 也会被使用，但会报告 `freshness: stale` 与 `cache_age_s`；
完全没有缓存时仍然明确失败并给出 URL，不联网补取、不用替代数据。

**路线级子包**：`python -m v3.offline_pack export-route <pack> --archive <该次运行的 zip>` 只导出
这一次运行实际读过的条目（范围取自包内 `source-index.json`，不是手工 URL 表）；缓存缺任何一条即导出失败并点名。

## KNIME 列定义
每个归档自动附加 `knime/columns.json`（逐表逐列：`long`/`double`/`boolean`/`string`、缺失计数、
推断理由）与 `knime/README.md`（CSV Reader 步骤；ID 列必须设 String，否则前导零会被数字节点改形）。
类型是**从归档值推断**的，不是人工声明；无 CSV 表格的路线写说明而不是空 schema。

## 两侧靶点 Venn
`network`、`herb_disease` 两条路线归档 `tables/target_sets.csv`（side=drug|disease + gene），
`figures.venn_targets` 从该表重算两侧计数与交集并出 `target-venn` 四格式；**表缺失就不出图**，
避免用交集表估一个 Venn。

## 本地文献索引（词法）
`POST /api/projects/{key}/paper-files` 接收 UTF-8 文本或 PDF（≤5 MiB、≥40 字符）。
PDF 按 `%PDF-` 魔数走 `v3/pdf.py`（实装 pypdf 7.2.0，后端顺序 pypdf → PyPDF2 → pdfminer），
加密、无文本层（扫描件）与过短分别报错，损坏文件返回 422 而不是 500；
实测文本 PDF 抽取 125 字符且 `T790M`/`C797S` 原样保留。
`literature` 路线用 `v3/rag_index.py` 建 BM25 索引（拉丁词 + 中文二元组），归档写
`tables/passages.csv` 与 `summary.local_literature_index`，报告写明**这是词法检索、不是神经语义检索**。
去重按 DOI → PMID → 归一化标题归并并保留 `merged_from` 来源链。

## 前端五个入口
`科研工作台`（13 条路线流程与审核门禁）、`科研编排`（React Flow 画布：节点=该路线登记的步骤，
状态只显示任务级状态并明写不做步骤级推断）、`文献中心`（Europe PMC 检索 → PMID 核对 → 题录表，
仍走同一审核流程）、`论文与成果`（归档索引 → 图表内联预览 / 数据表行数 / 报告与科研包下载，
全部来自 `GET .../artifacts` 与 `.../artifact?path=`）、`证据中心`（任务 × 模型 ID × 数据卡/模型卡摘要
× 加性残差 × 科研包下载）、`系统管理`（`GET /api/system`：版本、实现摘要、引擎、Open Babel/PLIP、
可选组件、取数策略）。系统接口只报「有/没有」，不返回任何密钥。

## 容器化

```bash
docker compose up --build              # api + worker，共享 studio-data 卷
```

镜像内 `python -m v3.bootstrap` 在构建期执行，哈希校验失败即构建失败。

## 十三个研究路线

| 路线 | 内容 | 外部依赖 |
|---|---|---|
| `network` | 甘草×DOID:9352 交集 → STRING v12 → GO/KEGG + 分库 BH | TCMSP 快照、UniProt、Hetionet、STRING、Enrichr |
| `herb_disease` | 成分筛选 → 靶点映射 → 疾病交集 → EGFR 跨库核对 | 同上 + ChEMBL + PubChem |
| `target` | EGFR 身份核查 + CHEMBL50 参考物描述符 | ChEMBL、PubChem |
| `egfr_rf` | 骨架留出随机森林训练与导出 | 仓库内 ChEMBL 快照 |
| `gnn` | **靶点专属图神经网络**：与 `egfr_rf` 同一骨架留出划分，GINE + 纯数字权重导出 | 仓库内 ChEMBL 快照、torch 2.5.1、PyG 2.8.1 |
| `generate` | **分子生成**：字符级 SMILES LSTM，采样后过 Lipinski / 结构警报 / 新颖性过滤；**不产出任何活性数值** | 仓库内 ChEMBL SMILES 列、torch 2.5.1 |
| `screen` | **批量筛选**：训练 → 排除训练重叠 → 打分 → 适用域 + Lipinski → 候选清单（可选骨架配额排序） | 仓库内 10203 条候选快照（无网络） |
| `egfr_external` | 冻结模型的外部测定核验（含负结果） | 11 项 ChEMBL 测定快照 |
| `redock` | DAPK1 5AUW × 槲皮素参考重对接 | RCSB、PubChem、Vina、Open Babel |
| `md` | **短程分子动力学**：上传受体 PDB 与配体 SDF → 加氢、溶剂化、最小化、生产模拟 → RMSD / Rg / 面积上界 / 势能 + 轨迹入包 | OpenMM、RDKit |
| `docking_batch` | **批量对接**：上传受体 PDB 与配体库（SDF 或 SMILES）→ 研究者给定搜索盒 → 逐配体 Vina/Smina → 同一盒子内排序，失败与拒绝逐条列出 | Vina、Open Babel、RDKit |
| `literature` | **文献检索**：Europe PMC 题录 + PMID/DOI 核对 + 撤稿标记；可选对上传文献建 BM25 词法索引（不是语义检索） | Europe PMC（可离线包） |
| `omics` | **表达矩阵**：QC → PCA → 差异表达 → 火山/热图 → 与靶点集交叉；计数矩阵被拒绝（需负二项） | 用户上传 |

## 关键性质（均有测试或实跑证据）

- **无 UI 依赖**：`test_core_is_headless` 断言 `streamlit` 未导入。
- **模型绑定**：预测要求 `target/endpoint/features` 与模型卡一致，否则拒绝。
- **证据链**：归档含 `source-index.json`（逐文件 URL + SHA-256）与 `manifest.json`（版本 + 实现哈希）。
- **分级复算**：`byte-identical` / `numerically-equivalent`（上报最大相对偏差）/ `divergent` / `uncomparable`。
- **湿实验交接**：6/6 路线产出 `ycg-handoff/1`，每条命题带 `falsifier`，`signed_by_platform` 恒为 false。
- **AI 只能提案**：未注册工具调用被拒；跳过交集或忽略 STRING/富集请求的计划在审核时返回 409。
- **任务唯一性**：`one_active` 唯一索引 + 文件锁，实测 8 并发 approve 恰好 1 个成功。
- **多样性排序**：`ranking=scaffold` 按骨架配额选取（每骨架保底 1 个、其余按 n^0.5 加权、
  组内按分降序），`summary.json` 报告 `score_cost`、`max_single_scaffold_share`；
  `score` 仍是默认值，既有归档的复算不受影响。

## 测试

```bash
# V3（需要 conda ycg-v3 与 v3.bootstrap）
python -m pytest v3/tests -q                       # 全量，含联网用例
python -m pytest v3/tests -q -m "not network"      # 不联网，确定性
YCG_OFFLINE=1 python -m pytest v3/tests -q         # 断网机器：联网用例自动跳过并注明原因

# Pharm-Lab（独立仓库，需 matplotlib-venn / pyvis）
cd ../pharm-lab && python -m unittest discover -s tests   # 13 tests, skipped=2

# 压力/容量（需运行中的服务）
python v3/tests/stress_probe.py http://127.0.0.1:8000
```

`v3/tests/conftest.py` 登记了 `network` 标记，清单只有一处（`NETWORK_MODULES`）：
只有真正打第三方服务的用例才在表内，加一个模块是有意的动作。这样一次超时不会被当成回归。

生命周期用例在 `test_studio.py`（`test_review_and_cancel`、`test_interrupted_worker_can_resubmit`）
与 `test_hardening.py`（`test_second_approval_while_a_task_is_active_is_refused`）；
`stress_probe.py` 做并发压测。验收判定见 `docs/GATES.md`。

- **取数策略集中**：`v3/dataservices.py` 负责缓存、按主机限流、有界重试与
  来源/版本记录；`science.fetch_source` 委托它，八条路线因此共享同一套行为。
  离线时只读缓存，缺缓存即报错并指出 URL。
- **缓存可关闭**：`YCG_HTTP_CACHE=0`；离线开关 `YCG_OFFLINE=1`；
  `YCG_HTTP_TIMEOUT` / `YCG_HTTP_RETRIES` 覆盖读超时与重试次数——
  **这两个变量在第四十五轮之前只是被文档提及、代码从未读取**，现在由
  `dataservices.with_env_overrides` 真正生效，且失败信息里的 `超时 read=…` 与
  `第 N 次` 就是生效值（4 项测试 + 一次真实报错实测）。
- **标识解析**：`v3/resolve.py` 把基因符号/登录号解析成跨库标识（UniProt、Ensembl、
  ChEMBL），把疾病名解析成 DOID/EFO/MONDO。三条硬规则：多候选**不选定**、查不到与
  **查不了**分开记录（`missing` vs `source_unavailable`，后者点名 URL）、每次请求都留
  URL+摘要。`GET /api/resolve/target`、`GET /api/resolve/disease` 只读。

- **标识与警报**：`v3/entities.py` 统一化合物/靶点/结构/疾病标识，格式错误在边界抛出，
  冲突、多候选与立体化学差异记入 `problems` 并随归档保存；`v3/alerts.py` 用 RDKit 内置
  PAINS(480)/BRENK(105) 为 `screen` 候选加注，命中是复核理由、不是结论，也**不自动过滤**。

### 成果导出
每个归档附加 `report.docx`（摘要表 + 报告正文 + 结果表）与 `tables.xlsx`（每表一页，
无表时回落为摘要页），作为 captures 保存：视图随渲染器版本变化，不参与逐位复算。
缺 `python-docx`/`openpyxl` 时写入 `export-unavailable.txt` 说明缺哪个库。

分子动力学另出 `tables/frames.csv`（逐帧 RMSD/回转半径/势能）与 `tables/rmsf.csv`
（逐残基涨落），以及 `md-trajectory`、`md-rmsf` 两幅图。面积上界不画时间曲线——它
只取决于原子组成。

### 模型服务
`v3/providers.py` 统一 DeepSeek / OpenAI / 本地 llama.cpp server（三者同为
OpenAI chat-completions 协议）。选择顺序：`YCG_LLM_PROVIDER` → 有密钥的预设
（deepseek 优先）→ 本地。每次调用写 `llm-ledger.jsonl`，`YCG_LLM_TOKEN_BUDGET`
用尽即拒绝下一次调用。`GET /api/model` 返回当前 provider、工具权限与预算余额（不含密钥）。

AI 仍只有提案权：注册表里没有 `execute` 权限，`describe_routes` 是唯一的只读工具，
`propose_plan` 的结果必须经人工审核才能排队。

### 森林内分歧
`model.vote_stats` 给出 64 棵树叶子概率的均值、std、5–95 分位与极值；`screen` 为候选清单
逐条写 `tables/screen_uncertainty.csv`，摘要记阈值（0.05）、实测数、命中数与最大分歧分子。
**口径**：这是集成内部的分歧，不是抽样置信区间，也未校准；分歧小只说明这组树彼此一致。
实测 800 候选 / 20 个候选清单时最大分歧 0.0265 —— 本身就说明在这批数据上「分歧」区分度有限，
这一点写在摘要的 note 里，而不是拿来当筛选依据。

### 模型归因（SHAP）
`v3/explain.py` 用 `shap.PermutationExplainer` 解释**归档模型本身**：打分函数走
`model.score_features` 的同一条树遍历，不重新训练；背景是训练集按 SMILES 排序后的等距抽样 40 个。
`screen` 对候选清单前 3 名做归因，写 `tables/shap_contributions.csv` 与 `figures/screen-shap`（四格式），
摘要记录方法、背景大小、seed、`max_evals` 与**加性残差**（实测 8.88e-16）。
口径：SHAP 值只解释模型算术相对背景平均的推动量，不是因果证据；未安装 shap 时写
`available: false` 并给出安装命令，不伪造解释。

### 化学信息学读数
`v3/cheminformatics.py` 提供四项：Butina 聚类（距离阈值 0.4）、rdFMCS 公共子结构（带超时与覆盖度）、
RDKit BaseFeatures 药效团家族计数、Morgan 位矩阵的 PCA 二维投影。`screen` 路线把它们写进
`summary.cheminformatics` 与 `tables/{shortlist_clusters,screen_space}.csv`，并渲染
`screen-chemical-space`（四格式）。投影**默认是 PCA 不是 UMAP**，轴标注解释方差（实测 10.6% / 6.3%）；
`projection="umap"` 可选，缺 `umap-learn` 时退回 PCA 并在摘要写明请求与原因（轴标签随实际方法变）。
表与摘要都写明这一点；簇数用来把「20 个分子」改述成「9 个簇、最大簇占 30%」。

### 数据卡与模型卡
`egfr_rf` 与 `screen` 每次训练都写 `cards/dataset-card.json`、`cards/model-card.json`、
`cards/model-card.md`，摘要记录两者的 SHA-256。卡片固化靶点白名单（只允许
`CHEMBL203`/P00533）、终点与标签定义、12 个描述符的顺序、清洗阶段、骨架划分、
训练范围、未校准状态，以及「明确不适用」清单（临床疗效、跨靶点迁移、把骨架留出
AUC 当前瞻性能）。`external_validation` 缺省写 `not_run_in_this_archive`——沉默不读作通过。
同一份数据卡在 `egfr_rf` 与 `screen` 两条路线上得到相同摘要（`4615ce4d…`），可作为
跨路线一致性检查。

### 图神经网络（`gnn` 路线）
`v3/gnn.py` 训练一个靶点专属 GINE：38 维原子特征（元素/度/形式电荷/杂化/氢数 one-hot
+ 芳香性 + 成环）、7 维键特征（键型 one-hot + 共轭 + 成环）、3 层带残差与 BatchNorm、
mean+max 池化。**划分复刻 `v3/model.py` 的同一过程**（非手性 Murcko + `GroupShuffleSplit(seed=42)`），
并把留出集算成 `split_signature`；实测两条路线的留出分子逐分子相同、骨架交集为 0，
所以 `gnn` 与 `egfr_rf` 的指标可以并排读。验证集只从训练骨架里切（seed 7），早停不碰留出集。

权重以**纯数字**写进 `model.json`（42 个数组、38,087 个参数），不是 pickle：
归档脱离训练环境也能打开与重算，也不会被反序列化成代码执行。
墙钟耗时**不进归档**（不可复现），由任务运行时记录。

实测（1606 分子清洗后，留出 278：228 阳性 / 50 阴性）：
ROC-AUC 0.8894、AP 0.9731、平衡准确率 0.8130，训练 15 轮（最佳第 3 轮）。
同留出集上森林为 0.8768 / 0.9673 / 0.5500——平衡准确率的差距主要来自森林阈值未校准，
**不构成「GNN 更好」的证据**；两者都只是同一历史快照的单次骨架留出。
归档 8 成员复算 `byte-identical`，两次独立训练的 `model.json` 逐位相同。

旧教学实现 `utils/teach_lab.py::train_gnn_model` 用随机 8:2 划分（同骨架跨训练/测试），
属 P0-A 禁止的泄漏，已审计并明确**不接入**。

### 分子生成（`generate` 路线）
`v3/generate.py` 训练字符级 SMILES LSTM（emb 64 / hidden 128 / 2 层），语料是仓库内
`chembl_egfr_full_2026.csv` 的 **SMILES 列**；`pIC50` 列不参与训练，输出里**没有任何活性列**。
超长序列直接剔除不截断（截断后的串常是另一个甚至无法解析的分子），剔除条数入卡。

评估与模型一起交付，因为「生成了 500 个分子」不是结果：

| 指标 | 分母 |
|---|---|
| 有效性 | 全部采样（非法结构计入，不剔除） |
| 唯一性 | 可解析条数 |
| 新颖性 | 去重后条数（规范化精确匹配，不是新化学） |
| 骨架新颖性 | 生成的 Murcko 骨架数 |
| 内部多样性 | 去重分子两两 1 − Tanimoto 的均值（有对数上限） |

实跑 20 轮（8 线程、300 条）：T=0.8 有效性 **38.3%**（115/300）、唯一性 93.0%、
新颖性 85.0%、骨架新颖 58.2%；T=1.0 有效性 17.7%、骨架新颖 66.7%。温度越低越合法、
越高越多样，所以 `temperature` 入归档、默认 0.8。**38% 有效性说明容量与训练量不足**，
报告如实这么写，不归因于语料。

复现：8 线程两次训练权重逐位相同；**1 线程与 8 线程不同**，因此线程数写进卡片与设置，
重放必须同线程数。归档 6 成员复算 `byte-identical`。

### 对接引擎
`redock` 路线支持 `engine=vina|smina` 与 `plip=true`。引擎由服务端实际探测，未安装则任务
失败并列出已安装引擎；PLIP 缺失时记录「未做」并保留姿势与分数，不伪造相互作用表。

## 已知限制

1. **外部数据源限速**：`raw.githubusercontent.com` 实测可达但可能 22–64 s，偶发
   `RemoteDisconnected`。V3 侧默认 read=180 s、4 次重试，可由 `YCG_HTTP_TIMEOUT` /
   `YCG_HTTP_RETRIES` 调整；Pharm-Lab 内嵌值受哈希保护不可改，其联网契约测试另有
   `tests/_net.py` 提供放宽策略。
2. **单研究者定位**：无多租户鉴权；服务默认回环监听。
3. **模型筛选用途未通过**：`egfr_external` 在阴性压力组校准后特异度 0，见
   [PHASE4.md](PHASE4.md)。该负结果被保留，未做美化。
4. **对话式编排**：LLM 仅在 8 条受限路线中选择，不生成数值、不执行系统命令。
5. **MD 时间序列不参与逐位复算**：`tables/frames.csv` 与 `tables/rmsf.csv` 描述同一次运行
   的过程，其数值坐在与终态相同的建模噪声上；小涨落的相对偏差可以超过任何有用的容差
   （实测 10 ps 运行时 RMSF 偏差 31%）。因此这两份序列在复算策略里声明为不比较，
   只有 `tables/observables.csv` 仍按 rel_tol 0.25 比较。
6. **重对接复现类别**：`redock` 的受体制备由 Open Babel 质子化加氢，加氢坐标**不逐位复现**
   （同输入两次制备 SHA-256 不同，1166 行差异全在氢坐标）。配体制备、9 个姿势与分数逐位
   一致，因此只把 `docking/receptor.pdbqt` 排除在逐位比较之外并在归档里写明理由，其余成员
   仍按 `byte-identical` 复算。另：最优 RMSD 由 Open Babel 版本决定（3.1.0 实测 0.7403 Å，
   旧环境 3.2.1 记录 0.7389 Å），跨版本比较须说明制备工具差异。
7. **MD 复现类别**：分子动力学路线声明为 `environment-dependent`。输入与参数逐项固定
   （含加氢/溶剂化的随机种子），但 OpenMM 内置的加氢最小化不逐位复现：同参数复跑坐标
   差异约 3e-4 Å，可能改变溶剂剔除数量（实测粒子数 7665 vs 7668）。离线复算因此只对
   `tables/observables.csv` 做容差比较（rel_tol 0.25）并逐次上报实测偏差，不声称能复现
   同一条轨迹；`summary.json` 记录每次的粒子数与残基数并标记为环境相关。
8. **MD 配体状态**：Amber14 无小分子模板，OpenMM 力场无法读取 GAFF 参数，因此默认运行
   是游离蛋白（apo）轨迹，`ligand_included` 与报告都明确标注；当前不提供结合态结论。

## 下一阶段

见 [ROADMAP.md](ROADMAP.md)。当前优先：MD 结合态参数化（GAFF 参数接入 OpenMM 力场）、
候选分子批量筛选的适用域收紧、论文级图表导出、多用户鉴权评估。
