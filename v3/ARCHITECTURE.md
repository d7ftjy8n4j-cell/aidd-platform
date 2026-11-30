# 当前架构与数据契约

首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

React + TypeScript 页面经同源 FastAPI 创建项目。planner.propose 只注册 propose_plan，按 Pydantic 校验 route/rationale。初始提案、模型返回的工具调用、请求及实际审核计划分开保存。研究者可手动拟定计划。科研运行只有审核 API 可以排队，单用户本机模式的审核名属于自报身份。

SQLite 保存 projects、tasks、events。独立 Worker 使用文件锁串行消费，状态由 queued 到 running 再到 complete / failed / cancelled。运行中取消在阶段边界生效。进程重启将遗留 running 标识为中断，用户可重新审核提交。成功条件包含离线重算；临时 ZIP 完成并校验后原子改名。

| 对象 | 标识与输入 | 输出与校验 |
|---|---|---|
| 项目、任务、实验 | 服务端 UUID；问题、原提案、审核者与时间 | review.json、持久事件记录 |
| 药材 / 疾病 | 固定甘草快照、DOID:9352，人类蛋白映射 | 原始成分表、成分与疾病靶点审计、交集 |
| 靶点与参考物 | 人类 P00533 / CHEMBL203；CHEMBL50 / CID 5280343 | 物种、组分、端点、单位与完整结构键核对；12 个描述符 |
| RF | 固定 IC50 快照、有序特征、种子 42、骨架分组 | 可移植 JSON 树模型、训练范围、逐行划分及样本外预测；权重摘要即模型 ID |
| 文件和证据 | SHA-256 内容标识；sources 保留原始字节，source-index 记录时间/请求 | manifest 列举每个文件、算法摘要与依赖版本。handoff 用 reference.json 摘要链接实验问题 |

API 路径与字段见运行中的 /docs 和 /openapi.json。主入口 python -m v3.start 同时监管 API 和 Worker，也可分别启动。开发界面可用 Vite 的 /api 代理。当前部署范围为受信任单用户电脑的回环地址。PostgreSQL、身份鉴别、多租户授权、GPU 分队列、外部对象存储属于后续服务化工作。
