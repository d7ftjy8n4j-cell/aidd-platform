# 当前架构与数据契约

> 更新于 2026-12-02。历史阶段说明见 [PHASE2.md](PHASE2.md)、[PHASE3.md](PHASE3.md)、
> [PHASE4.md](PHASE4.md)；运行与测试方式见 [STATE.md](STATE.md)。

## 1. 分层

```
Windows / Linux 主机
├── frontend/            React + TS + Vite（构建产物由 API 同源托管）
├── v3/api.py            FastAPI：只做校验、编排、取证；不做科研计算
├── v3/worker.py         单 Worker（文件锁 + one_active 唯一索引）
├── v3/science.py        路线调度 + 上游取数（超时/重试可配置）
├── v3/{network,model,egfr_validation,redocking,feedback}.py
├── v3/handoff.py        湿实验交接契约（ycg-handoff/1）
├── v3/replay_compare.py 分级复算判定
├── v3/archive.py        内容寻址归档 + 离线复算
├── v3/store.py          SQLite：projects / tasks / events / structures / feedback
└── v3/vendor/pharm-lab  固定 commit + UI 解耦补丁（bootstrap 校验哈希）
```

**核心约束**：`v3/` 不导入 `streamlit`（`test_core_is_headless` 断言）；
`app.py`/`pages/` 不导入 `v3`。两者的依赖清单相互独立。

## 2. 一次科研运行的时序

1. `POST /api/projects` → `planner.propose()` 调 LLM，只注册 `propose_plan` 一个工具，
   参数受 Pydantic `Plan` 校验（`extra="forbid"`）。原始响应、请求体、usage 一并留存。
2. `route_issue()` 做**语义核对**：若问题明确要求交集或 STRING/富集，而所选路线会跳过，
   则记录 `review_issue`。
3. `POST /api/projects/{key}/approve` → 再次执行 `route_issue()`，**冲突则 409 拒绝**；
   通过后写 `tasks` 并排队（`one_active` 唯一索引保证单项目单活跃任务）。
4. Worker 领取 → 分阶段 `progress()` 更新（每次更新同时校验任务仍为 `running`，
   被取消即抛 `Cancelled` 在阶段边界中止）。
5. 结果写入临时 ZIP → `archive.verify()` **重新跑一遍计算并比对** → 通过后原子改名。
6. 任一步失败 → `failed` + 可读原因；Worker 崩溃 → 遗留 `running` 在重启时标记为中断。

## 3. 九条路线

| 路线 | 输入 | 主要产物 |
|---|---|---|
| `network` | 甘草快照、DOID:9352、STRING v12、Enrichr 两库 | 交集、边表、中心性排名、富集全表（含零命中） |
| `herb_disease` | 上述 + ChEMBL + PubChem | 成分/靶点/疾病映射审计、交集、EGFR 跨库核对、描述符 |
| `target` | ChEMBL CHEMBL50、PubChem CID 5280343 | 身份核对、12 描述符、参考证据 |
| `egfr_rf` | 仓库内 ChEMBL IC50 快照 | 可移植 JSON 树模型、逐行划分、样本外指标 |
| `egfr_external` | 11 项测定快照 | 校准后指标、适用域覆盖、门槛判定 |
| `screen` | 候选库快照（CSV / SMILES 行） | 打分表、适用域、Lipinski、配额多样性候选清单 |
| `redock` | RCSB 5AUW、PubChem 3D SDF、RCSB ligand | 姿势、晶体坐标系 RMSD、Vina 日志 |
| `literature` | Europe PMC 题录（可换检索词） | 引用表（PMID/DOI/声明类型/证据等级）、检索报告 |
| `omics` | 上传的表达矩阵与样本分组表 | QC 报告、PCA 坐标、差异表达表、火山图与热图、靶点交叉 |

## 4. 数据契约

| 对象 | 标识 | 校验 |
|---|---|---|
| 项目 / 任务 / 实验 | 服务端 UUID | 审核者、时间、原提案与批准计划分开保存 |
| 化合物 | CID / ChEMBL ID / InChIKey | 完整 InChIKey 相等才认定同一结构 |
| 靶点 | UniProt / Entrez / ChEMBL Target | 物种、组分类型、tax_id 同时核对 |
| 结构 | PDB ID + 链 + 配体 ID | 分辨率、链选择、参考分子几何 |
| 描述符 | `DESCRIPTOR_NAMES` 有序向量 | 顺序与模型卡 `features` 必须逐项相等，否则拒绝预测 |
| 模型 | `model_id` = `model.json` 的 SHA-256 | 绑定 target/endpoint/features，跨靶点使用直接报错 |

## 5. 证据与复算

- `sources/` 保存**原始字节**；`source-index.json` 记录 URL、方法、参数、抓取时间与 SHA-256。
- `manifest.json` 记录每个成员的摘要、依赖版本与**实现文件哈希**。
- 复算按成员分级：`byte-identical` / `numerically-equivalent`（上报最大相对偏差）/
  `divergent` / `uncomparable`。结构、字符串、整数或超容差差异**一律失败**。
- 归档只比较其**声明**的成员；当前代码多产出的成员报告为
  `added_members_not_in_archive`，避免新增产物使历史包失效。

## 6. 湿实验交接

`handoff.json`（`ycg-handoff/1`）要求：每条命题带 `falsifier` 与 `supported_by`；
`evidence_bindings` 绑定全部被引用文件的 SHA-256；`signature.signed_by_platform` 恒为
`false`；引用不存在的证据文件直接拒绝。测试断言交接文本**不含**剂量/样本量等方案要素。

## 7. 边界与安全

- 服务默认绑定回环；`TrustedHostMiddleware` 只放行 `localhost` / `127.0.0.1` / `[::1]`。
- 变更请求需 `X-YCG-Action: local` 且非 `Sec-Fetch-Site: cross-site`。
- 归档成员白名单（≤50 个、单文件 ≤35 MB、总计 ≤100 MB、禁止重名）。
- LLM 只能提案；未注册工具、多余字段、越界参数均被拒。
- 容器内以非 root（uid 10001）运行。

## 8. 未实现（后续服务化）

PostgreSQL / 对象存储 / GPU 分队列、多租户鉴权、节点式工作流编辑器、组学与 RAG 模块、
文献检索与多智能体角色化、实验数据多类型导入。
