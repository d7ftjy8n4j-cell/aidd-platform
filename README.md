# 药尘光 V3.0 · YCG Research Studio

人工智能驱动的全流程药学科研工作站。FastAPI 后端 + React 前端 + 独立 Worker，
科研计算核心不依赖 Streamlit，所有关键结果绑定原始数据、软件版本与 SHA-256，
可离线复算。

> 本仓库自 V3 收口起只包含 V3.0。V1.0 / V2.0 的 Streamlit 教学平台已从主线移除，
> 旧代码完整保留在 Git 历史与标签 `legacy-v2-final` 中，可随时检出。

## 能做什么（均有实跑证据）

| 路线 | 内容 | 关键结果 |
|---|---|---|
| `network` | 甘草 × 2 型糖尿病交集 → STRING v12 → GO/KEGG（分库 BH） | 42 交集、179 边、GO q<0.05 284、KEGG 101 |
| `herb_disease` | 成分 → 靶点 → 疾病 → EGFR 跨库核对 | 12 描述符与 PubChem InChIKey 逐项一致 |
| `target` | EGFR 身份核查 + CHEMBL50 参考物 | 多库标识一致后才允许跨引擎流转 |
| `egfr_rf` | 骨架留出随机森林训练与导出 | 1328 训练 / 278 测试，骨架交集 0，ROC-AUC 0.8768 |
| `screen` | 真实候选库批量筛选 | 10203 条 → 排除 1606 条训练重叠 → 适用域 81.8% → Lipinski → 候选清单（骨架配额排序） |
| `egfr_external` | 冻结模型独立测定核验 | 11 项测定；**阴性压力组特异度 0.0000，筛选用途未通过**（负结果保留） |
| `redock` | DAPK1 5AUW × 槲皮素参考重对接 | Vina 1.2.5，9 姿势，最佳重原子 RMSD **0.7389 Å** |
| `literature` | Europe PMC 题录检索与引用核验 | 逐条 PMID/DOI 对照本次响应；**只取题录与摘要，未获取全文** |

- **AI 只能提案**：LLM（DeepSeek / 本地 llama.cpp）只注册 `propose_plan` 一个工具，
  参数受 Pydantic `extra="forbid"` 校验；跳过交集或忽略富集的计划在审核时返回 **409**。
- **湿实验交接**：每条命题带 `falsifier` 与证据绑定，`signed_by_platform` 恒为 `false`。
- **分级复算**：`byte-identical` / `numerically-equivalent`（上报最大相对偏差）/ `divergent` / `uncomparable`。

完整 25 条 P0 门禁的逐项证据见 [v3/ACCEPTANCE.md](v3/ACCEPTANCE.md)。

## 快速开始

### 源码运行

```bash
conda create -n ycg-v3 python=3.12 -y && conda activate ycg-v3
pip install -r v3/requirements.txt
python -m v3.bootstrap                 # 克隆固定版本 Pharm-Lab 并校验哈希

cd v3/frontend && npm ci && npm run build && cd ../..
python -m v3.start --port 8000         # → http://localhost:8000
```

### 容器

```bash
docker compose up --build              # api + worker，共享 studio-data 卷
```

两者都从零开始：新建研究问题 → 生成或手拟计划 → 人工审核 → Worker 计算 →
归档 → 下载科研包。服务默认只监听回环地址。

`redock` 路线另需 PATH 中有 `vina`（1.2.5）与 `obabel`（3.2.1）；
其余路线离线可复算。

## 架构

```
frontend/        React 19 + TypeScript + Vite（同源托管）
v3/api.py        FastAPI：校验、编排、取证，不做科研计算
v3/worker.py     单 Worker（文件锁 + one_active 唯一索引）
v3/science.py    路线调度与上游取数（超时/重试可配）
v3/{network,model,egfr_validation,redocking,feedback,screen}.py
v3/handoff.py    湿实验交接契约（ycg-handoff/1）
v3/archive.py    内容寻址归档 + 离线复算
v3/store.py      SQLite：projects / tasks / events / structures / feedback
utils/teach_lab.py  纯描述符计算（V3 唯一保留的旧版计算代码，无 UI 依赖）
data/raw/        ChEMBL 活性快照与候选库（SHA-256 固定）
```

`v3/` 不导入 `streamlit`（`test_core_is_headless` 断言），前端只通过 HTTP 访问后端。

## 测试

```bash
python -m pytest v3/tests -q                       # 307 passed, 2 skipped
python v3/tests/stress_probe.py http://127.0.0.1:8000   # 需运行中的服务
```

## 已知限制（随结论一起读）

1. **模型筛选用途未通过**：`egfr_external` 校准后特异度 0，31 个阴性全部误判。
   分数只是排序信号，不是活性预测，更不是疗效结论。
2. **无真实湿实验数据**：`feedback` 用公开数据做方法核验，配对检验与 R 一致；
   真实实验数据待研究者提供。
3. **单研究者定位**：无多租户鉴权；服务绑定回环，`TrustedHost` 只放行 localhost。
4. **外部数据源限速**：`raw.githubusercontent.com` 偶发 22–64 s，可用
   `YCG_HTTP_TIMEOUT` / `YCG_HTTP_RETRIES` 调整。
5. **数据库版本敏感**：交集数、边数、富集条目依赖快照版本、阈值与背景，
   跨版本比较须说明差异来源。

## 旧版

V1.0（2026-04-14）与 V2.0（2026-10-19）的 Streamlit 教学平台不在主线。
需要查阅或复现旧版时：

```bash
git checkout legacy-v2-final
```

该标签指向 V3 收口前的最后一个 legacy 提交；仓库历史未重写。

## 许可

代码许可见 [LICENSE](LICENSE)；第三方依赖与数据许可见
[v3/THIRD_PARTY_NOTICES.md](v3/THIRD_PARTY_NOTICES.md) 与 `v3/evidence/*-dependency-licenses.json`。
AutoDock Vina 为 Apache-2.0，Open Babel 为 GPL-2.0（独立进程调用，不静态链接）。
科研数据库的授权范围由各自来源决定。
