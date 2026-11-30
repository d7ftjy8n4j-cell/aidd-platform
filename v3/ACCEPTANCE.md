# P0 验收台账

## V3.0 阶段性集成

[双环境预合并 CI](https://github.com/d7ftjy8n4j-cell/aidd-platform/actions/runs/46440362547) 已完成 Ubuntu 上 Python 3.11 的 76 项旧版测试与 Streamlit 健康检查，以及 Python 3.12 的 34 项 V3 测试、固定 Pharm-Lab 校验、React 构建、FastAPI 和 Worker 检查。25 项来源复算得到的三份输出逐字节一致；托管运行环境指纹与原归档不同。12 项直接依赖按固定版本安装，连同实际传递依赖完成 `pip check`、许可证记录和严格已知漏洞扫描。此次扫描报告零条已知漏洞。完整安装记录、解析版本、许可清单及扫描报告见该次运行的 `v3-dependency-audit` 附件。

科研门禁仍为未通过。独立压力组 ROC-AUC 0.7228、平衡准确率 0.5000、特异度 0、31 个阴性全部误判，适用域覆盖率 10.3%。[完整外部核验](PHASE4.md)

**直接依赖许可核对**

| 发行版 | 发布者声明的项目许可 |
|---|---|
| [fastapi 0.141.1](https://pypi.org/project/fastapi/0.141.1/) | MIT |
| [uvicorn 0.52.1](https://pypi.org/project/uvicorn/0.52.1/) | BSD-3-Clause |
| [pydantic 2.13.4](https://pypi.org/project/pydantic/2.13.4/) | MIT |
| [httpx 0.28.1](https://pypi.org/project/httpx/0.28.1/) | BSD-3-Clause |
| [numpy 2.5.5](https://pypi.org/project/numpy/2.5.5/) | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [pandas 2.3.3](https://pypi.org/project/pandas/2.3.3/) | BSD-3-Clause |
| [scipy 1.18.1](https://pypi.org/project/scipy/1.18.1/) | BSD（另见 wheel 随附条款） |
| [networkx 3.7](https://pypi.org/project/networkx/3.7/) | BSD-3-Clause |
| [rdkit 2026.9.2](https://pypi.org/project/rdkit/2026.9.2/) | BSD-3-Clause |
| [requests 2.34.2](https://pypi.org/project/requests/2.34.2/) | Apache-2.0 |
| [filelock 4.3.2](https://pypi.org/project/filelock/4.3.2/) | MIT |
| [scikit-learn 1.8.0](https://pypi.org/project/scikit-learn/1.8.0/) | BSD-3-Clause |

上表记录项目许可。安装包附带组件及版权声明以归档的安装清单、wheel 内许可证文件为准。若交付二进制，应一并保留适用的许可证和通知。科学数据库的授权范围仍由各自的数据来源决定。


首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

“通过”限于下列证据所述输入和运行模式。首轮交付覆盖三条本地研究路线。全部 P0 尚未验收。

| 门禁 | 结论 | 证据与缺口 |
|---|---|---|
| 01 双仓审计 | 部分 | 全量文件及源码索引完成，重点路径动态复核。可选引擎、外部依赖和所有数据授权仍有待核项 |
| 02 历史基线 | 通过（仓库内） | 两个基线 SHA、逐文件清单、Git 历史、权重摘要、独立工作树 |
| 03 无 UI 科研核心 | 通过（本轮引擎） | 独立环境不含 Streamlit；test_core_is_headless |
| 04 前后端与项目管理 | 通过（单用户） | React 构建、FastAPI、持久项目、独立 Worker |
| 05 数据库连接和证据 | 通过（案例来源） | 主包 8 个来源；含存档数据与实际在线请求，两者分别记录 |
| 06 统一标识 | 部分 | DOID、UniProt、Entrez、ChEMBL、PubChem、InChIKey 已核对；多对多跨库治理尚待扩展 |
| 07 网络药理学 | 部分 | 主案例筛选、证据映射和交集实跑；V3 页面未接入 PPI 和富集全链 |
| 08 靶点专属训练与预测 | 通过（人类 EGFR） | model-e2e.log、egfr-scaffold-rf.zip；实际训练、留出预测、目标不匹配测试和权重导出 |
| 09 真 LLM 工具调用 | 通过（本地 Provider） | 主案例 review.json 含原始工具调用、模型及实际审核记录 |
| 10 问题到研究计划 | 部分 | 三条受限路线，模型可错选。系统保留原案、允许更正并拦截明确遗漏交集的提交 |
| 11 跨引擎流转 | 通过（主案例） | 甘草与疾病交集 → 已确认的人类靶点 → AIDD 参考分子结构与描述符 |
| 12 对接 | 部分 | Pharm 原入口真实运行 Vina；V3 调度接口及独立重对接验证尚待接入 |
| 13 任务生命周期 | 通过（单 Worker） | 提交、查询、取消、失效状态、重启与重提有测试；阶段边界取消 |
| 14 证据追溯 | 通过（已支持路线） | 逐文件摘要、原始输入、审核记录和报告；同一 ZIP 的哈希不等于外部数字签名 |
| 15 端到端复算 | 通过 | 对交付的主案例与骨架留出案例断网重算，见 delivery-replay.log |
| 16 AI 执行门禁 | 通过（本地注册工具） | 模型仅可提案，执行需审核；未注册动作、显式范围冲突与故障有回归测试 |
| 17 湿实验建议绑定 | 通过（建议草稿） | handoff.json 绑定 reference.json 的 SHA-256；仍需研究者审核 assay、对照与统计计划 |
| 18 实验回流 | 待实现 | 真实实验上传、样本元数据、统计分析与原始记录归档尚未集成 |
| 19 结果驱动报告 | 通过（Markdown） | 同一计算产物生成报告并逐字节复算；Word 等其余输出待扩展 |
| 20 回归测试 | 通过（本轮覆盖） | 历史 AIDD 76 项，Pharm 含联网 13 项；V3 的实际计数见 studio-pytest.log |
| 21 故障处理 | 部分 | 快照缺失、非法来源响应、服务故障、输入摘要、Worker 中断和无效研究路线有处理；长时断网与容量压力待测 |
| 22 安全 / 数据隔离 | 部分 | 服务默认回环监听；独立项目查询、写入请求与工具注册有检查。未进行多租户鉴权验收 |
| 23 原创性 / 许可 | 部分 | 原创性及软件许可证清单已建立。Pharm-Lab 授权、TCMSP、部分历史数据 release 仍待确认 |
| 24 可操作部署文档 | 部分 | Linux 上验证，提供 Windows 命令。未在 Windows、Docker 或公网实测 |
| 25 无需改源码演示 | 通过（本机） | python -m v3.start；可从网页或 v3.demo 提交；已提供可独立核对的案例 |
