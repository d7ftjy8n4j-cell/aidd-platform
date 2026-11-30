# 风险登记

| 风险 | 已有证据 / 如何复查 | 当前处理与剩余影响 |
|---|---|---|
| 随机划分指标掩盖域外失效 | 阅读 artifacts/external_validation_metrics.json、docs/MODEL_CARD.md 与本轮 model_membership.csv | 分列历史跨快照与本轮骨架留出。报告同时列 AUC、平衡准确率；新模型不外推其他靶点 |
| 数据、部署模型不同版本 | 比较基线 sha256、模型卡与 sklearn 加载警告 | 旧模型只在隔离环境回归。V3 不加载上传的 pickle |
| 生物学解释过度 | 查看主包 drug_mapping、disease_mapping、reference.json | 药材关联、数据库 IC50、计算描述符分开；参考物的活性不能推出药材治疗效应 |
| LLM 遗漏研究步骤 | 查看主包 review.json 的 proposal 与 approved_plan | 明示原计划，保留审核修改；显式甘草与糖尿病问题的单靶点路线会被拒绝 |
| 离线包被篡改、原始记录缺失 | 修改副本的结果字节后运行 v3.archive；测试中以小夹具验证 | 成员、原始摘要与结果字节均核对。自描述 ZIP 无外部身份签名，发布时需另存包摘要 |
| 第三方公开再分发 | Pharm 根目录未见 LICENSE；TCMSP 为第三方摘要文件 | 当前按项目内复算使用，公开部署与竞赛发布前核实条款 |
| 本机进程和磁盘故障 | tests/test_studio.py 的 Worker 重启、失败与取消用例 | 记录失败后重新提交；不支持跨机器续算。当前回环写保护不提供多用户身份 |
