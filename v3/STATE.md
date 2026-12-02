# 当前状态

## 概览

V3.0（YCG Research Studio）是 FastAPI + React 的科研工作站，与根目录的 Legacy Streamlit
教学平台并存于同一仓库但**互不依赖**：`v3/` 不导入 `streamlit`，`app.py`/`pages/`
不导入 `v3`。两者的依赖清单分别是 `v3/requirements.txt` 与 `requirements.txt`。

历史阶段记录见 [PHASE2.md](PHASE2.md)、[PHASE3.md](PHASE3.md)、[PHASE4.md](PHASE4.md)；
验收台账与证据见 [ACCEPTANCE.md](ACCEPTANCE.md)。

## 环境（实测）

| 组件 | 版本 | 说明 |
|---|---|---|
| Python（V3） | **3.12** | `numpy==2.5.5` 要求 ≥3.12，3.11 无法安装 |
| Python（Legacy） | 3.11 | `requirements.txt` + torch 2.5.1+cpu |
| Node（前端） | 22 / 26 | `v3/frontend`，`npm ci && npm run build` |
| AutoDock Vina | 1.2.5 | 仅 `redock` 路线需要；置于 PATH |
| Open Babel | 3.2.1 | 结构制备；`obabel` 在 PATH |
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

## 容器化

```bash
docker compose up --build              # api + worker，共享 studio-data 卷
```

镜像内 `python -m v3.bootstrap` 在构建期执行，哈希校验失败即构建失败。

## 七个研究路线

| 路线 | 内容 | 外部依赖 |
|---|---|---|
| `network` | 甘草×DOID:9352 交集 → STRING v12 → GO/KEGG + 分库 BH | TCMSP 快照、UniProt、Hetionet、STRING、Enrichr |
| `herb_disease` | 成分筛选 → 靶点映射 → 疾病交集 → EGFR 跨库核对 | 同上 + ChEMBL + PubChem |
| `target` | EGFR 身份核查 + CHEMBL50 参考物描述符 | ChEMBL、PubChem |
| `egfr_rf` | 骨架留出随机森林训练与导出 | 仓库内 ChEMBL 快照 |
| `screen` | **批量筛选**：训练 → 排除训练重叠 → 打分 → 适用域 + Lipinski → 候选清单（可选骨架配额排序） | 仓库内 10203 条候选快照（无网络） |
| `egfr_external` | 冻结模型的外部测定核验（含负结果） | 11 项 ChEMBL 测定快照 |
| `redock` | DAPK1 5AUW × 槲皮素参考重对接 | RCSB、PubChem、Vina、Open Babel |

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
python -m pytest v3/tests -q                       # 124 passed

# Legacy AIDD（需 dev-requirements + torch）
python -m pytest tests/ -q                         # 75 passed, 1 skipped

# Pharm-Lab（需 matplotlib-venn / pyvis）
cd ../pharm-lab && python -m unittest discover -s tests   # 13 tests, skipped=2

# 压力/容量（需运行中的服务）
python v3/tests/stress_probe.py http://127.0.0.1:8000
```

`tests/test_task_runtime.py` 在 Windows 跳过一项（无 POSIX SIGTERM）。

## 已知限制

1. **外部数据源限速**：`raw.githubusercontent.com` 实测可达但可能 22–64 s，偶发
   `RemoteDisconnected`。V3 侧默认 read=180 s、4 次重试，可由 `YCG_HTTP_TIMEOUT` /
   `YCG_HTTP_RETRIES` 调整；Pharm-Lab 内嵌值受哈希保护不可改，其联网契约测试另有
   `tests/_net.py` 提供放宽策略。
2. **单研究者定位**：无多租户鉴权；服务默认回环监听。
3. **模型筛选用途未通过**：`egfr_external` 在阴性压力组校准后特异度 0，见
   [PHASE4.md](PHASE4.md)。该负结果被保留，未做美化。
4. **对话式编排**：LLM 仅在 7 条受限路线中选择，不生成数值、不执行系统命令。

## 下一阶段

见 [ROADMAP.md](ROADMAP.md)。当前优先：候选分子批量筛选路线、论文级图表导出、
多用户鉴权评估。
