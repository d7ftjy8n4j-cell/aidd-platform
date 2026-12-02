# V3.0 P0 首轮

## KNIME 列定义导出 · 第二十九轮（2026-12-02）

§09 列出「KNIME 兼容导出」，此前既没有文件也没有说明。KNIME 读 CSV 本身不难，
真正会在导入时出事的是**列类型**：化学 ID 被当数字会丢前导零，含空值的数值列会变成字符串。

**`v3/knime.py`（新）**，每个归档自动附加两个成员：

- `knime/columns.json`：逐表逐列推断 `long` / `double` / `boolean` / `string`，
  带 `missing` 计数与 `reason`（为什么是这个类型），并写明推断规则；
- `knime/README.md`：CSV Reader 具体步骤（分隔符、引号、编码、Spec 页签），
  以及「ID 列一律设 String」的原因。

类型**从归档值推断**，不是人工声明；`missing` 只计数不填充——「0 缺失」和「有缺失」在
KNIME 的统计节点里行为不同。没有 CSV 表格的路线（如 `target`）写一份说明，
而不是生成一个空 schema 假装导出成功。

**实跑**

```
egfr_rf（YCG_OFFLINE=1）  complete 复算通过   归档 30 成员
knime/columns.json · knime/README.md
model_membership: 1606 行
  molecule_chembl_id string / smiles string / label long / scaffold string / split string
  heldout_score double missing=1328   ← 训练行本来就没有留出分数，不是数据损坏
target（无表格路线）  complete 复算通过   归档 14 成员 → 仅 knime/README.md（写明未生成列定义）
```

作为 captures 写入，因此不参与逐位复算。

**测试**：新增 `test_knime.py` 8 项（整数/浮点/布尔/字符串区分、前导零 ID 落为 long 且记录理由、
缺失计数、混合值降级字符串、整列为空、确定性、无表格路线给说明、空表报错）；
全量 **588 passed / 3 skipped**（93.14 s）。

**文档**：GAPS 的 KNIME 行改为已具备、FEATURE_MATRIX 新增行、STATE 新增小节、
ACCEPTANCE 测试数同步。

## 两侧靶点 Venn + 路由结构守卫 · 第二十八轮（2026-12-02）

GAPS 里 Venn 一直标着「未开始（有明确原因）」：归档只有交集表，画 Venn 就是估计。
本轮先把**两侧**补齐，再画图。

**`tables/target_sets.csv`**：`network` 与 `herb_disease` 两条路线输出
`side=drug|disease` + `gene` 的长表。新增成员属于 `added_members_not_in_archive`，
旧归档仍可复算。

**`figures.venn_targets`**：从这张表重算两侧计数与交集，出 `target-venn` 四格式；
表缺失或只有一侧时**不出图**（返回空），所以旧归档不会被一张估算的图污染。

**实跑（`YCG_OFFLINE=1`，走已装离线包）**

```
herb_disease  complete 复算通过   归档 26 成员
tables/target_sets.csv · figures/target-venn.{svg,pdf,tiff,png}
tables/intersection.csv 42 个基因
```

**过程中自己造成并修掉的一个结构事故（记录下来）**

用脚本把 `_target_sets()` 插到 `network.analyze` 与 `science.run` 的**函数体中间**，
于是函数体被从插入点切断：后面的几百行变成助手函数里的不可达代码，`run` 变成返回 `None`。
表现是任务 `failed: TypeError: 'NoneType' object is not a mapping`，而单元测试当时仍全绿
（因为没人测「run 返回了什么」）。修复方式是把两个助手移到模块末尾，并新增
`test_route_structure.py` 4 项守卫：`science.run` 仍含 `def table(`、`network.analyze`
仍含 `return outputs`、未知路线仍被拒、两个助手在模块级可调用。

**测试**：新增 `test_venn.py` 4 项（计数来自表、无表不出图、单侧拒绝、重复基因不放大）
+ `test_route_structure.py` 4 项；全量 **580 passed / 3 skipped**（104.79 s）。

**文档**：GAPS 的 Venn 行改为已具备并删掉「有明确原因」、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 本地文献索引：上传 / 分段 / BM25 / 去重 · 第二十七轮（2026-12-02）

§12 要求「用户上传论文、文献分段、检索重排序、文献去重」。此前 `rag.py` 只有 Europe PMC
题录关键词检索，用户自己手上的综述完全进不了平台。

**先划清边界**：没有 embedding 模型，也没有向量库。所以本轮做的是**词法**能力，
并且在方法名、摘要 note、报告正文三处都写「词法检索，不是神经语义检索」——
把 BM25 叫成语义检索是最容易犯、也最难被发现的错。

**`v3/rag_index.py`（新）**

| 能力 | 实现 |
|---|---|
| 分段 | `split_text`：按段落切；超长段在句末切，找不到句末则硬切并标 `hard_cut`；**短段落保留**——一句话可能就是答案（第一版丢掉了它，检索直接返回 0 条，被测试抓到） |
| 检索 | `BM25`（k1=1.5, b=0.75）：拉丁词小写切分 + 中文二元组；`search` 返回 rank/score/chunk_id/source/text |
| 去重 | `dedupe`：DOI → PMID → 归一化标题，归并后保留 `merged_from` 来源链并返回合并数 |

**接线**：`POST /api/projects/{key}/paper-files`（UTF-8 文本、≤5 MiB、≥40 字符；PDF 字节被拒
并提示先转文本）；`literature` 路线在拿到题录后，对上传文献建索引并出
`tables/passages.csv` + `summary.local_literature_index`，报告追加「本地文献（用户上传）」小节。
Worker 为 literature 路线装载上传件（`load_papers`），因此上传→审核→运行链路是通的。

**实跑（HTTP + 真实 Worker）**

```
project 859bea9e…   upload 201  chars 258  sha 2e1e70ae…
RESULT complete 复算通过   归档 12 成员
local_literature_index: n_documents 1 / n_chunks 4 / n_hits 3
  method BM25（拉丁词 + 中文二元组；词法检索，不是神经语义检索）
passages.csv: 1 0.508832 egfr-resistance-review.txt#1 …
              2 0.318735 egfr-resistance-review.txt#2 "…T790M 突变在 ATP 口袋入口…"
```

**测试**：新增 `test_rag_index.py` 8 项（分词、分段与短段保留、句末切分、BM25 命中、
空查询/空语料拒绝、去重与 merged_from、标题归一化、方法自述）、`test_paper_upload.py` 3 项
（UTF-8 接受、二进制拒绝、过短拒绝）、`test_literature.py` 2 项（上传后索引与口径、无上传时保持纯远程）；
全量 **572 passed / 3 skipped**（103.04 s）。

**文档**：GAPS 的上传/分段/检索/去重四行据实改写（语义检索仍标未开始）、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 前端四中心 + 系统自检 · 第二十六轮（2026-12-02）

§17 要求把单页工作台拆成功能中心。此前是一个页面 + 路线下拉：文献结果、证据摘要、环境状态
都要靠翻归档才知道。本轮拆出四个入口，全部接真实接口。

**`GET /api/system`（新）**

返回 Python 与包版本、实现文件摘要、已装/支持的对接引擎、Open Babel 与 PLIP 的路径、
可选组件（openmm / shap / python-docx / openpyxl）的布尔值、离线与缓存策略。
**只报「有/没有」和路径，不返回任何密钥**——有测试逐个关键字断言。

**`Centers.tsx`（新）**

| 入口 | 内容 | 数据来源 |
|---|---|---|
| 科研工作台 | 原有 11 条路线流程、计划审核与结果视图 | 不变 |
| 文献中心 | 检索词 + 审核人 → 建项目 → 审核 → 轮询 → 题录表（#/声明类型/标题/PMID/DOI/年份） | 同一套 `/api/projects`，**不绕过审核门禁** |
| 证据中心 | 任务 × 模型 ID × 数据卡/模型卡摘要 × 加性残差 × 科研包下载 | `/projects`、`/result` |
| 系统管理 | 版本、引擎、Open Babel/PLIP、可选组件、取数策略、实现摘要 | `/api/system` |

侧栏新增「功能中心」导航，主区按中心切换；工作台原有 JSX 整体包进一个分支，行为不变。

**实跑**

```
GET /api/system → 200
  routes 11 · engines installed ['vina'] · open_babel True
  optional {openmm: True, shap: True, python_docx: True, openpyxl: True}
  policy {offline: False, cache: True}
GET /        → 200（dist 已重建：37 modules → 含 Centers）
```

**测试**：新增 `test_system_api.py` 5 项（版本、引擎集合、可选组件为布尔、路线与策略、
不含 api_key/secret/password/sk- 等字样）；`tsc --noEmit` 与 `vite build` 通过；
全量 **559 passed / 3 skipped**（90.73 s）。

**文档**：GAPS 的「12 个功能中心」改为「部分具备」并列出四个入口、系统管理行改为已具备、
FEATURE_MATRIX 新增两行、STATE 新增「前端四个入口」小节、ACCEPTANCE 测试数同步。

## 多路线离线覆盖 + Open Babel 解析集中 · 第二十五轮（2026-12-02）

上一轮只证明 `egfr_rf` 能离线重跑。本轮把覆盖面扩到**所有依赖外部数据的路线**，
过程中撞出一个会让 `redock` 直接失败的真缺陷。

**离线覆盖面（同一台机、只换缓存）**

| 路线 | 在线 | 离线（装 pack 后） |
|---|---|---|
| `target` | complete / 复算通过 | complete / 复算通过 |
| `literature` | complete / 复算通过 | complete / 复算通过 |
| `redock` | complete / 复算通过 | complete / 复算通过 |
| `herb_disease` | complete / 复算通过 | complete / 复算通过 |
| `network` | complete / 复算通过 | complete / 复算通过 |
| `egfr_rf` | 上一轮 | complete / 复算通过 |

pack：16 条目 / 4,196,851 字节（缓存 5.4 MB），`verify` 逐条校验通过。

**撞出的缺陷：`redock` 被 PATH 上的坏 obabel 打死**

第一次在线跑 `redock` 得到 `ValueError: obabel 退出码 1`。原因与上一轮批次对接相同：
Windows 上 `obabel` 在 PATH 里是 Anaconda shim，底层二进制缺失。上一轮只在
`docking_batch` 里修，`redock` 走的是 vendored `vina_worker`，仍会踩。

修复：把 `ensure_obabel()` 上移到 `docking.py`（引擎层），`docking_batch` 改为委托，
`redock` 在两个引擎之前调用它，并把解析到的二进制写进 `summary.obabel_binary`。
两条路线共用一份实现，避免下次再分裂。

**测试**：新增 2 项（解析到当前环境的二进制且 PATH 首位为其目录；缺失时明确报错），
全量 **554 passed / 3 skipped**（90.59 s）。

**文档**：GAPS/FEATURE_MATRIX 的离线行改为「覆盖 6 条路线」、STATE 的命令换成
`all-routes-pack`、ACCEPTANCE 测试数同步。

## 森林内分歧 · 第二十四轮（2026-12-02）

§09 把「模型不确定性」列为要求。此前只有适用域（`in_domain`）——「在不在域内」和
「这个分数有多稳」是两件事。本轮补后者，并且**只补一个站得住的口径**：集成内部分歧。

**`model.vote_stats()`**

返回 64 棵树叶子概率的均值、population std、5–95 分位与极值。均值与 `predict` 的分数
逐位相同（有断言），所以它描述的就是归档模型本身，不是另一个模型。

**接线**：`screen` 为候选清单逐条写 `tables/screen_uncertainty.csv`（rank / score /
vote_std / p05 / p95 / n_trees / 最近训练相似度 / 是否在域），摘要写
`model_uncertainty`：方法、树数、阈值（`SPREAD_FLAG = 0.05`）、实测数、命中数、最大分歧分子。

**新增表而不是改旧表**：把列加进 `screen_predictions.csv` 会让所有既有归档在复算时报
「不一致」。新成员属于 `added_members_not_in_archive`，`archive.verify` 一向容忍，旧归档照常通过。

**口径（写进代码与摘要，不是脚注）**：这是集成内部的分歧，**不是抽样置信区间，也未校准**；
分歧小只说明这组树彼此一致，不说明预测正确。

**实跑（800 候选 / top 20 / 骨架配额）**

```
complete 复算通过   归档 38 成员
model_uncertainty: n_trees 64 / n_measured 20 / flag_threshold 0.05 / n_flagged 0
                   highest_spread_std 0.026486
```

最大分歧 0.0265 低于 0.05 —— 这本身就是结论：在这批候选上「分歧」几乎不区分分子，
拿它当筛选依据会误导。摘要 note 写明了这一点。

**测试**：新增 `test_uncertainty.py` 4 项（均值等于 predict、std/分位与手工 numpy 计算一致、
口径文案、坏结构拒绝）+ `test_screen.py` 断言 1 项；全量 **552 passed / 3 skipped**（97.87 s）。

**文档**：GAPS 的不确定性行改为「已具备（有限口径）」并列出仍未做的抽样不确定度与共形预测、
FEATURE_MATRIX 新增行、STATE 新增小节、ACCEPTANCE 测试数同步。

## 离线数据包 + 导出确定性修复 · 第二十三轮（2026-12-02）

P0-15 要求「一个端到端案例能离线复算」。归档自带的 `复算通过` 早已成立，但**换一台机器
重跑**不行：`YCG_OFFLINE=1` 下 `egfr_rf` 直接失败，因为本地 HTTP 缓存里没有
`target/CHEMBL203.json`。也就是说第三方只能验证一份已存在的归档，不能自己跑一遍。

**`v3/offline_pack.py`（新）**

- `export`：把缓存逐条导出为内容寻址 pack（`blobs/<sha256>` + `pack.json` 记录
  url / params / 摘要 / 抓取时间 / 上游版本）。缓存自带的摘要与负载不符时**拒绝导出**，
  不把这个矛盾传下去；
- `verify`：逐条重算 SHA-256 与长度，缺文件或摘要不符即报错；
- `install`：先 `verify`，再写回工作区缓存，`fetched_epoch` 保留原始抓取时间；
- CLI：`python -m v3.offline_pack export|verify|install`。

**离线读取的新鲜度语义（`dataservices.py`）**

离线模式命中缓存时**不再因 TTL 过期而拒绝**——没有别的来源，仅因「旧」就拒用一份摘要
已校验的副本，会让每个离线包到期作废。取而代之：返回 `freshness: stale|fresh` 与
`cache_age_s`，让调用方看见数据有多旧。在线模式 TTL 行为不变（有测试）。

**实证（同一台机、只改缓存）**

```
装上 pack： YCG_OFFLINE=1 → egfr_rf → complete 复算通过
清空缓存： YCG_OFFLINE=1 → egfr_rf → DataServiceError: 离线复算缺少缓存：
           https://www.ebi.ac.uk/chembl/api/data/target/CHEMBL203.json（来源 chembl）
```

**顺带修掉一个真缺陷：Word/Excel 导出并不逐位稳定**

全量测试在本轮第一次跑出 `test_the_export_is_deterministic` 失败——单独跑却通过。
原因：python-docx 与 openpyxl 在保存时写入**当前时间**（`dcterms:created/modified`）
和 ZIP 条目时间戳，所以同一份结果隔一秒导出就不同；旧测试两次调用落在同一秒，掩盖了它。
修复：固定 core properties、保存后把包内 `docProps/core.xml` 的时间戳钉成常量、
ZIP 条目用固定 `date_time` 重写。测试改为中间 `sleep(1.2)`，让它以后真的能抓到这类回归。

**测试**：新增 `test_offline_pack.py` 9 项（导出/校验/篡改检测/缺文件/安装后离线可读/
过期副本仍可用且标注/在线仍会重取/无缓存仍拒绝），全量 **547 passed / 3 skipped**（91.40 s）。

**文档**：GAPS 新增离线包行、STATE 增「离线重跑（第三方）」小节、FEATURE_MATRIX 新增行、
ACCEPTANCE 测试数同步。

## 模型归因（SHAP）· 第二十二轮（2026-12-02）

§09 要求 SHAP 模型解释。此前 `v3/` 里没有 `import shap`，也没有任何归因产物——
模型会给 0.98 分，但没人知道这 0.98 是被哪几个描述符推上去的。

**依赖先验证再动手**：`shap 0.54.1` 有 `cp312-abi3` 轮子，`Requires-Dist` 里**没有 numba**，
所以不需要降级 numpy 2.5.5（清华镜像在本机不可用，改用官方索引）。装后 `numpy/sklearn`
版本未变，`requirements.txt` 钉到 `shap==0.54.1`，`THIRD_PARTY_NOTICES.md` 记 MIT 与出处。

**`v3/explain.py`（新）**

- 解释对象是**归档模型本身**：打分走 `model.score_features`，与 `predict` 共用同一条树遍历
  （新增的 `score_features` 被 `predict` 复用，避免两条路径漂移）；
- `shap.PermutationExplainer` + `maskers.Independent`，背景是训练分子按 SMILES 排序后的
  等距抽样 40 个（确定性，不用随机种子抽）；
- 每条结果给 `base_value`、逐特征 `shap`、`score`，并计算**加性残差**
  `|base + Σshap − score|`，写进结果；
- `max_evals` 不小于 `2×特征数+1`（shap 的硬要求，低于它会在库里抛错），实际值写进
  `library.max_evals`；
- 未安装 shap 时抛 `ExplainError`，`screen` 路线写 `available: false` 与安装命令，不伪造。

**接线**：`screen` 对候选清单前 3 名做归因 → `tables/shap_contributions.csv`、
`summary.model_explanations`、`figures/screen-shap`（四格式，横轴为平均 |SHAP|）。

**实跑证据（HTTP + 真实 Worker，800 候选 / top 20 / 骨架配额）**

```
complete 复算通过   归档 37 成员
method   shap.PermutationExplainer（背景 40 个训练分子等距抽样）
library  shap 0.54.1 · seed 7 · max_evals 25
max_additivity_residual 8.882e-16
rank-1   score 0.985614  base 0.873025
         HBA +0.0448 · RingCount +0.0203 · AromaticRings +0.0140 · MolMR +0.0138
figures  screen-shap.{svg,pdf,tiff,png}
```

**测试**：新增 `test_explain.py` 10 项（同一模型、长度校验、加性、同种子确定性、背景声明、
口径含「不是因果证据」、空输入/坏分子/缺库降级、表格覆盖全部特征）+ `test_screen.py`
归因断言 1 项；全量 **538 passed / 3 skipped**（90.28 s）。

**文档**：GAPS 的 SHAP 两行改为已具备、FEATURE_MATRIX 新增行、STATE 新增小节、
ACCEPTANCE 测试数同步。

## 化学信息学读数 · 第二十一轮（2026-12-02）

§09 要求药效团、Butina 聚类、最大公共子结构，§18 要求化学空间图。此前四个关键词在 `v3/`
里一个都没有，筛选结果只能说「前 20 个分子」——而 20 个分子常常只是 2 个骨架的类似物。

**`v3/cheminformatics.py`（新）**

- `butina_clusters()`：Morgan r=2 / 2048 bit，Butina 距离阈值 0.4；返回簇号、簇大小、
  单例数、最大簇占比，无法解析的输入逐条列出；
- `mcs()`：rdFMCS（元素 + 键序比较、仅完整环、带超时），返回 SMARTS、原子/键数、
  覆盖度与截断说明；
- `pharmacophore_profile()`：RDKit BaseFeatures 家族计数（Donor/Acceptor/Aromatic/…）；
- `chemical_space()`：Morgan 位矩阵的 PCA 二维投影 + 解释方差。
  **明确写成 PCA，不是 UMAP / t-SNE**——装配 UMAP 需要新依赖，把 PCA 图叫「化学空间嵌入」
  属于夸大。

**接线**：`screen` 路线把四项写入 `summary.cheminformatics`，明细入
`tables/shortlist_clusters.csv` 与 `tables/screen_space.csv`，并由 `figures.chemical_space`
渲染 `screen-chemical-space` 四格式。少于 3 个分子时投影直接标记不可用，不画两个点冒充平面。

**一处上游 API 变化**：本机 RDKit 2026.09 的 `Butina.ClusterData` 只接受压缩下三角距离
（n(n-1)/2），不接受方阵；按此构造后才跑通。

**实跑证据（HTTP + 真实 Worker，800 候选 / top 20 / 骨架配额排序）**

```
complete 复算通过   归档 32 成员（含 4 个化学空间图文件）
clusters:  20 个候选 → 9 簇，最大簇 6（30%），单例 4
MCS:       6 原子 / 6 键，SMARTS [#6]1:&@[#7]:&@[#6]:&@[#7]:&@[#6]:&@[#6]:&@1，coverage 1.0
pharmacophore: Acceptor 111 / Aromatic 67 / Donor …（20 个分子合计）
space:     PCA 解释方差 10.6% / 6.3%，注明「不是 UMAP / t-SNE」
```

**测试**：新增 `test_cheminformatics.py` 18 项 + `test_screen.py` 读数断言 1 项；
全量 **527 passed / 3 skipped**（84.96 s）。

**文档**：GAPS 两行由「未开始」改为已具备并保留 UMAP 缺口、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 批量对接路线 · 第二十轮（2026-12-02）

§14 要求「批量虚拟筛选」，`docking.batch_screen()` 早就有并发、批量上限和失败隔离，
但**没有任何路线调用它**——只有单测在测。也就是说平台能对接一个分子，却不能对接一批。

**`docking_batch` 路线（新，`v3/docking_batch.py`）**

- 输入是上传的受体 PDB 与配体库：SDF 多维记录（必须自带三维）或每行 `SMILES[,名称]`
  （用 ETKDGv3 + MMFF94 生成三维，每个配体种子 = seed + 序号，方法写进摘要）；
- **平台不猜口袋、不猜链**：`center`/`size` 由研究者给出，多链受体会明确拒绝并列出链；
- 每个配体独立失败隔离；制备阶段被拒（无法解析、二维构象）与对接失败分开计数，
  全部逐条进表，不静默丢弃；
- 输出 `tables/docking_batch.csv`、最优配体的 `docking/best-poses.pdbqt`、
  `summary.json`（无时钟）、报告与 `ycg-handoff/1` 交接（无成功姿势时只交接「失败原因」命题）；
- 引擎由服务端实测：未安装即失败并列出已安装引擎，不换引擎冒充。

**两个真实缺陷（实跑暴露，已修）**

1. `docking.dock()` 的 PDB 路径要求 `settings["chain"]`，批量路线最初没传，三个配体全部
   `KeyError: 'chain'`——任务「完成」但零成功。现在链必须显式给出或受体只有单链。
2. Windows 上 `obabel` 在 PATH 里是 Anaconda shim（底层二进制缺失）。新增
   `ensure_obabel()`：优先用当前环境 `<prefix>/Library/bin/obabel.exe` 并把它放在本进程
   PATH 首位，找不到就明确失败，不用其他工具冒充结构转换。

**实跑证据（HTTP + 真实 Worker + 真实 Vina 1.2.5）**

```
project 84ba3be6…            （上一轮：链修复前，3/3 全失败，如实记录 KeyError）
project fcc24ded…
upload receptor  201  2504 atoms / chains [A] / 534 residues
upload ligands   201  3 molecules, rejected 0, format smiles
approve          201  -> task fcc24ded…
complete         复算通过
MEMBERS 14  含 docking/best-poses.pdbqt、native/best-run.{json,log}、tables/docking_batch.csv
SUMMARY engine=vina 1.2.5 · n_complete=3 · n_failed=0
RANKING luteolin −9.53 < kaempferol −9.124 < quercetin −9.007 kcal/mol
```

**测试**：新增 `test_docking_batch.py` 28 项（SDF/SMILES 解析与二维拒绝、搜索盒与链校验、
失败隔离、上限截断、无引擎时不换引擎、无成功姿势时的交接、路由注册）+ 前端
`BatchDockSettings`/`BatchDockResults`；全量 **508 passed / 3 skipped**（83.71 s）。

**文档**：STATE 路线 10 → 11、GAPS 的「批量虚拟筛选」由「已实现未接入」改为已具备、
FEATURE_MATRIX 新增行、ACCEPTANCE 测试数同步。

## 数据卡与模型卡 · 第十九轮（2026-12-02）

§09 要求「数据卡、模型卡」，而此前 `v3/` 里没有任何 card 产物——只有一个测试断言
「ROC 图的 AUC 要等于模型卡记录的指标」，而模型卡本身并不存在。也就是说模型的可信度
全部散落在报告正文与代码常量里，第三方无法在不读源码的前提下判断一个分数能不能用。

**`v3/cards.py`（新）**

- `dataset_card()`：来源 URL / 抓取时间 / 快照 SHA-256、靶点、终点与 pIC50 定义、
  标签边界、计数（文件行数 / 清洗后 / 训练 / 测试 / 测试阳性）、逐步清洗阶段、骨架划分、
  许可与局限；
- `model_card()`：模型 SHA-256、路线、阈值、**有序**特征列表与来源、超参数、训练数据卡
  摘要（链式绑定）、骨架留出指标、校准状态、适用域（含训练区间）、外部核验、适用 / 不适用 / 局限；
- 硬性拒绝：未登记靶点（`CHEMBL9999` 之类）不能发卡——EGFR 模型不得被贴成别的靶点；
  `calibration.state=calibrated` 必须同时给 `method` 与 `evidence`；`not_estimable` 必须给理由；
  局限列表为空直接报错（卡片的意义就是声明边界）；
- `external_validation` 缺省为 `not_run_in_this_archive` 并附「不要把本次骨架留出 AUC 当作
  外部预测性能」——沉默绝不读作通过；
- 字节确定性：键排序、固定分隔符、无时钟，`digest()` 与归档字节一致。

**接线**：`science.attach_training_cards()` 同时服务 `egfr_rf` 与 `screen`，写
`cards/{dataset,model}-card.json` 与 `model-card.md`，并把两个摘要写进 `summary.json`。

**实跑证据**

- `egfr_rf`：HTTP + 真实 Worker，`complete`、`复算通过`；归档新增 3 张卡；
  模型卡记录 ROC-AUC 0.8768、平均精确率 0.9673、平衡准确率 0.5500、训练 1328 / 测试 278（阳性 228）；
- `screen`：同一入口，`complete`、`复算通过`；归档 26 成员含 3 张卡，`model_id` 与
  `summary.json` 一致，数据卡摘要与 `egfr_rf` 相同；
- 测试：新增 `test_cards.py` 24 项 + `test_screen.py` 路线链路断言 1 项；全量
  **478 passed / 3 skipped**（84.91 s）。

**文档据实修正**：GAPS 里 GSEA、效应量、撤稿提示、Ensembl/ChEMBL 格式校验四处标着
「未开始」，实际已在 `omics.py` / `wetlab.py` / `rag.py` / `entities.py` 实现；ACCEPTANCE
与 STATE 的测试数（348 / 442）同步到实测 478。

## 论文级导出与 MD 时间序列 · 第十八轮（2026-12-02）

§18 要求 Word/Excel 导出与 RMSD/RMSF/Rg 等曲线，而 MD 此前**只有终态标量**——一条
轨迹只报最后一帧，看不出漂移，而漂移正是读者要找的东西。

**MD 逐帧观测量（`v3/md.py`）**

- 运行改为分块推进，每块结束后采样：`tables/frames.csv` 给 `time_ps`、骨架 RMSD、
  回转半径、势能；`tables/rmsf.csv` 给逐残基 RMSF（实测 crambin 46 个 Cα，首值
  `A:1:THR 0.002071 nm`）；
- RMSF 在两帧以下返回空：单帧的 RMSF 恒为 0，看起来像"极其刚性"，那是假象；
- 面积上界**不进入时间序列**：它只取决于原子组成，画成曲线是一条直线，会误导。

**曲线（`v3/figures_md.py`）**：`md-trajectory`（三联：RMSD / Rg / 势能）与 `md-rmsf`
各出 SVG/PDF/TIFF/PNG。图为 captures，不参与逐位复算。

**Word / Excel（`v3/exports.py`）**

- 每个归档附加 `report.docx`（摘要键值表 + 报告正文 + 结果表）与 `tables.xlsx`
  （每表一页，冻结首行；无表路线回落为摘要页）；
- 缺库时写 `export-unavailable.txt` 说明缺哪个库与安装命令——静默没有 Word 文件比
  说明原因更糟；
- 表格超 200 行/30 列会截断并在文件中写明"完整数据见同名 CSV"，避免撑破归档限额；
- 同输入字节稳定（无时间戳/随机 id），测试用 python-docx / openpyxl 重新打开验证，
  不是只看"字节非空"。

**复算策略随之调整（据实）**：`tables/frames.csv` 与 `tables/rmsf.csv` 在 MD 的复算
策略里声明为不比较——它们的数值坐在与终态相同的建模噪声上，小涨落的相对偏差会超过任何
有用容差（实测 10 ps 时 RMSF 偏差 31%）。终态观测量表仍按 rel_tol 0.25 比较。

**新增依赖**：`python-docx`、`openpyxl`（conda-forge 实装），已写入 requirements 与
THIRD_PARTY_NOTICES。

**未做**：Venn 图。归档里只有交集表，没有交集两侧的集合级表；画出来会是估计。需要在
交集路线补 `tables/target_sets.csv` 后再画——已记入 GAPS，不假装完成。

**测试**：新增 `test_exports.py` 12 项；全量 **442 passed / 3 skipped**。

## 模型层抽象 · 第十七轮（2026-12-02）

§11 要求统一的 Provider 接口、工具注册表与成本预算。此前是一段内联的
`requests.post`：单一端点、单一工具、只有 `max_tokens` 一个上限。

**新增 `v3/providers.py`**

- 三家预设（DeepSeek / OpenAI / 本地 llama.cpp）——三者同为 OpenAI chat-completions
  协议，模块里如实写明，不假装三套协议；
- 选择顺序固定且可报出：`YCG_LLM_PROVIDER` → 有密钥的预设（deepseek 优先）→ 本地；
  显式写了不存在的名字是**错误**，不静默回退；
- 每次调用追加一行 `llm-ledger.jsonl`（provider/模型/purpose/prompt/completion/total/
  累计/预算），`YCG_LLM_TOKEN_BUDGET`（默认 200k）用尽即拒绝下一次调用；
- `describe()` 只报"有没有密钥"，密钥不出现在任何返回体里（有测试断言）。

**新增 `v3/toolregistry.py`**

- 注册表 + 权限模型：`read`（只读，可在对话中执行）与 `propose`（产出待审核决定），
  **没有 `execute`**；非只读工具在对话中被请求即拒绝；
- schema 由注册表生成，模型看到的工具列表与执行时的白名单同源；
- 已注册两个：`describe_routes`（返回真实路线，让模型不必猜）与 `propose_plan`。

**`planner.propose` 重构为有界工具循环**

- 最多 3 轮：模型可以先用只读工具，再出计划；超过轮次直接失败，不无限重试；
- 只读工具的结果以 `tool` 消息回灌，测试断言第二轮请求里确实带上了它；
- 返回值新增 `provider`、`ledger`、`rounds`、`read_tool_calls`，便于归档与审计。

**新增 `GET /api/model`**：当前 provider、工具及其权限、单次上限、预算余额与已花费。

**测试**：新增 `test_llm_layer.py` 20 项；全量 **430 passed / 3 skipped**。

**未复测**：本会话没有 API 密钥，无法重跑真实联网工具调用（P0-09）。离线路径已覆盖，
真实调用需在有密钥的环境复验，这一点记在台账里，不当作已通过。

## 对接引擎与 PLIP 接线 · 第十六轮（2026-12-02）

差距台账里 Smina 与 PLIP 是「已实现、无路线调用」。本轮把它们接进 `redock`，并借这次
真实运行发现两件必须记录的事实。

**接线**

- `redock` 新增 `engine`（`vina` / `smina`）与 `plip` 两个选项，`Options` 严格校验，
  `store` 只放行这两个键；
- 引擎由 `docking.available_engines()` 实际探测：未安装则任务失败并列出已安装引擎，
  **不换引擎冒充**；smina 走 `docking.dock`，vina 保留原有 `vina_worker` 路径不动；
- `plip=true` 用共晶配体作对照跑 PLIP；缺失时记录原因与回退，不伪造相互作用表；
- 前端增加引擎下拉与 PLIP 复选，参数随审核请求下发。

**真实运行（实测）**

```
engines installed: ['vina']
status: complete | 复算通过
engine: vina | version: AutoDock Vina v1.2.5
poses: 9 | best rmsd: 0.7403 Å
PLIP: 未获得（服务器未安装 PLIP，未做相互作用分析）；姿势与分数仍然可用
```

**两个必须记录的事实**

1. **本机 `obabel` 原本是坏的**：PATH 上的 `obabel.exe` 是 anaconda base 的 shim，目标
   二进制缺失（WinError 2），重对接必然失败。已在 `ycg-v3` 环境实装 conda-forge
   Open Babel 3.1.0（`%CONDA_PREFIX%\Libraryin`），并验证可转换。
2. **受体制备不逐位复现**：同一 5AUW 输入两次制备的 `receptor.pdbqt` SHA-256 不同，
   1166 行差异**全在加氢坐标**；配体制备、姿势与分数逐位一致。因此 `archive` 为 redock
   声明：仅 `docking/receptor.pdbqt` 不参与逐位比较（理由写入归档），其余成员仍按
   `byte-identical` 复算。同时记录：最优 RMSD 随 Open Babel 版本变化
   （3.1.0 实测 0.7403 Å；旧环境 3.2.1 记录 0.7389 Å），跨版本比较须说明制备差异。

**顺带修掉的导入缺陷**：`redocking.py` 在导入期依赖 `lab`（靠先导入 `science` 才在
`sys.path` 上），任何直接导入都会 `ModuleNotFoundError`。已改为在用到处导入，并把手
文件上限改为本地常量。

**测试**：新增 `test_redock_engine.py` 5 项（未知引擎、缺引擎不替代、快照不一致、
选项白名单、引擎白名单）；全量 **410 passed / 3 skipped**。

## 实体标识与结构警报 · 第十五轮（2026-12-02）

差距台账里 §10 的统一实体标识与 §09 的 PAINS/Brenk 是两项空白。它们都不需要新的外部
依赖（RDKit 自带 InChIKey 与两个滤器），因此一起做实，并且都接到路线上，不做成只能被
自己测试调用的模块。

**新增 `v3/entities.py`（§10）**

- 四类记录：化合物（canonical/isomeric SMILES、InChIKey、PubChem CID、ChEMBL 分子）、
  靶点（基因符号、UniProt、ChEMBL 靶点、Entrez、Ensembl、物种、靶点类型）、
  结构（PDB、链、来源、分辨率、配体、口袋）、疾病（DOID/EFO/MONDO）；
- 格式在边界校验：InChIKey 正则、UniProt（含 isoform）、Ensembl、DOID/EFO/MONDO、PDB；
  分辨率 ≤0 直接拒绝，>3.5 Å 记 `quality`；
- 跨库交叉核对：给的 InChIKey 会用 RDKit 从 SMILES 重算。连接性不同 → `conflict`；
  连接性相同而立体化学不同 → `stereo`。这正是「只比字符串」会漏掉的那类错误；
- 多候选不拍平：两个 UniProt 记 `ambiguous` 并列出全部，不当成「第一个」；
- `same_entity` 只按标识判定；只有名称时返回 `None`，绝不返回 `True`；
- 接线：`target`/`herb_disease` 路线把身份写入 `reference.json` 与 `summary.json`，
  有问题时报告追加「标识核对提示」。实跑归档可见 EGFR / P00533 / CHEMBL203 / 1956
  与槲皮素 `REFJWTPEDVJJIY-UHFFFAOYSA-N`（connectivity `REFJWTPEDVJJIY`）。

**新增 `v3/alerts.py`（§09）**

- RDKit 内置 PAINS（480 条）与 BRENK（105 条），离线可复现；
- 三个明确的不做：**不把命中当结论**（文本里写明是复核理由）、**不把解析失败当干净**
  （`parsed=false`、`alert_count=null`、`clean=null`）、**不静默过滤**（只标注）；
- 接线：`screen` 路线逐候选加 `alerts` 与 `alert_count`，summary 记 `structural_alerts`
  （含 `scanned/flagged/clean/unparsed/hits_per_catalog` 与口径说明），报告写出命中数；
  前端候选表增加「结构警报」列。实跑 800 候选：739 命中、61 干净、0 无法解析
  （BRENK 996 次、PAINS 50 次）。

**测试**：新增 `test_entities.py` 31 项、`test_alerts.py` 8 项、`test_identity_route.py`
1 项（路线级，防接线回退）；全量 **405 passed / 3 skipped**（83.92 s）。

## 数据访问层 · 第十四轮（2026-12-02）

原指令 §10 要求数据库服务具备超时、限流、重试、缓存、版本记录与来源记录。此前只有
内联在 `science.fetch_source` 里的超时与重试，其余四处没有，且每条路线各自决定取数
行为。本轮把这些策略收到一处，并建立差距台账。

**新增 `v3/dataservices.py`**

- **内容寻址缓存**：响应按 `url + 排序后的参数` 的 SHA-256 落盘，工作区内的
  `http-cache/` 保存原始字节与元数据；复跑与离线复算读到的是**当初用过的那份字节**，
  不是「现在再取一次、可能已经变了」的响应；
- **按主机限流**：每个来源声明最小请求间隔（批量导出 2 s、标识查询 0.5 s），
  避免四十个标识变成一秒四十个请求；
- **有界重试**：超时、连接错误、429 与 5xx 退避重试；**404 之类的永久错误原样抛出**，
  不重试也不用新异常掩盖原因（既有契约测试仍通过）；
- **来源与版本记录**：每份文档带 `url`、`method`、`params`、`retrieved_utc`、
  `sha256`、`bytes`、`source`、`attempts`、`elapsed_s`、`cache`，以及 ETag /
  Last-Modified 归一化后的 `version`；
- **离线语义**：`YCG_OFFLINE=1` 或显式离线时只读缓存，缺缓存即报错并指出缺哪个 URL，
  不联网补取、不用替代数据继续；
- `YCG_HTTP_CACHE=0` 可关闭缓存；`YCG_HTTP_TIMEOUT` / `YCG_HTTP_RETRIES` 仍照旧生效。

`science.fetch_source` 保留为路线调用的接缝，内部委托该服务，返回的 `(raw, meta)`
契约不变——因此八条路线全部获得缓存与限流，无需逐条改动。

**差距台账**：新增 [GAPS.md](GAPS.md)，按原指令章节列出未实现项与核实方式（GNN、
PAINS/Brenk、SHAP、药效团/UMAP/Butina/MCS、LSTM、KNIME、模型卡、统一实体标识、
EFO/MONDO/Ensembl、provider 抽象、8 个角色、语义检索、GSEA、前端中心化、
Word/Excel、Venn/GSEA/RMSF 曲线）。其中 Smina / 批量对接 / PLIP 更正为
**已实现并有测试、但没有任何路线调用**，而不是「未实现」。

**测试**：新增 `test_dataservices.py` 17 项（缓存命中不联网、跨客户端复用、
参数进键、二进制往返、TTL 过期、离线缺缓存拒绝、瞬时错误退避重试、永久错误不重试、
429 重试、限流间隔、异主机不延迟、元数据字段齐全、来源映射、`fetch_source` 接线）；
全量 **365 passed / 3 skipped**（70.67 s）。

## 分子动力学路线 · 第十三轮（2026-12-02）

第 04 节主线的第 12 步（分子动力学及结合自由能估算）此前只有文档与旧模块，V3 主线没有
可执行的路线；上传驱动的两条路线（omics / md）虽然单元测试通过，却**无法从工作站运行**。
本轮把这两件事一起做实，并修掉过程中暴露的三个真实缺陷。

**新增：`md` 路线**（`v3/md.py`、`v3/md_route.py`）

- 上传受体 PDB 与配体 SDF（`POST /api/projects/{key}/md-files`），上传时即解析校验，
  不可用的结构在排队前被 422 拒绝；
- OpenMM 8.6.1 加氢、溶剂化、能量最小化、生产模拟（PME + HBonds + Langevin 中间积分器），
  记录力场、水模型、非键方法、约束、摩擦、步长、温度、种子、计算平台与引擎版本；
- 观测量：骨架 RMSD、回转半径、**表面可及面积上界**（孤立球加和，字段名与报告都写明
  不是 Shrake-Rupley SASA）、势能；真实 DCD 轨迹连同 SHA-256 入包；
- 湿实验交接口径不变：命题带否证条件，`signed_by_platform` 恒 false。

**修复的三个真实缺陷**

| 缺陷 | 表现 | 处理 |
|---|---|---|
| Worker 从不装载上传文件 | omics/md 从界面提交必然 `failed`，报文「需要上传 expression.csv」 | `worker.py` 在对应路线装载项目库中的上传件；新增经 API 的回归用例 |
| 配体体系被静默丢弃 | `build_system` 在配体分支建好体系后又用溶剂化前的拓扑重建一次 | 只在溶剂化后建一次体系 |
| 外部 `obabel` 依赖脆弱 | PATH 上的 shim 指向缺失目标，转换以 WinError 2 失败 | 改为进程内 RDKit 转换，并记录 RDKit 版本 |

**科学标注修正**

- 参数 `ns` 实际以 ps 计，报告却写「ps」——改名为 `ps`，避免单位错标；
- 表面可及面积是孤立球加和上界，原字段名 `sasa_nm2` 会被读成真实 SASA——改名
  `sasa_upper_bound_nm2`，报告与方法说明同步；
- MM-GBSA 估算极性项未计算，原实现把面积标成 kJ/mol 且帧数由调用方声明——改为按实际
  传入帧计数、面积乘已声明的表面张力系数、极性项与总数保持为空；
- 报告与限制里保留：短时轨迹不证明复合物稳定，也不给结合自由能。

**复现类别声明**

加氢内置最小化在 OpenMM 8.6.1 上不逐位复现（同参复跑坐标差约 3e-4 Å，实测粒子数
7665 / 7668）。路线因此声明 `environment-dependent`：归档复算只比较观测量表
（`rel_tol=0.25`），实测偏差逐次写入结果，`trajectory.dcd` 等成员标注为未复算。容差与
理由都写在路线里，读者能看到数字和它的来源。

**测试**：V3 **348 passed / 3 skipped**（本轮 67.22 s）；新增 `test_md.py` 28 项、
`test_md_route.py` 9 项、`test_upload_routes.py` 4 项。此前那个「自己抛错再自己断言」
的假 MM-GBSA 测试被替换为真正让模块拒绝空拓扑的用例。

## 竞争假设轮 · 第十二轮（2026-12-02）

第 04 节主线的第 3 步（科学假设构建）此前只能产出「一条命题 + 一个否证条件」，
现在计划可以声明**互相竞争的假设**以及**所选路线如何区分它们**。

**计划模式扩展**（`v3/planner.py`）

- 新增 `Hypothesis`：`statement` + `supporting` / `contradicting`（**证据文件名**，
  不是结论）+ `status`（`supported` / `contradicted` / `insufficient_evidence`）；
- `Plan` 增加 `hypotheses`（最多 4 条）与 `discrimination`（本路线如何区分这些假设）；
- 额外字段仍被 `extra="forbid"` 拒绝，模型不能夹带置信度之类的自造字段。

**门禁**（`route_issue`）

| 情况 | 结果 |
|---|---|
| 只列一条假设，未写区分方式 | **拒绝**（409） |
| 列多条假设，未写区分方式 | **拒绝** |
| 假设既无支持也无反对证据 | **拒绝**，要求补充或标 `insufficient_evidence` |
| 只有反证、无正证 | 允许——反证也是证据 |

原有的「甘草 + 糖尿病」冲突检查不受影响，测试对此做了断言。

**界面**：审核面板列出竞争假设及其状态、支持/反对证据文件，并新增「本路线如何区分
这些假设」输入框。

**测试**：`v3/tests/test_hypotheses.py` 14 项，全套 **201 passed**。

**边界**：计划阶段声明的是「打算用什么证据区分」，**不是**已证实的支持关系——
支持与反对要等路线跑完才有实际证据。

## 对接引擎统一轮 · 第十六轮（2026-12-02）

**新增 `v3/docking.py`**：Vina 与 Smina 的统一接口、批量虚拟筛选、PLIP 相互作用。

**引擎不混为一谈**：`ENGINES` 同时声明两个引擎，各自记录二进制路径、版本与说明——
Smina 的分数与 Vina **不同尺度**，跨引擎分数不可互比。`require_engine()` 在缺引擎时
明确报「未安装」，并写明**平台不会用另一个引擎替代，也不会用模拟分数代替**。

**批量虚拟筛选**：`batch_screen()` 带并发上限（2，同一受体多个配体）；**单个配体失败
不中断整批**——失败条目带原因列出，并统计成功/失败数，汇总里写明「未被静默丢弃」；
排名按最优分。

**PLIP**：缺失或执行失败时返回 `available=False`，写明「姿势与分数仍然可用；相互作用表
缺失且不伪造」。**不做静默降级**——一张看起来有相互作用而其实没有的图比没有图更糟。

**测试**：`v3/tests/test_docking.py` 16 项，全套 **307 passed, 2 skipped**。

**未验证的部分（必须说清）**：本机只有 obabel 3.2.1，**没有 vina / smina / plib 可执行
文件**，因此两项真实搜索用例被跳过——**这条代码路径未经真实引擎验证**。需要在装有
Vina 1.2.5 与 Smina 的机器或容器上补跑，并把结果记入 `v3/evidence/`。批量筛选尚未
接入前端，也未定义归档包格式。

## 组学轮 · 第十五轮（2026-12-02）

第 04 节主线的第 7 步（生物信息学及组学证据分析）此前整段缺失，现补上第一条真实通路。

**新增第 9 条路线 `omics`**（`v3/omics.py` + `v3/omics_route.py`）

上传两个文件——**表达矩阵**（CSV/TSV，首列为特征名）与**样本分组表**
（`sample,group[,batch]`）——然后：

1. **判定数据类型**：计数（非负整数）还是对数尺度；
2. **QC 只报告不删除**：缺失比例、因完整度不足未纳入的特征数、因方差过低未纳入的
   特征数、样本离群（robust MAD）、样本量不足的组；
3. **按类型归一化**：计数 → CPM + log2；对数 → 按基因中位数中心化；
4. **PCA**：报告前两个主成分的解释方差；
5. **差异表达**：两组 Welch t（不等方差）+ BH 校正，|log2FC| ≥ 1 判显著；
6. **火山图与热图**：各出 SVG/PDF/TIFF/PNG，入 captures；
7. **与靶点集合交叉**：报告重叠基因，并写明「交叉只说明基因出现在靶点集合中，
   不说明该基因是靶点」。

**最重要的一条**：**计数矩阵被明确拒绝**。差异表达在计数尺度上需要负二项模型，
本平台未提供该模型，因此拒绝并说明原因——而不是给一个在计数尺度上没有意义的
t 检验 p 值。

**诚实边界**

- **不下载 GEO / Expression Atlas**，矩阵由研究者上传，平台记录其摘要；
- **批次与协变量记录但未建模**：限制里明确写「未校正的批次结构可能抬高假阳性」，
  审核项里要求「若组别与批次混杂，差异表达结论不成立」；
- **只支持两组比较**；
- 无 GSEA。

**接口**：`POST /api/projects/{key}/omics-files` 接收两类文件（上传时即校验，
不可用的矩阵当场拒）；文件按内容寻址存储；Worker 装入后运行；交接证据等级为
`omics`。

**测试**：`test_omics.py` 29 项 + `test_omics_route.py` 19 项，全套 **291 passed**。

## 湿实验设计要素轮 · 第十四轮（2026-12-02）

建议测定此前只说「测什么」，实验室拿到后仍要自己补齐对照、统计与样本量。现在交接
里的每一类测定都必须带上完整的设计形状。

**新增 `v3/design.py`**：5 类测定的共享设计模板（细胞活性 / 体外酶活性 / 靶点表达
定量 / 蛋白定量 ELISA / 亲和力测定 / 文献人工筛选）。

每个建议测定现在必须含五类要素：

| 要素 | 内容 |
|---|---|
| `controls` | 阳性对照、阴性对照、基线/上样对照——**对照的类别，不是对照的具体做法** |
| `statistics` | 主要读出、次要读出、计划检验（含 BH 校正）、效应量 |
| `sample_size_basis` | 样本量由**效应量与检验效能**共同决定；重复单位是生物学重复而非技术重复；**平台不代填具体 n** |
| `reagents` | 该测定类别所需的试剂与设备类别 |
| `ethics` | 安全与伦理须清理的事项（样本来源、审批编号、去标识化、出版方许可） |

**门禁**：`build()` 与 `validate()` 都拒绝缺 `controls` / `statistics` /
`sample_size_basis` 的建议测定，错误信息点名缺哪一项。一个只写了「测什么」的测定
不是实验室能执行的东西。

**仍然不写方案**：平台依旧不给剂量、浓度、时长、绝对样本量，也不给随机分组方案。
测试逐类别扫描模板全文，确认不含 mg/kg、μmol、n=6、给药剂量、随机分组等要素。

**测试**：`v3/tests/test_design.py` 12 项，全套 **243 passed**。

## 湿实验数据扩展轮 · 第十三轮（2026-12-02）

实验回流此前只支持一种形状：两条件、配对样本、每样本一个测量。真实湿实验数据
的形状要多得多，现在补上常见的那几种。

**新增 `v3/wetlab.py`（长表分析）**

| 能力 | 实现 |
|---|---|
| 多组 | 两两比较：Welch t（不等方差）+ Mann-Whitney U（非参） |
| 剂量响应 | 4PL 拟合（scipy `curve_fit`），输出 EC50 / 上平台 / 下平台 / Hill / R² |
| 效应量 | **Hedges' g**（含小样本偏差校正 J = 1−3/(4df−1)）+ bootstrap 差值区间 |
| 多重检验 | Benjamini-Hochberg，跨全部比较校正，输出 q 值 |
| 异常值 | 按 robust MAD 规则**只标记不删除**；同时给出「剔除被标记行」的同口径结果 |

**输入**是长表：`sample_id,condition,dose,value,unit,replicate,batch`。`dose` 留空
表示该条件不含剂量序列（这是合法行）；其余字段必须齐全。

**三条不可越过的线**（都写进了代码与测试）

1. **异常值只标记不删除**：`outliers_removed` 恒为 0；被标记的行号与值列在
   `outliers_flagged` 里，剔除后的结果另列，研究者自己决定是否剔除；
2. **不伪造重复**：重复数就是文件里的行数；
3. **不换算单位**：文件声明一个单位，每行必须一致。

**接口**：`feedback` 端点新增 `layout="long_csv"` 与 `assay` 端点类型（细胞活性 /
酶活性 / qPCR / Western Blot 定量 / ELISA / 蛋白-配体结合 / 其他）；前端新增长表
模式表单与结果面板（各组比较、剂量曲线、被标记行）。

**测试**：`v3/tests/test_wetlab.py` 30 项。关键项用**已知真值合成数据**回测：
4PL 从真值生成再拟合回真值（EC50/top/bottom/hill 误差 <1%）、Hedges' g 对已知数据
核对、BH 单调性核对、异常值不删除。全套 **231 passed**。

**边界**：仍**没有真实实验数据**，只有公开数据与合成数据做方法核验；4PL 假定单调
无异常点；嵌套重复测量暂按样本均值处理，不做混合效应模型。

## 文献检索轮 · 第十一轮（2026-12-02）

第 04 节主线的第 2 步（文献检索与研究空白分析）此前整段缺失，现补上第一条真实通路。

**新增 `v3/rag.py` + `v3/literature.py`，新增第 8 条路线 `literature`**

- 检索 Europe PMC REST（免 key），**原始响应字节入包**并记 SHA-256；
- 逐条归一化为引用：PMID / DOI / 标题 / 作者 / 期刊 / 年份 / 摘要可得性 /
  开放获取 / 声明类型 / 证据等级；
- **校验规则是「全部」不是「任一」**：一条引用声称的每一个标识都必须出现在本次
  响应里——真 DOI 不能为假 PMID 背书。这条规则最初写成「任一匹配」，测试当场
  抓到并改掉了；
- 声明类型按记录自身的 `pubTypeList` 判定（reported / review / method /
  retracted），不从摘要措辞猜测作者意图；
- 撤稿与更正记录被**标出而不是丢弃**。

**边界写进了产物**

- 报告与交接都写明**只取得题录与摘要、未获取全文，不得表述为已读全文**；
- 报告明确写**本结果不判断研究空白**——空白与否是研究者的领域判断，平台只提供
  可核查的检索集合；
- 交接的证据等级为 `literature`，与数据库关联、模型预测、结构计算分开。

**实测**：本机对 Europe PMC 实跑 `EGFR inhibitor gefitinib resistance NSCLC`
返回 5 条，全部带 PMID（claimed 2 / review 3），原始响应
SHA-256 `c6939aab93c1d218f33d810fd30496f1681ea5c6fa757f496f5add038f15d333`，
端点实测 21 s。

**测试**：`test_rag.py` 21 项 + `test_literature.py` 14 项，全套 **187 passed**。

**未做**：无向量检索、无分段重排、无全文 PDF 解析（归 R-07）；`suggested`
（作者提出的推测）无法从元数据可靠判定，因此**不自动标注**——宁可缺标签也不错标。

## 模型诊断图表轮 · 第十轮（2026-12-02）

补齐「这个模型到底能不能用」的四张图，并把负结果画出来。

**新增 `v3/figures_model.py`**

- **ROC**：骨架留出集 + 外部 pooled initial + **外部阴性压力组**三条曲线；压力组
  必须出现——它是模型是否可用于筛选的关键证据。
- **PR**：同上三条曲线，点线为各类阳性率基线。
- **混淆矩阵**：阈值 0.5 下三个队列的 2×2 矩阵，格内写计数。
- **校准**：预测概率 vs 实际频率的可靠性图，每个箱标样本数。

**数据来源纪律**：四张图只读已归档的表（`tables/model_membership.csv` 与
`tables/external_predictions.csv`），ROC/PR/AUC 在模块内现算，**不调用 sklearn**。
好处是图与 `summary.json` 的一致性可以被测试钉死，而不是靠人眼比对；代价是
每次渲染要重算一次曲线（本数据规模下可忽略）。

**已验证的一致性**

- 图上 ROC-AUC 与模型卡 `roc_auc` 逐位相同：0.8767543859649123；
- 阴性压力组 AUC 0.7228195937873357，与归档 `summary.json` 一致；
- 压力组混淆矩阵读出 tn=0、fp=31、**特异度 0.0000**——负结果未被美化。

**测试**：`v3/tests/test_figures_model.py` 新增 12 项（AUC 对齐 sklearn、单类时
ROC 未定义、PR/AP 形状、压力组特异度必须为 0、AUC 对齐归档值、图与模型卡 AUC
一致、四类图各出 4 格式、同输入字节相同、无模型表不产图），全套 **152 passed**。

**未做**：无 bootstrap 置信带（外部测定样本量太小，带子比点更不可靠）；校准图只画
pooled 外部样本；不做分测定子集的 ROC。

## 证据等级轮 · 第九轮（2026-12-02）

把「这句话由什么证据支撑」写进交接文件本身，而不是留给读者猜。

**问题**：此前每条命题只有 `falsifier` 和 `supported_by`，没有证据等级。数据库关联、
机器学习预测和结构计算可以互相印证，但**不能相加成一个「结论成立」**——缺少等级
标注时，读者容易把不同性质的证据当成同一种东西。

**实现**（`v3/handoff.py`）

- 新增 9 级枚举 `literature / database / omics / ml_prediction / structure /
  biochem / cell / animal / clinical`，附中文标签；`EXPERIMENTAL_LEVELS` 标出哪些
  等级来自真实测量。
- `proposition(..., levels=[...])`：未声明等级时 `build()` 直接拒绝交接（命题无等级
  正是这套契约要防的事）；未知等级、非列表、空列表均被拒；接受单个字符串，去重。
- 交接文档新增 `evidence_levels` 汇总：`levels_present`、`labels`、
  `has_experimental_evidence`、`computational_only`，并写明「本交接的证据全部来自
  计算与数据库关联，尚未包含任何实验测量」。
- `attach_levels()`：报告末尾追加「证据等级：…」一行，与交接同源，读者只看
  `report.md` 也能知道结论停在计算层。
- 七条路线各自声明等级：`network`/`target` = database；`egfr_rf` = ml_prediction；
  `egfr_external` = ml_prediction + biochem；`screen` = ml_prediction + database；
  `redock` = structure。

**兼容性**：归档读取器不校验 handoff schema，因此旧科研包仍可字节级复算；新交接
才会被 `validate()` 拒绝。

**测试**：`v3/tests/test_handoff.py` 新增 11 项（无等级被拒、非法等级、字符串等级、
去重、汇总内容、实验等级标记、validate 三条拒绝路径、旧包复算），全套 **140 passed**。

**未做**：等级是声明不是自动推断——平台不能凭证据内容自行判级，仍需研究者审核；
`literature` 与 `omics` 两级目前无路线产生，待 R-06/R-11。

## 收口后第一批 · 第八轮（2026-12-02）

主线只剩 V3.0 后的第一轮修补：把刚做完的 `screen` 路线真正接到界面上，并修掉 CI
里两处因收口而失效的断言。

**`screen` 路线接入前端**（R-01）

- 路线下拉补 `EGFR · 候选分子批量筛选`；示例问题补第 6 条「用仓库内真实 ChEMBL
  候选库批量筛选 EGFR 候选分子，并按骨架配额排序」。
- 新增 `ScreenSettings`：最大筛选数（100–10000）、候选清单条数（10–200）、
  仅保留 Lipinski 通过、排序方式（分数 / 骨架配额），选项随 approve 提交。
- 结果页显示筛选漏斗、候选清单前 20 条与多样性摘要（唯一骨架数、单骨架最大占比）。
- `/api/projects/{key}/tasks/{task}/result` 新增 `screen` 预览表（flow / shortlist /
  predictions）。

**测试**（`v3/tests/test_hardening.py` 新增 5 项，共 129 passed）

- `screen` 在 `/api/routes` 中可见且有输入说明；
- `screen` 接受自己的选项并返回 201；
- 越界参数被拒（API 层 422、store 层 ValueError）且**不入队**；
- 混入其它路线的选项被拒；
- **前端路线清单不得落后于后端**：解析 `main.tsx` 的 `names` 映射，与
  `science.ROUTES` 对比，缺项即失败。

**CI 修正**

- 依赖审计断言 `len(direct) == 12` 在加入 `matplotlib` 后失效，改为 13；
- 审计脚本把 `requirements.txt` 的注释行也算成依赖，改为跳过 `#` 开头行。

## 公平骨架排序轮 · 第七轮（2026-12-02）

把 `screen` 的候选清单从「按分数截断」推进到「按骨架公平分配名额」。

**问题**：分数排序下，同系列类似物常同分，K 个名额可能被单一化学型占满；
上一版的骨架轮转（等权 round-robin）则反过来让 1 个分子的骨架与 200 个分子的
系列各占 1 个名额，大系列被饿死，也没有量化多样性代价。

**实现**（`v3/screen.py`）

- 新增 `_scaffold_quotas(sizes, top_k, exponent=0.5, priority=None)`：
  先给每个骨架 1 个保底名额，剩余名额按 `n ** 0.5` 加权做最大余数分配；
  组容量不足的名额回流；名额不足以覆盖全部骨架时按最优分数选骨架。
- `select_shortlist(..., diag=...)` 在 `ranking="scaffold"` 下按配额轮转、
  组内按 `(-score, smiles)` 降序；`diag` 输出配额与骨架统计（不改返回表）。
- `summary.json` 的 `shortlist_diversity` 增加 `scaffold_coverage`、
  `max_single_scaffold_share`、`scaffolds_available_in_pool`、
  `mean_score`、`mean_score_if_pure_score_ranking`、`score_cost`、`quota_exponent`；
  `report.md` 在 scaffold 模式下写明配额规则、平均分变化与单骨架占比。
- 兼容性：`ranking` 默认仍为 `score`，既有归档的字节级复算不受影响。

**测试**：`v3/tests/test_screen.py` 新增 11 项（配额守恒/组容量/预算不足/
确定性/类似物聚集被拆散/组内排序/小池兜底/score 模式 diag），
全套 `python -m pytest v3/tests -q`。

**未做**：配额指数 0.5 与 K 的敏感性扫描；用真实 ChEMBL 库对比
MaxMin 指纹多样性（当前按骨架分组，不做指纹空间球排除）。

## 候选筛选与图表导出轮 · 第六轮（2026-12-02）

补齐「训练 → 筛选 → 对接」主线中唯一缺失的一环，并实现论文级图表导出。

**新增 `screen` 路线**（`v3/screen.py`）

用存档活性数据现场训练骨架留出模型，再对**未参与训练的真实 ChEMBL 分子**打分：

```
候选集 10203 条 → 剔除无效 0、训练重叠 1606（canonical SMILES 与 InChIKey 双判）、
重复 0 → 实际打分 300~400 → 适用域 81.8%~90.3% → Lipinski 通过 274 → 候选清单 20
```

- 排除逻辑同时比对 canonical SMILES 与 InChIKey，训练结构不会泄漏进筛选。
- 适用域沿用与 `egfr_external` 相同的判据：全部描述符在训练范围内且与最近训练分子
  Tanimoto ≥ 0.4。
- **回溯核对**（候选集自带测定值，未用于任何调参）：全体活性比 73.5%，分数最高 100 个
  中 86 个达标（95% CI [0.79, 0.93]），域内 79.8% vs 域外 45.2%。
- 报告明确写出：候选集本身是活性富集集合，**富集幅度不可外推为真实命中率**；
  该冻结模型在独立阴性组特异度为 0，不得用于自动决策。
- 记录候选清单多样性：20 条候选对应 **15 个唯一 Murcko 骨架**——二维描述符无法区分
  位置异构体与同系物，它们会得到完全相同的分数；需要多样性时应按骨架分组后排序。

**新增 `v3/figures.py`（SVG / PDF / TIFF）**

富集气泡图、核心靶点条形图、筛选分数分布、成药性面板。固定尺寸/DPI/调色板，
元数据去除时间戳。图表写入 `captures/` 而非 `outputs/`：随归档保存并参与完整性校验，
但复算不重渲染——渲染器版本差异不应让归档过期。`screen` 与 `network` 两条路线生效。

**依赖**

`v3/requirements.txt` 增加 `matplotlib==3.10.6`（此前 V3 无绘图依赖）。

**修复**

`screen` 报告的字符串拼接曾因三元表达式优先级导致域内/域外比例整段丢失，已修正。

**实测**

- V3 测试 **111 passed**（新增 `test_screen.py` 15 项：边界、去重、域判定、RO5、
  自洽性、交接绑定、图表三格式）。
- 闭环实跑：LLM 自主选择 `screen` 并正确解释为何不是 `egfr_rf`；归档复算 **byte-identical**，
  `added_members_not_in_archive` 为空。

## P0 收口与文档校正轮 · 第五轮（2026-12-02）

**P0-01 收口**

`raw.githubusercontent.com` 偶发 `RemoteDisconnected`，使联网契约测试假失败。
`lab/research.py` 的 `timeout=(6,30)` 受 bootstrap 哈希保护不可改，因此新增
`pharm-lab/tests/_net.py`：仅在联网测试模块内为 `requests` 注入更长超时
（connect 15 s / read 300 s）与 4 次退避重试。离线测试保持严格行为。

实测：

```
test_public_contract（单独）      Ran 2 tests in 287.961s — OK
   Huangqi compounds: 19 | drug genes: 156 | disease genes: 15 | OT release: 26.09
   Online 5AUW + CID 5280343 to Vina: 9 poses
完整套件（PHARM_LIVE_SOURCES=1）  Ran 13 tests in 116.671s — OK
```

一次完整套件运行曾因上游瞬时断连出现 1 error，重跑通过；已在 ACCEPTANCE §三 记录。

**文档校正**

- `v3/STATE.md` 仍停留在「四阶段集成」，根 `README.md` **完全未提及 V3**——评审会误认为
  项目只有 Streamlit 教学平台。两份文档已重写：STATE 反映当前环境、六条路线、
  测试命令与已知限制；README 顶部新增两个应用的对照表与启动方式，并声明
  Legacy 的指标不适用于 V3。
- `v3/ACCEPTANCE.md` 按本轮实测重写为 25 项台账，逐项给出证据与必须随结论说明的限制。

## 容器化验证轮 · 第四轮（2026-12-02）

在 WSL2 中安装 Docker 29.1.3，完成镜像构建、compose 启动与罐内真实科研运行；
完成 P0-21 压测。证据见 `ycg-v3-workspace/docs/ROUND4-VERIFICATION.md`。

**新增**

1. `.dockerignore`：排除 `.git`、`node_modules`、`v3/vendor`、历史模型权重与本地运行数据，
   避免把数百 MB 打进构建上下文。
2. `v3/tests/stress_probe.py`：对运行中工作站的压力/容量探针（非 mock）。

**结果**

- 镜像 `ycg-research-studio:3.0` 构建成功（22/22 步），`v3.bootstrap` 在容器内
  通过 `CORE_HASHES` 校验；容器内 `streamlit` 未被导入，无 UI 依赖成立。
- `docker compose up`：api `healthy`，worker 由 `service_healthy` 触发启动；
  从 Windows 主机经 `127.0.0.1:8000` 可访问 SPA 与 API。
- 罐内提交 `target` 任务 → `complete 复算通过`，归档 64,697 B，含 `handoff` 且证据绑定有效。
- 卷共享验证：api 与 worker 均挂载 `/dev/sdd`，看到同一批 SQLite 与归档文件。
- 压测：32 并发创建全成功（p95 0.844 s）；8 个并发 approve 竞争时恰好 1 个 201、
  7 个 409；385,824 B CSV 被 422 拒绝；运行中任务可取消；读路径 p95 32 ms。

**修复（均为本轮测试自身的错误）**

压测规模不足（4000 行仅 125 KB，未达 256 KiB 上限）导致假失败，改为 12000 行；
并发竞争用例按排序后索引取响应导致错位，改为按状态码筛选。

**环境**

Docker Hub 直连超时，改用 `docker.m.daocloud.io` 镜像加速（返回 401 视为可达）。
WSL 允许 root 直接启动，无需 sudo 密码。

## 真实 LLM 接入轮 · 第三轮（2026-12-02）

接入 DeepSeek Provider，打通 P0-09 / P0-10；加固 P0-21 / P0-22；落盘 P0-23。
证据见 `ycg-v3-workspace/docs/ROUND3-VERIFICATION.md`。

**新增 / 修改**

1. `planner.py`：`max_tokens` 由硬编码 240 改为默认 1600 并可由 `YCG_LLM_MAX_TOKENS` 覆盖。
   推理模型会把思考计入该预算，旧值导致 `finish_reason=length`、`tool_calls` 缺失，
   却被报成 `KeyError`（看起来像「不支持工具调用」）。现区分预算耗尽 / 未返回工具调用 /
   工具名越界三类失败并给出可操作诊断。
2. `science.py`：数据源超时与重试可配置（默认 read=180 s / 4 次），用 `_TimeoutProxy`
   只覆盖 timeout、不改 Pharm-Lab 字节；永久性 HTTP 错误不重试且原样抛出。
3. `archive.py`：缺失/畸形成员统一为 `ValueError`（原为 `KeyError`/`JSONDecodeError`，
   会使 API 变成未处理的 500）；复算只比较归档**声明的**成员，当前代码多产出的成员
   报告为 `added_members_not_in_archive`，避免新增交接后所有历史科研包过期失效。
4. `tests/test_hardening.py`：新增 24 项加固测试（主机允许列表、本地变异门禁、
   输入边界、路径探针、并发提交、归档完整性、提供方故障）。
5. `v3/Dockerfile`：`hadolint` 零告警（根目录旧 Dockerfile 仍有 2 条）。
6. `docs/LICENSING.md`：授权、来源、第三方许可、原创性与 AI 辅助声明。

**实测**

- `deepseek-flash` / `deepseek-v4-pro` 均返回合法 `propose_plan` 工具调用。
- 完整闭环：自然语言 → LLM 计划（1374 tokens，reasoning 683）→ 人工审核 →
  TEMSP/UniProt/Hetionet/STRING/Enrichr 真实计算 → 复算通过（归档 1.9 MB）。
- 门禁：人为指定跳过交集的计划在 approve 时返回 **409**；遗漏 STRING/富集亦被提示。
- V3 测试 **96 passed**；Legacy 75 passed, 1 skipped；Pharm 13 OK (skipped=2)。

**未完成**

Docker 运行时仍未验证（WSL 内 `sudo` 需交互密码，`newuidmap` 缺失使 rootless 不可用）；
压力/容量测试未做；无多租户鉴权。

## Windows 本机复核轮 · 第二轮（2026-12-01）

关闭 P0-01 / P0-08 / P0-12 / P0-18，补齐 V3 部署工件。证据见
`ycg-v3-workspace/docs/ROUND2-VERIFICATION.md`。

**新增**

1. `v3/Dockerfile`：V3 运行时镜像（node 构建前端 → python 3.12 运行时），
   构建期执行 `v3.bootstrap` 并保留哈希校验，非 root，含 HEALTHCHECK。
   根目录 `Dockerfile` 仍服务 Legacy Streamlit，两者用途不同。
2. `docker-compose.yml`：`api` + `worker` 共享单一数据卷（SQLite 与归档必须同卷）。
   容器内绑定 `0.0.0.0` 仅为端口映射，`TrustedHostMiddleware` 允许列表未放宽。

**修复（含上一轮的错误更正）**

3. `science.py` 新增 `trained_handoff`，为 `egfr_rf` 补齐湿实验交接。
   上一轮声明「6/6 路线已接入」有误，实际为 5/6：该路线输出由 `science.py`
   内部独立分支生成，未经 `target_handoff`。现 6/6 均已逐路线实跑验证。
   `egfr_rf` 交接显式写出类别不平衡：平衡准确率 0.5500，50 个阴性中仅 5 个被正确判定。

**实测**

- Pharm-Lab：离线 `Ran 13 tests OK (skipped=4)`；置 Vina 与 Open Babel 于 PATH 后
  `OK (skipped=2)`，转通过者含 `test_real_executable_and_reproducible_archive`。
- `egfr_rf`：1328 训练 / 278 测试，骨架交集 0，ROC-AUC 0.8768，平衡准确率 0.5500；
  `model_id` 与 PHASE4 记载的冻结模型 SHA-256 一致，训练可复现。
- `redock`：Vina 1.2.5 实跑，9 个姿势，最佳姿势重原子 RMSD **0.7389 Å**；
  口袋中心与 pharm-lab README 记载逐位一致。
- `feedback`：R `sleep` 配对检验 `mean_difference=1.58`、`ci95=[0.700114, 2.459886]`，
  与 R 的 `t.test(paired=TRUE)` 一致；离线复算一致；错误父包被拒绝。

**环境**

AutoDock Vina 1.2.5（官方直链被重置，经镜像取得，SHA-256 `b5a23b22…`）；
Open Babel 3.2.1；补装 `matplotlib-venn` / `pyvis` / `jsonpickle` 供 Pharm 测试。

**修复：跨两仓库的测试时序脆弱性**

`Streamlit AppTest` 默认墙钟预算为 3 秒。页面首次导入 rdkit / matplotlib / py3Dmol
实测需 4.88 秒，超时被伪装成产品缺陷（`RuntimeError: AppTest script run timed out after 3(s)`），
而页面行为本身正确。为 `tests/test_page_boundaries.py`（7 处）与
`pharm-lab/tests/test_extended.py`（5 处）、`test_structure_lookup.py`（6 处）
共 18 处 `AppTest.run()` 显式传入 `timeout=30`，断言强度不变。
修复后：`test_page_boundaries.py` 10 passed；Pharm `OK (skipped=2)`；
Legacy 全量 `75 passed, 1 skipped`。此类脆弱性会在冷启动或低配机器上随机失败，
修复后结论与机器快慢解耦。

**未完成**

Docker 未安装，镜像与 compose 未实际运行；LLM 密钥缺失；Pharm-Lab 与 TCMSP 授权未确认；
联网契约测试存在一次 `raw.githubusercontent.com` 超时（判为瞬时波动，未重试收口）。

## Windows 本机复核轮（2026-12-01）

在 Windows 10.0.26300 上以 Python 3.12.16（V3）与 3.11.15（Legacy）独立复核既有实现，
并修复三项真实缺陷。详细证据见 `ycg-v3-workspace/docs/ROUND1-VERIFICATION.md`。

**修复**

1. `bootstrap.py`：Pharm-Lab 检出改为强制 `core.autocrlf=false` / `core.eol=lf`。
   仓库 B 仅声明 `* text=auto`，在全局 `autocrlf=true` 下检出为 CRLF，导致 `CORE_HASHES`
   字节校验必然失败。校验失败时现区分「行尾转换」与「真实内容变更」并给出可操作诊断。
2. `archive.py` + 新增 `replay_compare.py`：跨平台离线复算引入分级判定。
   原实现用字节相等比较，而 numpy/BLAS 的 SIMD 归约顺序在 MSVC 与 GCC 上不同，
   导致同一输入产生 ULP 级差异（实测最大相对偏差 1.3e-15）并使复算恒失败。
   现返回 `byte-identical` / `numerically-equivalent`（附最大相对偏差）/
   `divergent` / `uncomparable`；结构、字符串、整数与超容差差异仍然失败。
3. 新增 `handoff.py` 并接入全部 6 条路线：此前 `handoff.json` 仅 `target` 与
   `herb_disease` 产出，`network`/`egfr_rf`/`egfr_external`/`redock` 缺失。
   统一契约 `ycg-handoff/1` 要求每条命题带 `falsifier`、绑定内容寻址证据、
   `signed_by_platform` 恒为 `false`，且拒绝含有实验方案细节的表述。

**本机实测**

- Legacy：`75 passed, 1 skipped`（跳过项为 `tests/test_task_runtime.py:33`，
  Windows 无 POSIX SIGTERM）。与「76 项」的差异为平台限制，已记入部署注意事项。
- V3：原 34 passed；新增 38 项后 **72 passed**，零回归。
- 前端：`tsc --noEmit` + `vite build` 通过，单端口服务 SPA 与 API。
- 真实科研路线端到端（在线获取，无模拟数据）：
  `target`、`herb_disease`、`network` 均 `complete 复算通过`；
  `egfr_external` 离线复算 `numerically-equivalent`。

**实测科研数值（甘草 × DOID:9352）**

成分 280 → OB/DL 筛得 92 → 交集 42 基因（含 EGFR：P00533 / 1956 / CHEMBL203）；
STRING 身份核对 42/42，边 179；GO 检验 5407 项 q<0.05 284 项；
KEGG 检验 320 项 q<0.05 101 项，最显著为 AGE-RAGE 糖尿病并发症通路（q=1.69e-10）。
核心靶点排序 IL6 → AKT1 → TNF → EGFR → SERPINE1。

**未完成**

`egfr_rf` 训练重跑、Vina 实跑、真实实验数据回流、真实 LLM 密钥、Pharm-Lab 授权确认、
Docker 与多用户部署、Pharm-Lab 四套件独立重跑。

## V3.0 阶段性集成

本次集成引入独立的 Legacy 与 V3 CI，保留四阶段祖先提交。依赖特批仅适用于 #5、指定仓库与分支、稳定基准和单一文件 `v3/requirements.txt`，内容固定为 Git Blob `c4c2ee01cef2a728ff4c0a1f87c07ce558b453fa`。专项依据为 [PR #6](https://github.com/d7ftjy8n4j-cell/aidd-platform/pull/6)。

**回滚流程。** 从最新 `origin/master` 建立回滚分支，核对 `v3.0-integration.1` 指向的普通合并提交及第一父提交 `6ca5af35ab3ad45343455cffde02f8dffe637e75`，执行 `git revert -m 1 v3.0-integration.1`。通过独立回滚 PR 审核受保护文件的删除、回归测试和 Streamlit 健康检查后再合入。后续已有其他变更时审查反向补丁和冲突。该流程保留原提交、标签和备份；本次依赖特批不适用于回滚 PR。


首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

2026-11-30：建立双库基线、环境清单和审计。Pharm 数据获取移出 UI 缓存；AIDD 公共模块按需导入。实现本地科研工作台、结构化计划、审核、任务状态、取消和重提、来源归档与复算。新增甘草/糖尿病与 EGFR 参考分析、独立 EGFR 骨架留出训练路线。加入了范围遗漏防护，保留早期模型误选与工具调用失败记录。
