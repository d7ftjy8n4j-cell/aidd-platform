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
| §09 AIDD 深度功能 | 4 | 高 |
| §10 统一实体标识 | 1（部分完成） | 高 |
| §11 多智能体与工具注册表 | 4 | 高 |
| §12 RAG 语义层 | 4 | 高 |
| §13 组学方法 | 3 | 中 |
| §17 前端功能中心 | 2 | 中 |
| §18 图表与文档导出 | 3 | 中 |

## 二、逐条清单

### §09 AI 药物设计

| 要求 | 状态 | 核实方式 |
|---|---|---|
| GNN 图神经网络（靶点专属训练） | **已具备（2026-12-03）** | `v3/gnn.py`：38 维原子 + 7 维键特征（one-hot/布尔），3 层 GINE（残差 + BN + mean/max 池化），**与 `v3/model.py` 完全相同的骨架留出划分**，验证集只从训练骨架里切；权重以纯数字导出（非 pickle），归档可脱离训练环境重算。实跑留出 278 分子、ROC-AUC 0.8894 / AP 0.9731 / 平衡准确率 0.8130，训练 15 轮（最佳第 3 轮）；归档 8 成员**逐位复算通过**（`verdict: byte-identical`）。旧教学实现 `utils/teach_lab.py::train_gnn_model` 用的是随机 8:2 划分（同骨架跨训练/测试），已审计并**明确不接入** |
| PAINS / Brenk 结构警报 | **已具备（本轮）** | `v3/alerts.py`：RDKit 内置 PAINS 480 条 + BRENK 105 条；`screen` 路线为每个候选加 `alerts`/`alert_count` 列，summary 记 `structural_alerts`，报告写出命中数与「不是结论」的口径；实跑 800 候选：命中 739、干净 61、无法解析 0 |
| SHAP 模型解释 | **已具备（本轮）** | `v3/explain.py`：`shap.PermutationExplainer` 解释归档森林（与 `score_features` 同一条遍历，不是重新训练），背景为训练集确定性等距抽样 40 个；`screen` 对前 3 名做归因，写 `tables/shap_contributions.csv` 与 `figures/screen-shap`。实测加性残差 **8.88e-16**，`max_evals=25`、seed 7。口径写明「不是因果证据」 |
| 模型不确定性 | **已具备（有限口径，本轮）** | `model.vote_stats`：64 棵树叶子概率的 std / 5–95 分位 / 极值，写入 `tables/screen_uncertainty.csv` 与 `summary.model_uncertainty`（含阈值 0.05 与命中数）。**口径明确**：这是集成内部分歧，不是置信区间、也未校准。实测 20 个候选最大分歧 0.0265（阈值 0.05，命中 0）。真正的抽样不确定度与共形预测仍未做 |
| 药效团、Butina 聚类、最大公共子结构 | **已具备（本轮）** | `v3/cheminformatics.py`：Butina 聚类（Morgan r=2/2048，距离阈值 0.4）、rdFMCS 公共子结构（元素+键序、仅完整环、带超时）、RDKit BaseFeatures 药效团家族计数；`screen` 路线实跑 20 个候选 → 9 个簇（最大簇 6、占 30%）、MCS 6 原子覆盖 20/20、特征计数入 `summary.cheminformatics`，明细入 `tables/shortlist_clusters.csv` |
| UMAP | **已具备（可选依赖，2026-12-03）** | `cheminformatics.chemical_space(projection="umap"|"pca")`：装了 `umap-learn` 走 UMAP（jaccard、n_neighbors 15、min_dist 0.1、seed 0，参数入摘要）；未装则**退回 PCA 并同时记录请求与原因**（`projection.available=false` + 安装命令），轴标签按实际方法生成（`UMAP-1/UMAP-2` 或 `PC1(12.3%)`）。默认仍是 PCA。本机未装 umap-learn，UMAP 分支由注入桩覆盖（3 项测试） |
| LSTM 分子生成 | **已具备（2026-12-03）** | `v3/generate.py` + `generate` 路线：字符级 SMILES LSTM（词表 41、emb 64、hidden 128、2 层），权重纯数字导出；评估给出**带分母**的有效性/唯一性/新颖性/骨架新颖性/内部多样性，非法结构计入分母；采样后过 Lipinski + PAINS/Brenk + 语料去重。实跑 20 轮（8 线程，T=0.8、300 条）：有效性 **38.3%**（115/300）、唯一性 93.0%、相对语料新颖 85.0%、骨架新颖 58.2%、内部多样性 0.765；归档 6 成员**逐位复算通过**。**不产出任何活性数值**，报告首段即声明 |
| KNIME 兼容导出 | **已具备（本轮）** | `v3/knime.py`：每个归档写 `knime/columns.json`（逐表逐列推断 `long/double/boolean/string` + 缺失计数 + 推断规则）与 `knime/README.md`（CSV Reader 步骤、ID 列设 String 的原因）；无表格路线写说明而不是空 schema。实测 `egfr_rf` 归档 30 成员，`model_membership` 1606 行、`heldout_score` 缺失 1328（训练行） |
| 数据卡 / 模型卡 | **已具备（本轮）** | `v3/cards.py`：`egfr_rf` 与 `screen` 每次训练写 `cards/dataset-card.json`、`cards/model-card.json`、`cards/model-card.md`，摘要记两者 SHA-256。卡片固化靶点白名单（只允许 `CHEMBL203`/P00533，未登记靶点拒发卡）、终点定义、12 个描述符顺序、清洗阶段、骨架划分、训练范围、未校准状态与「明确不适用」清单；`external_validation` 缺省写 `not_run_in_this_archive`。实测 `screen` 归档 26 成员含 3 张卡、复算通过；24 项卡片用例 + 1 项路线链路断言 |
| Smina 引擎 | **已接入；实跑待二进制** | `redock` 路线新增 `engine=vina|smina`，服务端校验 `docking.available_engines()`；未安装时任务明确失败并列出已安装引擎，不换引擎冒充。本机只装了 vina；`docking.parity()` 已实现同盒同配体的双引擎对照（顶层姿势重原子 RMSD、原子顺序不符即拒绝、引擎不足即拒绝冒充），7 项测试；**实跑受阻于没有 Windows 构建**（见 BLOCKERS 第 5 条） |
| PLIP 相互作用分析 | **已具备（实跑）** | `docking.plip_interactions` + `redock` 路线选项；见 §14 与 §18 |

### §10 数据库服务层

| 要求 | 状态 | 说明 |
|---|---|---|
| 请求超时 / 重试 / 原始响应保存 | **已具备** | 原有 `fetch_source`，本轮迁入数据服务；另加离线包（见下） |
| 离线数据包（第三方可离线重跑） | **已具备** | `v3/offline_pack.py`：`export` / `verify` / `install`；离线读取忽略 TTL 并报告 `freshness` 与 `cache_age_s`。**实测覆盖 6 条路线**：`target` / `literature` / `redock` / `herb_disease` / `network` 在装上 16 条目、4.0 MB 的 pack 后以 `YCG_OFFLINE=1` 全部 `complete / 复算通过`（`egfr_rf` 另测）。清空缓存后同一命令如实失败并点名 URL |
| 缓存 / 限流 / 版本记录 / 来源记录 | **本轮完成** | `v3/dataservices.py`：内容寻址缓存、按主机限流、ETag/Last-Modified 记为 `version`、每份文档带 url/method/params/sha256/attempts/cache；17 项测试 |
| 统一实体标识（化合物 / 靶点 / 结构 / 疾病） | **已具备（本轮）** | `v3/entities.py`：四类记录 + 格式校验 + 冲突/歧义/立体化学问题；`target`/`herb_disease` 路线把身份写入 `reference.json` 与 `summary.json`，报告在有问题时给出「标识核对提示」；31 项测试 + 1 项路线级断言 |
| 疾病标识 DOID / EFO / MONDO | **已具备（三库实解析，2026-12-03）** | `v3/resolve.disease`：名称经 OLS4 在 doid/efo/mondo 三个本体**按同名精确标签**检索（`exact=true`，仅去空白+大小写折叠）；返回的 `obo_id` 必须属于所查本体前缀，EFO 导入 MONDO 时得到的是跨本体引用，记入 `notes` 而**不写进 EFO 字段**；同名多条→`ambiguous` 且不选定；每个本体各自报告 `source_unavailable`。实跑 T2D：`DOID:9352` + `MONDO:0005148`。`GET /api/resolve/disease` |
| Ensembl ID、ChEMBL Target ID 统一解析 | **已具备（实解析，2026-12-03）** | `v3/resolve.target`：UniProt（登录号或 `gene_exact` 检索）→ 符号/物种/审查状态；Ensembl `lookup/symbol` → ENSG（非蛋白编码基因记 `ambiguous` 不采用）；ChEMBL `target_components__accession` → `CHEMBL*`（仅 SINGLE PROTEIN，多个候选→`ambiguous` 不选定）。实跑 EGFR：无 ChEMBL 时如实记 `source_unavailable` 并点名 URL，UniProt/Ensembl 照常解析。`GET /api/resolve/target`。17 项注入式单测 + 5 项联网实测 |
| 映射失败 / 多候选 / 立体化学差异可见 | **已具备（本轮）** | `problems` 以 `invalid/conflict/stereo/ambiguous/missing` 编码记录；`same_entity` 在只有名称时返回 `None` 而不是 `True` |

### §11 AI 科研智能体

| 要求 | 状态 | 说明 |
|---|---|---|
| LLM Provider 统一接口（OpenAI / DeepSeek / 本地） | **已具备（本轮）** | `v3/providers.py`：三家预设（DeepSeek / OpenAI / 本地 llama.cpp server），选择顺序固定并可报出；`GET /api/model` 返回 provider/模型/工具权限/预算余额，**不含密钥**。注：三家都走 OpenAI chat-completions 协议，模块里如实写明，不假装三套协议 |
| 8 个专业角色 Agent | **已具备（2026-12-03）** | `v3/agents.py`：8 个角色（文献/假设/药理/组学/药物设计/结构/实验/审查），每个角色有独立 `allowed_tools`；**发送前过滤工具表、返回后逐条复核**，越权调用抛 `RoleError`；`GET /api/agents` 只读展示权限模型 |
| 主调度与角色序列 | **已具备（2026-12-03）** | `v3/orchestrator.py`：按路线 + 关键词确定性选角，**每个角色恰好出现一次**（`steps ∪ skipped` 覆盖全部 8 个，各带触发理由）；临床疗效 / 「保证有效」类问题直接拦截并说明原因；`check()` 校验覆盖不变量；审核时把 `role_plan` 写进任务记录，随归档保存。`GET /api/agents/plan` 只读。**说明**：编排目前是确定性规则（可审计、零成本），模型重排/否决尚未接入 |
| 工具注册表 + JSON Schema + 结构化输出 | **已具备（本轮）** | `v3/toolregistry.py`：注册表 + 权限模型（`read` / `propose`，无 `execute`），schema 由注册表生成；已注册 `describe_routes`（只读，返回真实路线）与 `propose_plan`；未注册工具被拒，非只读工具不得在对话中执行 |
| 成本与资源预算 | **已具备（本轮）** | 每次调用写 `llm-ledger.jsonl`（provider/模型/purpose/prompt/completion/total/预算余额）；`YCG_LLM_TOKEN_BUDGET` 用尽后拒绝下一次调用；单次上限 `YCG_LLM_MAX_TOKENS` |
| 任务状态机、暂停/取消、失败恢复 | **已具备** | 任务生命周期与取消有实跑证据 |
| 中间结果持久化、证据绑定 | **已具备** | 归档与 handoff |

### §12 RAG 科研知识库

| 要求 | 状态 | 说明 |
|---|---|---|
| 文献关键词检索、PMID/DOI 校验、证据等级 | **已具备** | `v3/rag.py` |
| 用户上传论文 | **已具备（文本 + PDF 实跑，2026-12-03）** | `POST /api/projects/{key}/paper-files`：接受 UTF-8 文本或 PDF（按 `%PDF-` 头判定，不做 UTF-8 硬解）；PDF 走 `v3/pdf.py`（pypdf 7.2.0 实装，后端顺序 pypdf → PyPDF2 → pdfminer）。**实跑**：matplotlib 生成的文本 PDF 抽出 125 字符且 `T790M`/`C797S` 原样保留；无文本层 PDF 被拒并提示 OCR；损坏 PDF 返回 422 而非 500；加密 PDF 明确报错。≤5 MiB、≥40 字符 |
| 文献分段 | **已具备** | `rag_index.split_text`：按段落切分，超长段在句末切，硬切会标记 `hard_cut`；**短段落保留**（一句话可能就是答案） |
| 词法检索与排序 | **已具备（本轮）** | `rag_index.BM25`：拉丁词 + 中文二元组；`literature` 路线对上传文献出 `tables/passages.csv`（rank/score/chunk_id/source/text）与 `summary.local_literature_index`。实测 1 篇 4 段命中 3 条 |
| 语义检索与重排序 | **已具备（LSA，非神经嵌入，2026-12-03）** | `v3/semantic.py`：TF-IDF → TruncatedSVD（LSA）余弦 + BM25，**RRF 排名融合**；每条命中同时给出 `lexical_rank` 与 `semantic_rank`，审核者看得出某条是靠词形还是靠共现命中；段落少于 4 时**自动退化词法并写明原因**；`mode="neural"` 直接拒绝并给出安装/网络原因（本机无 `sentence-transformers`，huggingface.co 探测超时）。`literature` 路线已切到融合排序，报告仍写「不是神经语义检索」 |
| 检索效果评估 | **已具备（可复跑，2026-12-03）** | `v3/eval_retrieval.py`：构造语料 8 篇 / 10 条查询，分 verbatim 与 paraphrase 两族，按 recall@1/3/5 与 MRR 比较 lexical 与 hybrid；漏检**计入分母**（互惠名次记 0），不靠丢弃抬高均值。实测：lexical 与 hybrid **全部指标相同**、top-1 10/10 一致、1 条强同义改写两族都检不回；LSA 7 维解释方差 0.877。报告 `v3/docs/RAG-EVAL.md` 由脚本生成，明确写出「构造语料、干净问题上界、不能据此断言 LSA 有用或无用」 |
| 撤稿 / 更正状态提示 | **已具备** | `rag.py` 把带 retraction / correction / expression-of-concern 标注的记录归为 `claim_type="retracted"`，`literature.py` 在摘要与报告中单列 `retracted_or_corrected` 计数 |
| 文献去重 | **已具备（本轮）** | `rag_index.dedupe`：按 DOI → PMID → 归一化标题归并，保留 `merged_from` 来源链并返回合并数；`rag.py` 仍按 PMID 收敛同一响应内的重复引用 |

### §13 组学

| 要求 | 状态 | 说明 |
|---|---|---|
| 表达矩阵 QC / PCA / 差异表达 / 火山 / 热图 / GO / KEGG | **已具备** | `omics` 路线实跑 |
| GSEA | **已具备（含图，2026-12-03）** | `omics.gsea()`：按差异表的 t 统计量做预排序 GSEA，基因集标签置换 1000 次（seed=7，min_size 5 / max_size 500）；`test_omics_extensions.py` 覆盖。**图已补**：`figures.gsea` 读 `tables/gsea.csv` 出 `omics-gsea` 四格式（按 |NES| 取前 15、q≤0.05 高亮），`omics_route` 在有 GSEA 表时才渲染 |
| GEO / Expression Atlas 取数 | **已具备 GEO，Atlas 明确未接（2026-12-03）** | `v3/omics_geo.py`：E-Search/E-Summary 检索 → 下载 `*_series_matrix.txt.gz` → 解析元数据/样本/探针 → 由**研究者显式给出的标题前缀→组名规则**生成 `gene,GSM…` 矩阵与 `sample,group` 表，直接喂给 `omics` 路线；未匹配样本、重叠规则、单组结果都报错而不是静默丢样本；截断显式标记。走 `dataservices`（缓存/离线/摘要）。实跑 GSE10072：检索命中、下载解析、分组 tumor/normal 通过 `omics.parse_matrix/parse_groups`。**Expression Atlas 未接**：`/gxa/json/expression` 当日 404，`/gxa/json/experiments` 虽 200 但忽略基因筛选（2.6 MB 全量），无法做定向取数 |
| 批次效应与协变量处理 | **已具备（位移校正，2026-12-03）** | `omics.batch_center`：位移 = 单元均值 − 该分组跨批次总均值，分组总均值逐位不变（`group_mean_max_shift` 实测 0.0）；分组只出现在一个批次时判为不可分离、原样不动并点名；完全混杂时校正结果与原始数据逐位相同。**不是 ComBat**（无方差/尺度校正、无协变量）。`test_omics_batch.py` 8 项 |
| 效应量 | **已具备** | `omics._hedges_g`（差异表逐基因）与 `wetlab.hedges_g` / `bootstrap_effect`（Hedges' g + bootstrap 95% CI） |

### §14 分子结构与计算模拟

| 要求 | 状态 | 说明 |
|---|---|---|
| 单分子对接（Vina）、口袋确认、重对接 RMSD | **已具备** | `redock` 路线实跑，最佳重原子 RMSD 0.7389 Å |
| Smina 统一引擎接口 | **已实现，未接入** | 见上；`available_engines()` 会如实报告哪些引擎已安装 |
| 批量虚拟筛选 | **已具备（本轮）** | `docking_batch` 路线：上传受体 + 配体库（SDF 或 SMILES），研究者给 center/size/chain，`docking.batch_screen` 并发 2、上限 64、失败隔离；实跑 5AUW + 3 配体 Vina 3/3 成功并复算通过 |
| PLIP 蛋白-配体相互作用 | **已具备（实跑，2026-12-03）** | `redock` 选项 `plip=true`：受体只保留蛋白 ATOM（共晶配体与水的 HETATM 计数入 `receptor_hetatm_dropped`，实测 281），配体重写为 `LIG:Z:1` 并按**列切片**改写（PDB 坐标从第 31 列起，拼接式改写会整体移位）；`plip -f complex.pdb -o plip -t --nopdbcanmap --maxthreads 1`。实跑 5AUW/QUE：16 条（疏水 7、氢键 9）。归档写入 `tables/plip_interactions.csv`、`plip/report.txt` 与 `figures/docking-interactions.*` 四格式。**Windows 要点**：`<prefix>/Library/bin` 必须排在 PATH 前，否则 Open Babel 绑定加载到不注册 PDB 的 DLL，报 `pdb is not a recognised Open Babel format` |
| 批量虚拟筛选 | **已具备（本轮）** | 见上；Smina 分支仍只有单测（本机只装 Vina），装后可切换 |
| 分子动力学 | **已具备（apo）** | 见 §09 与 STATE；不含配体、声明为环境相关复现 |

### §17 前端

| 要求 | 状态 | 说明 |
|---|---|---|
| 工作台 / 计划审核 / 结果查看 / 下载 | **已具备** | 单页工作台 `main.tsx` |
| 功能中心划分 | **部分具备（五入口）** | 前端拆出五个入口：**科研工作台**（13 条路线流程）、**科研编排**（React Flow 画布，节点=该路线登记的步骤）、**文献中心**（Europe PMC 检索 + PMID 核对）、**证据中心**（任务 × 模型 ID × 卡片摘要 × 加性残差 × 科研包下载）、**系统管理**（`GET /api/system`）。原指令的 12 中心仍未逐一对齐（论文与成果中心尚未独立成页） |
| React Flow 科研工作流可视化 | **已具备（2026-12-03）** | `frontend/src/Workflow.tsx`（`@xyflow/react` 13.0.3）：节点取 `GET /api/routes` 登记的步骤，顺序即执行顺序；状态只显示任务级状态并**明写不做步骤级推断**；无路线时显示空态。`npm run build`（tsc --noEmit + vite）通过，产物含该组件 |
| 系统与模型管理 | **已具备（本轮）** | `GET /api/system` + 前端「系统管理」：Python/包版本、实现文件摘要、已装/支持引擎、Open Babel 与 PLIP 路径、可选组件（openmm/shap/docx/openpyxl）布尔值、离线与缓存策略。**不返回任何密钥**（有测试） |
| 论文与成果中心 | **已具备（2026-12-03）** | `v3/paper_outputs.py` 归档索引（图表按 stem 归并、格式按 svg→png→pdf→tiff 排序、CSV 行数取自文件、无法归类成员照实列出）+ `GET .../artifacts` 与 `GET .../artifact?path=`（成员必须是该归档内已存在的路径，路径穿越 422、缺失 404、一律 `nosniff` + `CSP sandbox`，SVG 不会在站点源里执行）+ 前端「论文与成果」页。12 项测试，含真实归档的行数与图表断言 |
| PPI 节点交互、分子三维交互 | **已具备** | `ScienceViews.tsx`（Cytoscape + 3Dmol） |

### §18 论文级成果输出

| 要求 | 状态 | 说明 |
|---|---|---|
| SVG/PDF/PNG/TIFF/CSV/JSON/ZIP | **已具备** | `figures.py`、`archive.py` |
| Word、Excel 导出 | **已具备（本轮）** | `v3/exports.py`：每个归档附 `report.docx`（摘要表 + 报告正文 + 结果表）与 `tables.xlsx`（每表一页；无表时回落为摘要页）；同输入字节稳定；缺库时写 `export-unavailable.txt` 说明缺哪个库与安装命令，而不是静默缺失 |
| Venn | **已具备（本轮）** | `network` 与 `herb_disease` 两条路线新增 `tables/target_sets.csv`（side=drug|disease + gene）；`figures.venn_targets` 从该表重算两侧与交集计数并出 `target-venn` 四格式。实测 `herb_disease` 归档 26 成员、交集 42 个基因、四张图齐备、复算通过 |
| 化学空间 | **已具备（本轮）** | `figures.chemical_space` 由 `tables/screen_space.csv` 渲染 `screen-chemical-space` 四格式；轴标注 PC1/PC2 解释方差（实测 10.6% / 6.3%），并写明是 PCA 投影 |
| SHAP 图 | **已具备（本轮）** | `figures.shap_importance` 由 `tables/shap_contributions.csv` 出 `screen-shap` 四格式（各特征平均 |SHAP|，轴标写明是模型算术归因） |
| GSEA 图 | **已具备（2026-12-03）** | `figures.gsea` → `omics-gsea` 四格式；按 \|NES\| 取前 15，q≤0.05 高亮，零线可见；表缺失或全空则不出图 |
| 相互作用图 | **已具备（2026-12-03）** | `v3/figures_plip.py::interaction_map`：每个残基一行、纵轴为 PLIP 报告的距离（Å）、颜色与形状各表示交互类别；某类别不报距离时画在图下方的独立带并注明 `no distance reported`，不摆假高度也不静默丢弃。图注写明「几何判据来自 PLIP，不是结合强度」。表为空则不出图 |
| RMSD / RMSF / Rg 曲线 | **已具备（本轮）** | `md.py` 逐帧采样 → `tables/frames.csv`；逐残基涨落 → `tables/rmsf.csv`（实测 crambin 46 个 Cα）；`figures_md.py` 出 `md-trajectory` 与 `md-rmsf` 各 4 种格式。面积上界**故意不画时间曲线**（只取决于组成，画出来是直线） |
| MM-GBSA 与自由能图 | **估计器与收敛门禁已具备；MD 侧未接线（2026-12-03）** | `v3/free_energy.py`：ΔG = E_complex − E_receptor − E_ligand + ΔG_solvation（逐帧）+ 收敛判据（≥20 帧、5 块均值、SEM 相对值 ≤0.10、窗口漂移 ≤0.15×|均值|、块间跨度检查）；未通过时 `usable=false` 并列出每条不通过的原因，`headline()` 直接拒绝给数、`figure()` 拒绝出图；单位必须显式声明且**不做隐式换算**。CLI `python -m v3.free_energy --series energies.csv --unit kJ/mol`（收敛退出 0，未收敛退出 2）。16 项测试。**未接 MD 路线**：需要 S-06 的配体参数化才能产出复合物/受体/配体三条能量序列，届时一行调用即可 |
| 湿实验统计图 | **已具备（2026-12-03）** | `v3/figures_wetlab.py` 的 `paired_effect`：左panel 逐样本配对哑铃图、右panel 均值差 + 95% CI（无组间方差时明写 `CI not estimable`）；`GET .../feedback/{token}/figure` 返回 PNG，**只对已审核记录出图**（未审核 409）；数值直接取自归档 result，不重算 |
| ELN / LIMS 导出契约 | **已具备（2026-12-03）** | `v3/eln.py`：`ycg.eln/1` 结构化记录，含实验/项目/计划（审核人取自归档内 `review.json`）/计算证据（tables、figures、handoff）/已审核实测结果；**只导出已审核的回流记录**，未审核的草稿不出现；`device_integration.connected` 恒为 false 并在记录里写明「未接入任何实验设备、ELN 或 LIMS」；字段缺失、带审核人为空、声称已接设备都会被 `validate` 拒绝。`GET /api/projects/{key}/tasks/{task}/eln`；10 项测试 |
| 剂量-响应（4PL + CI） | **已具备（2026-12-03）** | `wetlab.fit_dose_response`：4PL 拟合 + **EC50 非参数 bootstrap 区间**（重采样实测浓度，seed 7，成功次数写进 `bootstrap`；不足一半则不给区间并说明）；平台平坦序列被**拒绝**而不是给出任意中点的 EC50；拟合失败由 `explain_dose_failure` 给出四种原因之一。结果含 `dose_curve`（实测聚合点）与 `dose_response_failures`。图 `figures_wetlab.dose_response`：曲线**只在实测浓度范围内**绘制，端点之外不延伸；`?kind=dose` 出图 |

## 三、执行顺序（按依赖与 P0 优先级）

1. **§10 统一实体标识**（部分完成）：化合物/靶点/结构/疾病标识记录 + 歧义报告，
   接到现有 `target`、`herb_disease` 的身份核对上。
2. **§09 结构警报**（PAINS/Brenk）：纯本地计算、可离线验证，先补科学安全网。
3. ~~**§11 工具注册表 + Provider 抽象**~~（已完成）。
4. **§09 批量虚拟筛选接入路线**：`docking.batch_screen` 已有并发与失败隔离，但无路线调用。
5. **§12 语义检索**：上传、分段、向量、重排；需先定 embedding 来源（本地或 API）。
5. **§09 GNN 训练接入**：`utils/teach_lab.py` 的模型迁入 V3 引擎并绑定靶点/终点。
6. **§18 Word/Excel 与缺失图表**（含 MD 多帧曲线与 RMSF）。
7. **§17 前端中心化**：按使用频率拆分，不做空壳页面。
8. **§13 GSEA 与批次校正**。

## 四、本轮完成的一项

| 项 | 证据 |
|---|---|
| §10 缓存 / 限流 / 重试 / 版本 / 来源记录 | `v3/dataservices.py`；`v3/tests/test_dataservices.py` 17 项通过；`v3/science.py::fetch_source` 委托该服务，原 404 不重试的契约测试仍通过 |
| §10 统一实体标识 | `v3/entities.py` + `v3/tests/test_entities.py` 31 项 + `test_identity_route.py` 路线级断言；归档实测 `reference.json` 含 EGFR/P00533/CHEMBL203/1956 与槲皮素 InChIKey、connectivity |
| §09 PAINS / Brenk | `v3/alerts.py` + 8 项测试；`screen` 路线实跑 800 候选 → 命中 739、干净 61；当时的全量 405 项 |
| §14 引擎与 PLIP 接线 | `redock` 路线：真实端到端 9 姿势、最优 RMSD **0.7403 Å**、PLIP 缺失如实记录；新增 `test_redock_engine.py` 5 项 |
| §11 Provider 抽象 + 工具注册表 + 预算 | `v3/providers.py`、`v3/toolregistry.py`、`GET /api/model`；新增 `test_llm_layer.py` 20 项 |
| §09 数据卡 / 模型卡 | `v3/cards.py`；24 项用例 + 1 项筛选路线链路断言；实跑 `egfr_rf` 与 `screen` 归档均含 3 张卡且复算通过（当轮全量 478 项） |
| §18 MD 时间序列 + 曲线 + Word/Excel | `md.py` 逐帧采样与 RMSF、`figures_md.py`、`v3/exports.py`；归档实测含 `report.docx`/`tables.xlsx` 并可被 python-docx/openpyxl 重新打开；新增 `test_exports.py` 12 项；当时的全量 442 项 |
