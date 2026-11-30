# V3.0 P0 首轮

## V3.0 阶段性集成

本次集成引入独立的 Legacy 与 V3 CI，保留四阶段祖先提交。依赖特批仅适用于 #5、指定仓库与分支、稳定基准和单一文件 `v3/requirements.txt`，内容固定为 Git Blob `c4c2ee01cef2a728ff4c0a1f87c07ce558b453fa`。专项依据为 [PR #6](https://github.com/d7ftjy8n4j-cell/aidd-platform/pull/6)。

**回滚流程。** 从最新 `origin/master` 建立回滚分支，核对 `v3.0-integration.1` 指向的普通合并提交及第一父提交 `6ca5af35ab3ad45343455cffde02f8dffe637e75`，执行 `git revert -m 1 v3.0-integration.1`。通过独立回滚 PR 审核受保护文件的删除、回归测试和 Streamlit 健康检查后再合入。后续已有其他变更时审查反向补丁和冲突。该流程保留原提交、标签和备份；本次依赖特批不适用于回滚 PR。


首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

2026-11-30：建立双库基线、环境清单和审计。Pharm 数据获取移出 UI 缓存；AIDD 公共模块按需导入。实现本地科研工作台、结构化计划、审核、任务状态、取消和重提、来源归档与复算。新增甘草/糖尿病与 EGFR 参考分析、独立 EGFR 骨架留出训练路线。加入了范围遗漏防护，保留早期模型误选与工具调用失败记录。
