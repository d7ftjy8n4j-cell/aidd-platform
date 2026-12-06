# 药尘光 V3.0 · YCG Research Studio

人工智能驱动的全流程药学科研工作站。FastAPI 后端 + React 前端 + 独立 Worker，
科研计算核心不依赖 Streamlit；每一个关键结果都绑定原始数据、软件版本与 SHA-256，
可被第三方离线复算。

> 本仓库自 V3 收口起只包含 V3.0。V1.0（2026-04-14）与 V2.0（2026-10-19）的
> Streamlit 教学平台已移出主线，完整保留在 Git 历史与标签 `legacy-v2-final` 中。

**它拒绝做的事**（比功能列表更能说明这个项目的取向）：

- 不编造数值——依赖缺失、数据不足、采样未收敛时，明确报错并说明原因；
- 不把对接分数说成结合亲和力，不把随机划分的性能说成前瞻性预测；
- 不根据样本标题猜实验分组，不把未审核的数据当成结论；
- 不声称做过湿实验——平台没有仪器，只做方案设计与数据回流分析。

---

## 1. 十三条研究路线

路线不是必经流程。研究者可以从任意入口开始，也可以跳过不需要的环节。

| 路线 | 内容 | 最近一次实跑 / 测试证据 | 外部依赖 |
|---|---|---|---|
| `target` | 靶点身份核查与参考物描述符 | 多库标识一致后才允许跨引擎流转 | ChEMBL、PubChem |
| `network` | 中药 × 疾病交集 → STRING v12 → GO/KEGG（分库 BH） | 42 交集、179 边、GO q<0.05 284、KEGG 101 | TCMSP 快照、UniProt、Hetionet、STRING、Enrichr |
| `herb_disease` | 成分筛选 → 靶点映射 → 疾病交集 → 跨库核对 | 12 描述符与 PubChem InChIKey 逐项一致 | 同上 + ChEMBL |
| `egfr_rf` | 靶点专属随机森林（骨架留出） | 1328 训练 / 278 测试、骨架交集 0、ROC-AUC 0.8768 | 仓库内快照 |
| `gnn` | 靶点专属图神经网络（3 层 GINE，与森林同一骨架划分） | 留出 278 分子，ROC-AUC **0.8894** / AP 0.9731；归档**逐位复算通过** | torch 2.5.1、PyG 2.8.1 |
| `generate` | 字符级 SMILES 分子生成 + Lipinski/警报/骨架新颖性过滤 | 20 轮、T=0.8、300 条：有效性 **38.3%**、唯一性 93.0%、骨架新颖 58.2%；**不产出任何活性数值** | torch 2.5.1 |
| `screen` | 批量筛选：打分 → 适用域 → 结构警报 → 候选清单 | 800 候选：PAINS/Brenk 命中 739、干净 61；SHAP 加性残差 8.9e-16 | 仓库内候选快照 |
| `egfr_external` | 冻结模型外部测定核验 | 11 项测定；**阴性压力组特异度 0，筛选用途未通过**（负结果保留） | 仓库内快照 |
| `redock` | 参考重对接（共晶配体对照 + 可选 PLIP） | Vina 1.2.5，9 姿势，最佳重原子 RMSD 0.7389 / 0.7403 Å（两次运行）；PLIP **16 条**相互作用（疏水 7、氢键 9） | RCSB、Vina、Open Babel、PLIP |
| `docking_batch` | 上传受体 + 配体库批量对接 | 5AUW + 3 配体：3/3 成功，失败逐条隔离 | Vina、Open Babel |
| `md` | 短程分子动力学（apo）：加氢、溶剂化、最小化、生产 | crambin 46 个 Cα 的 RMSF / RMSD / Rg；**声明不可逐位复现** | OpenMM 8.6.1 |
| `literature` | Europe PMC 题录 + PMID/DOI 核对 + 撤稿标记 + 本地索引 | 逐条对照本次响应；**只取题录与摘要，未取全文** | Europe PMC（可离线包） |
| `omics` | 表达矩阵：QC / PCA / 差异 / 火山 / 热图 / GSEA / **批次位移校正** | 批次校正后分组总均值不变（`group_mean_max_shift` 实测 0.0） | 本地；可直接从 GEO 导入 |

配套能力：**GEO 取数**（`GET /api/geo/search`、`POST /api/projects/{key}/geo`，分组由研究者显式给出）、
**标识解析**（UniProt / Ensembl / ChEMBL → 靶点；OLS4 → DOID/EFO/MONDO，同名精确且跨本体不写入）、
**ELN/LIMS 导出**（`ycg.eln/1`，只含已审核实测，`connected` 恒为 false）、
**MM-GBSA 估计与收敛门禁**（未收敛拒绝给数、拒绝出图）、
**引擎一致性对照**（`docking.parity`，同盒同配体比较顶层姿势 RMSD）。

## 2. 可信度机制（不是口号，是代码路径）

- **审核门禁**：没有审核人就没有任务；跳过交集或忽略富集的计划在审核时返回 **409**。
- **AI 只能提案**：LLM 侧只注册只读/提案工具，参数受 `extra="forbid"` 校验；
  越权调用抛 `RoleError`；三个 provider 走同一协议（不假装三套）。
- **证据链**：归档含 `source-index.json`（逐文件 URL+SHA-256）与 `manifest.json`（版本+实现哈希）。
- **分级复算**：`byte-identical` / `numerically-equivalent`（上报最大相对偏差）/
  `renderer-equivalent`（归档记录的渲染器版本与当前不同，按归档自己的版本复现，并写明两个版本号）/
  `divergent` / `uncomparable`。
- **数据卡与模型卡**：靶点白名单、终点定义、特征顺序、划分方式、校准状态、明确不适用清单。
- **湿实验交接**：`ycg-handoff/1`，每条命题带 `falsifier`，`signed_by_platform` 恒为 `false`。
- **离线性**：`YCG_OFFLINE=1` 只读缓存；缺缓存即报错并**点名 URL**，不做替代。

## 3. 快速开始

```bash
# 源码运行
conda create -n ycg-v3 python=3.12 -y && conda activate ycg-v3
pip install -r v3/requirements.txt
python -m v3.bootstrap                  # 克隆固定版本 Pharm-Lab 并校验哈希
cd v3/frontend && npm ci && npm run build && cd ../..
python -m v3.start --port 8000          # → http://127.0.0.1:8000

# 容器（api + worker，共享 studio-data 卷）
docker compose up --build
```

从零开始：新建研究问题 → 生成或手拟计划 → 人工审核 → Worker 计算 → 归档 → 下载科研包。
服务默认只监听回环地址。

可选引擎：`redock` / `docking_batch` 需 PATH 中有 `vina`（1.2.5）与 `obabel`；
`redock` 的 PLIP 对照需装 `plip`（Windows 下 `<prefix>/Library/bin` 必须在 PATH 前，
否则 Open Babel 绑定加载到不注册 PDB 的 DLL——平台已在 `resolve_plip()` 内自行前置）。
其余路线离线可复算。

## 4. 架构

```
frontend/                 React 19 + TypeScript + Vite（同源托管，六入口）
v3/api.py                 FastAPI：校验、编排、取证，不做科研计算
v3/worker.py              单 Worker（文件锁 + one_active 唯一索引）
v3/science.py             路线调度与上游取数（超时/重试/限流/缓存）
v3/dataservices.py        内容寻址缓存、按主机限流、URL+摘要记录、离线开关
v3/entities.py            化合物/靶点/结构/疾病四类标识与问题记录
v3/resolve.py             标识解析：UniProt / Ensembl / ChEMBL / OLS4
v3/omics.py, omics_geo.py 表达矩阵分析与 GEO 取数
v3/{network,model,gnn,generate,screen,docking,redocking,md}.py   计算引擎
v3/free_energy.py         MM-GBSA 聚合 + 收敛门禁（未收敛不给数）
v3/{handoff,eln,feedback}.py  交接、ELN 导出、湿实验回流
v3/semantic.py, rag_index.py  检索（BM25 + LSA 融合，明确不是神经嵌入）
v3/paper_outputs.py       归档索引与单成员读取（供"论文与成果"页）
v3/archive.py             内容寻址归档 + 离线复算
v3/store.py               SQLite：projects / tasks / events / structures / feedback
```

`v3/` 不导入 `streamlit`（`test_core_is_headless` 断言）；前端只通过 HTTP 访问后端。

## 5. 测试与验证

```bash
python -m pytest v3/tests -q -m "not network"   # 885 passed, 5 skipped, 9 deselected（339 s）
python -m pytest v3/tests -q                    # 含 9 项联网用例
python -m v3.e2e_demo                           # 端到端：byte-identical，6 成员，偏差 0.0
python -m v3.eval_retrieval                     # 检索评估，输出即 v3/docs/RAG-EVAL.md
python -m v3.free_energy --series e.csv --unit kJ/mol   # 收敛退出 0，否则 2
python v3/tests/stress_probe.py http://127.0.0.1:8000   # 需运行中的服务
```

上表的 885 项是在提交 `991b0d3` 的源码、Windows + CPython 3.13.9 上实跑得到的；
CI 用锁定环境（CPython 3.12 + `v3/requirements.txt`），两处的 passed 数会因跳过的
可选引擎不同而不同，所以数量本身不是结论——跑的是哪棵树、在哪个环境上跑，才是。

联网用例由 `v3/tests/conftest.py` 的 `NETWORK_MODULES` 清单标记：`-m "not network"` 给确定性
跑法，`YCG_OFFLINE=1` 自动跳过并写明原因。上游偶发 500/超时时，报错带 URL 与尝试次数。

## 6. 已知限制（随结论一起读）

1. **模型筛选用途未通过**：`egfr_external` 校准后特异度 0，31 个阴性全部误判。
   分数是排序信号，不是活性预测，更不是疗效结论。
2. **无真实湿实验数据**：`feedback` 用公开数据（R `sleep`）做方法核验，配对检验与 R 一致；
   真实实验数据待研究者提供。
3. **MM-GBSA 尚未接入真实复合物**：估计器与收敛门禁已就绪并有测试，但 MD 路线只跑 apo，
   产出复合物/受体/配体三条能量序列需要配体参数化。
4. **Smina 未实跑**：接口与引擎对照已实现，本机无可用 Windows 构建（sourceforge windows 项为空，
   gnina 仅提供 CUDA/Linux 静态包），见 `v3/BLOCKERS.md`。
5. **语义检索是 LSA 不是神经嵌入**：`sentence-transformers` 未装且 `huggingface.co` 不可达；
   评估在构造语料上与词法检索**并列**，不据此宣称更优（`v3/docs/RAG-EVAL.md`）。
6. **单研究者定位**：无多租户鉴权；服务绑定回环，`TrustedHost` 只放行 localhost。
   Docker 与多用户部署尚未在本机验收。
7. **数据库版本敏感**：交集数、边数、富集条目依赖快照版本、阈值与背景，跨版本比较须说明差异来源。
8. **许可待确认**：ChEMBL release 固定与 TCMSP 再分发范围需权利人确认；
   PLIP 目前以独立可执行文件调用（不传染），若打进镜像对外分发需补 GPL-2.0 分发义务。

## 7. 文档索引

| 文档 | 内容 |
|---|---|
| [v3/docs/GATES.md](v3/docs/GATES.md) | P0-01…P0-25 门禁台账：判定、证据、本轮复测命令 |
| [v3/CARDS.md](v3/CARDS.md) | 研发卡片与逐卡状态（含"部分"的原因） |
| [v3/GAPS.md](v3/GAPS.md) | 未实现清单，按指令章节归类 |
| [v3/BLOCKERS.md](v3/BLOCKERS.md) | 外部条件阻塞与探测证据 |
| [v3/CHANGELOG.md](v3/CHANGELOG.md) | 逐轮记录：改了什么、为什么、哪条测试是判决书 |
| [v3/STATE.md](v3/STATE.md) | 当前真实状态与复现入口 |
| [v3/docs/COMPETITION.md](v3/docs/COMPETITION.md) | 参赛材料：技术贡献、演示脚本、**不主张清单** |
| [v3/docs/RAG-EVAL.md](v3/docs/RAG-EVAL.md) | 检索评估（构造语料，含口径限制） |
| [v3/docs/E2E-DEMO.md](v3/docs/E2E-DEMO.md) | 端到端演示转录 |
| [v3/THIRD_PARTY_NOTICES.md](v3/THIRD_PARTY_NOTICES.md) | 第三方依赖与数据许可 |

## 8. 旧版与许可

```bash
git checkout legacy-v2-final     # V3 收口前的最后一个 legacy 提交；历史未重写
```

代码许可见 [LICENSE](LICENSE)；第三方依赖与数据许可见
[v3/THIRD_PARTY_NOTICES.md](v3/THIRD_PARTY_NOTICES.md)。
AutoDock Vina 为 Apache-2.0，Open Babel 为 GPL-2.0（独立进程调用，不静态链接），
PLIP 为 GPL-2.0（同上），torch/PyG 为 BSD-3/MIT。科研数据库的授权范围由各自来源决定。
