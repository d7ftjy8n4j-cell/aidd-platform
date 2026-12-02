# 风险登记

> 更新于 2026-12-02。每行给出复查方式与当前处置；「剩余影响」是仍存在、未被消除的部分。

| 风险 | 复查方式 | 当前处置与剩余影响 |
|---|---|---|
| 随机划分指标掩盖域外失效 | 读 `PHASE4.md`、`tables/model_membership.csv`、`egfr-external.zip` 的 `summary.json` | 分列骨架留出与外部测定；报告同时给 AUC、平衡准确率、特异度。外部核验**未通过**（阴性组特异度 0），已保留负结果。新模型不外推到其他靶点 |
| 数据与部署模型版本漂移 | 比较 `_baseline/BASELINE-RAW.md` 的摘要、`manifest.json` 的实现哈希、sklearn 加载告警 | 旧模型只在隔离环境回归；V3 不加载上传的 pickle；`model_id` 即 `model.json` 的 SHA-256 |
| 生物学解释过度 | 查 `tables/{drug,disease}_mapping.csv`、`reference.json`、`report.md` | 药材关联、数据库 IC50、计算描述符分开陈述；参考物活性不推药材疗效 |
| LLM 遗漏或越权 | 查 `review.json` 的 `proposal` 与 `approved_plan`；跑 `test_plan_cannot_drop_explicit_intersection` | 原计划与批准计划分开保存；跳过交集或忽略富集的计划在 approve 时 **409**；未注册工具被拒 |
| 推理模型预算不足被误判为不支持工具 | 见 `planner.py` 的 `finish_reason=length` 分支 | 已可配置预算（默认 1600）并区分三类失败；剩余影响：极长问题仍可能耗尽预算，需调 `YCG_LLM_MAX_TOKENS` |
| 外部数据源限速/断连 | 复现：直接 `curl raw.githubusercontent.com`；看 `fetch_source` 的错误文本 | V3 默认 read=180 s、4 次退避重试；永久错误不重试不包装；Pharm 内嵌值受哈希保护，联网测试经 `tests/_net.py` 放宽。剩余影响：极端网络下联网契约仍可能失败 |
| 离线包被篡改或原始记录缺失 | 修改副本字节后运行 `python -m v3.archive`；`test_hardening.py` 有夹具 | 成员、来源摘要、结果字节、重复成员、容量上限全覆盖。剩余影响：ZIP 自描述，无外部数字签名，发布时须另存包摘要 |
| 新增产物使历史科研包失效 | 用旧 `phase4/egfr-external.zip` 复算 | 已改为只比较归档声明成员，多余成员报 `added_members_not_in_archive`。剩余影响：声明成员被删除或改名仍会失败（有意） |
| 跨平台浮点差异破坏复算 | 在两台不同 OS 上复算同一包 | 分级判定：`numerically-equivalent` 必须上报最大相对偏差（实测 1.301e-15）。剩余影响：不承诺跨平台字节一致 |
| 并发提交导致重复执行 | `stress_probe.py` 的 8 并发 approve | `one_active` 唯一索引 + 文件锁；实测恰好 1×201 + 7×409 |
| 第三方再分发授权 | 见 [LICENSING.md](../../docs/LICENSING.md) | 项目负责人已确认 Pharm-Lab 与 TCMSP 快照可作科研与竞赛用途；**待确认**：TCMSP 原始库条款、KEGG 商业使用 |
| 容器镜像内容漂移 | `docker images` + 罐内 `CORE_HASHES` 校验 | 构建期 `v3.bootstrap` 失败即构建失败；非 root 运行。剩余影响：apt 版本未固定（已说明理由），基础镜像 tag 跟随 `3.12-slim` |
| 本机进程与磁盘故障 | `tests/test_studio.py` 的 Worker 重启/失败/取消用例 | 失败可重提；重启将遗留 `running` 标为中断。剩余影响：不支持跨机器续算 |
| 多用户下的越权访问 | `test_hardening.py` 的主机/变异/路径用例 | 当前定位单研究者本地部署：回环监听 + TrustedHost + 本地变异头。剩余影响：**无多租户身份与配额**，不可直接公网多用户开放 |
