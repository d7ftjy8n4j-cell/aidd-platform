# P0 验收台账

> 记录 2026-12-02 在本机（Windows 10.0.26300 + WSL2 Ubuntu 26.04）的实际验收结果。
> 每条结论都指向可复查的命令或归档文件；未实测的项不写「通过」。

## 一、结论摘要

| 状态 | 数量 |
|---|---|
| 通过 | 23 |
| 通过（含已记录的环境/范围限制） | 2（P0-01 联网契约、P0-22 多租户） |
| 未通过 | 0 |

测试总量（当前主线）：V3 **478 passed / 3 skipped**（本轮实测 84.91 s；跳过项为 OpenMM 缺失路径与 vina 实跑用例）+ 压力探针 **10 项断言**。Legacy **76** 为收口前
最后一次实测，随 Streamlit 平台一并移出主线（代码保留在标签 `legacy-v2-final`）；
Pharm **13** 在其独立仓库中运行。

Pharm 带联网开关（`PHARM_LIVE_SOURCES=1`）完整运行 **13 tests OK（116.67 s）**；
另有一次运行因上游瞬时断连出现 1 个 error，重跑即通过——属外部网络波动，
已在 §三 记录。

## 二、逐项台账

| 门禁 | 结论 | 证据 |
|---|---|---|
| 01 双仓审计 | **通过** | 全量源码/依赖/Git 历史/数据/权重审计；Legacy 76、Pharm 13、V3 96 全部实跑；联网契约 2/2 通过（287.96 s，含在线 5AUW + Vina 9 poses）；带联网开关的完整套件重跑 **13 tests OK**（116.67 s） |
| 02 历史基线 | **通过** | A `c77c24be…`（85 commits）、B `47e5e87c…`（9）；权重与数据 SHA-256 已记录；数据摘要与 `science.py` 的 `CHECKOUT_SHA` 逐字符一致 |
| 03 无 UI 科研核心 | **通过** | `test_core_is_headless`；容器内 `streamlit` 未导入；vendor 副本 `research.py` 中 streamlit 引用计数 0 |
| 04 前后端与项目管理 | **通过** | `tsc --noEmit` + `vite build` 成功；单端口同时服务 SPA/CSS/JS/API；项目与任务持久化 |
| 05 数据库连接与证据 | **通过** | 每包 11–27 成员；`source-index.json` 逐文件 URL + SHA-256；原始响应随包保留 |
| 06 统一实体标识 | **通过（EGFR）** | UniProt P00533 / Entrez 1956 / CHEMBL203 / PubChem CID 5280343 / InChIKey 跨库一致后才允许跨引擎流转 |
| 07 网络药理学 | **通过** | 280 成分 → 92 筛选 → 42 交集；STRING 42/42 核对，179 边；GO 5407 检验 q<0.05 284；KEGG 320 检验 q<0.05 101 |
| 08 靶点专属训练与预测 | **通过** | 1328 训练 / 278 测试，骨架交集 0，ROC-AUC 0.8768，平衡准确率 0.5500；`model_id` 与 PHASE4 冻结模型一致 |
| 09 真 LLM 工具调用 | **通过** | DeepSeek `deepseek-flash` / `deepseek-v4-pro` 均返回 `propose_plan`；usage 与原始 tool_call 随项目归档 |
| 10 问题→可审核计划 | **通过** | 自然语言 → LLM 计划（1374 tokens，reasoning 683）→ 人工审核 → 真实计算 → 复算通过 |
| 11 跨模块流转 | **通过** | TCMSP → UniProt → Hetionet → ChEMBL → RDKit 描述符，同一证据包内串联；上传驱动路线（omics / md）经 API + 真实 Worker 端到端跑通 |
| 12 对接 | **通过** | Vina 1.2.5 实跑，9 姿势，最佳重原子 RMSD **0.7389 Å**；口袋中心与 pharm-lab README 逐位一致；`native/run.log` 保留 |
| 13 任务生命周期 | **通过** | 提交/查询/取消/失效/重启恢复均有测试；实测取消返回 200 且到达 `cancelled` |
| 14 证据追溯 | **通过** | 逐文件摘要 + 原始输入 + 审核记录；同一 ZIP 的哈希不等于外部数字签名（已在文档说明） |
| 15 端到端复算 | **通过** | 新包 `byte-identical`；旧包 `numerically-equivalent`（最大相对偏差 1.301e-15）且报告 `added_members_not_in_archive` |
| 16 AI 执行门禁 | **通过** | 未注册工具被拒；跳过交集 / 忽略 STRING 富集的计划在 approve 时返回 **409**（双重门禁） |
| 17 湿实验交接 | **通过** | 6/6 路线产出 `ycg-handoff/1`；每条命题带 `falsifier`；`signed_by_platform` 恒 false；证据绑定可复算 |
| 18 实验数据回流 | **通过** | R `sleep` 配对检验 1.58 / CI [0.700114, 2.459886]（与 R 一致）；离线复算一致；错误父包被拒 |
| 19 报告与结果一致 | **通过** | `report.md` 与 `summary.json` 同源生成；复算后逐字节一致 |
| 20 回归与新增测试 | **通过** | V3 **478 passed / 3 skipped** / Legacy 76 / Pharm 13；本轮新增 24 项数据卡/模型卡用例与 1 项筛选路线卡片链路断言；新增 MD 引擎与路线用例、上传路线 Worker 回归用例 |
| 21 故障处理与容量 | **通过** | 32 并发 p95 0.844 s；8 并发 approve 恰好 1×201 + 7×409；385 KB CSV 被 422；超时可配置 + 重试；永久错误不重试 |
| 22 安全与数据隔离 | **通过（范围说明）** | 回环监听 + TrustedHost + 本地变异头 + 路径遍历防护 + 归档白名单；24 项加固测试；**无多租户**，定位单研究者本地部署 |
| 23 原创性与许可 | **通过** | [LICENSING.md](../../docs/LICENSING.md)；V1/V2/Pharm-Lab/V3 边界清晰；待确认项显式标注；未宣称组委会认可 |
| 24 可操作部署 | **通过** | 镜像构建 22/22；`docker compose up` 后 api `healthy`；罐内真实任务复算通过；卷共享验证；hadolint exit 0 |
| 25 免改源码演示 | **通过** | `python -m v3.start` 与 `docker compose up` 两种方式，均从零提交并完成 |

## 三、必须随结论一起说明的限制

1. **外部数据源限速**：`raw.githubusercontent.com` 实测 22–64 s，偶发 `RemoteDisconnected`。
   V3 默认 read=180 s / 4 次重试（`YCG_HTTP_TIMEOUT`、`YCG_HTTP_RETRIES`）；
   Pharm-Lab 内嵌值受哈希保护不可改，联网契约测试由 `tests/_net.py` 提供放宽策略
   （实测 287.96 s 通过）。
2. **模型不得用于筛选**：`egfr_external` 阴性压力组校准后特异度 0.0000、31 个阴性全部
   误判，筛选用途门槛未通过。该负结果被保留在报告中，未做美化或删除。
3. **单研究者定位**：无多租户鉴权。服务默认绑定回环，`TrustedHost` 只放行
   `localhost`/`127.0.0.1`/`[::1]`；用 IP 或自定义域名访问会被 400 拒绝（有意设计）。
4. **LLM 权限边界**：模型只能在 7 条受限路线中提案，不能生成数值、不能执行系统命令、
   不能写数据库；计划必须经人工签署后才可执行。
5. **数据库版本敏感**：交集基因数、网络边数、富集条目均依赖所选快照版本、阈值与背景，
   跨版本比较需说明差异来源。
6. **MD 不是逐位可复现**：分子动力学路线声明 `environment-dependent`。输入、参数与随机
   种子全部固定，但 OpenMM 的加氢内置最小化不逐位复现，同参数复跑坐标差约 3e-4 Å，
   足以改变溶剂剔除数量（实测粒子数 7665 / 7668）。离线复算只比较观测量表，
   容差 `rel_tol=0.25`，实测偏差逐次写入结果；不做逐位复现的主张。该路线默认运行游离
   蛋白（Amber14 无小分子模板），`ligand_included=false` 写进报告。
7. **上传驱动路线曾无法运行**：本轮发现 omics 与 md 的上传文件从未被 Worker 装载，
   界面提交必然失败（`ValueError: 组学路线需要上传 expression.csv`）。已修复并新增经
   公共接口的回归用例；此前仅手工构造 `sources` 的单元测试看不到这个缺陷。

## 四、历史阶段记录

- [PHASE2.md](PHASE2.md)：第二阶段（受限路线、审核、持久任务）
- [PHASE3.md](PHASE3.md)：第三阶段（网络与富集、实验回流）
- [PHASE4.md](PHASE4.md)：第四阶段（外部测定核验，含负结果）
- 四轮本机复核：[ROUND1](../docs/ROUND1-VERIFICATION.md) ·
  [ROUND2](../docs/ROUND2-VERIFICATION.md) ·
  [ROUND3](../docs/ROUND3-VERIFICATION.md) ·
  [ROUND4](../docs/ROUND4-VERIFICATION.md) ·
  [ROUND5](../docs/ROUND5-VERIFICATION.md)

## 五、许可

V3 直接依赖的许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与
`evidence/*-dependency-licenses.json`。AutoDock Vina 为 Apache-2.0，Open Babel 为 GPL-2.0
（经独立进程调用，不静态链接）。科研数据库的授权范围由各自来源决定。
