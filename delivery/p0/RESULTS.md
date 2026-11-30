# 药尘光 V3.0 首轮研发交付

先读 START.md。运行 python restore.py 后，workstation/v3 内有源码、历史审计、25 项验收台账与实际日志。恢复工具在新目录操作，首次恢复不需要访问 GitHub。计算依赖与可选本地大模型需另外安装。交付包内部的 delivery.json 给出本轮代码的确切提交与每个文件的 SHA-256。

| 入口 | 用途 |
|---|---|
| cases/gancao-t2d.zip | 8 个原始来源、成分与靶点映射、42 个交集基因、参考分子、报告及待审核实验建议 |
| cases/egfr-scaffold-rf.zip | EGFR 随机森林、原始活动数据、逐分子骨架分组和预测、可移植模型与报告 |
| workstation/v3/ACCEPTANCE.md | 每项 P0 当前达到的范围和未完成部分 |
| workstation/v3/evidence/ | 原始测试输出、版本与源文件清单、许可元数据和端到端记录 |
| history/ | 完整可恢复的 V3 工作分支及 Pharm 历史基线。Pharm 的解耦提交同时保留为源码补丁 |

本轮归档的审批属于工程验收。项目内可复核主案例与模型结果。对外发布数据或申报前，请核对 THIRD_PARTY_NOTICES.md 和 ORIGINALITY.md。
