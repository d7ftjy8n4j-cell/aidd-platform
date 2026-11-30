# 任务与验收记录

首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

均为 P0。每项任务按实际执行证据收口。

| ID | 目标与涉及文件 | 实施与验收命令 | 实际结果、限制及依赖 |
|---|---|---|---|
| P0-B01 | 固定两仓基线，BASELINE、evidence/*.sha256 | git ls-remote --symref、git clone、git worktree add、git bundle verify；逐跟踪文件 sha256sum | 已核对 Git 内资产，开发者本机未跟踪资产未知 |
| P0-A01 | 审计现有功能，AUDIT、FEATURE_MATRIX、RISK_REGISTER | 解析所有 Python 的 AST，检查数据列、历史、CI，独立运行历史测试 | AIDD 76 项；Pharm 13 项含在线；复杂旧引擎待逐一科研验收 |
| P0-C01 | 移出核心的 UI 依赖，utils/__init__.py、Pharm lab/research.py、lab/workflow.py | python -m pytest -q tests；PHARM_LIVE_SOURCES=1 python -m unittest discover -s tests -v | 旧调用回归通过；V3 环境可独立计算 |
| P0-S01 | 统一研究输入和证据输出，v3/science.py、archive.py | python -m v3.demo herb_disease case.zip --method llm；python -m v3.archive case.zip | 真实主案例、8 个来源、8 个复算输出；仍需人工确认研究解释 |
| P0-Q01 | 审核、持久化、取消与失败恢复，v3/planner.py、store.py、worker.py、api.py | python -m pytest -q v3/tests | 12 项通过；单用户本机。模型服务缺失时可明确选人工计划 |
| P0-M01 | EGFR 专属训练与留出复算，v3/model.py | python -m v3.demo egfr_rf model.zip；python -m v3.archive model.zip | 导出权重、分组和留出预测，限定 CHEMBL203；未来需跨 assay 验证 |
| P0-W01 | 网页工作台，v3/frontend、v3/start.py | npm ci；npm run build；python -m v3.start | React 编译与生产构建通过；端到端证据见 evidence |
| P0-N01 | 后续接入 Vina、全流程 PPI/富集及实验数据回流 | 与旧 replay 和 Vina 实跑比较；导入带样本元数据的真实湿实验文件 | 尚未通过 V3 验收；需要可追溯结构、口袋、对照和真实测量 |
