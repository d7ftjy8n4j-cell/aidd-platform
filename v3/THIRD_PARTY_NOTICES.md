# 第三方数据、软件与模型

AIDD 继承根目录 MIT LICENSE 及原作者署名。Pharm-Lab 基线未发现根许可证，已保留来源与提交；对外分发前需由权利人明确许可范围。软件依赖包的元数据、许可证标识及已安装授权文件位置列入 evidence/*dependency-licenses.json。包元数据不足的条目保留 pending；Pharm 宿主清单还包括继承环境中的软件，并非全部为必要依赖。完整许可证随原包获取。

| 来源 | 本轮用途与处理 |
|---|---|
| TCMSP 教学仓库中的原始属性、关联导出 | 缓存于主案例私有复算包。按上游 Git SHA 固定，保留来源。源仓库公开访问不足以确定 TCMSP 再分发许可。外部公开材料需另核 |
| UniProt / Hetionet | 保留 UniProt 来源、固定文件以及 Hetionet 每条记录的 sources/license 字段。EGFR 疾病边在该快照标为 DisGeNET / ODbL 1.0 |
| ChEMBL | 数据采用 CC BY-SA 3.0，保留 EBI、目标号、原数据卡与快照日期。历史快照未能确定精确 release 编号，公开使用前需补查。 https://chembl.gitbook.io/chembl-interface-documentation/frequently-asked-questions/general-questions |
| PubChem / RCSB PDB | 保存 PUG 属性原始响应及复核日期；旧 Vina 测试查询 5AUW。发表时需分别引用条目、原研究和数据提供者 |
| Open Targets、Europe PMC、STRING、GO、Enrichr / KEGG | 旧流程保存查询条件与来源。论文全文适用原文许可，数据集及通路库须分开核对。KEGG 对服务提供有专门条款。 https://www.kegg.jp/kegg/legal.html |
| SHAP | 模型解释（置换 SHAP，0.54.1，MIT）。只解释本平台冻结模型的算术，不表示因果。 https://github.com/shap/shap |
| RDKit、scikit-learn、SciPy、NetworkX、pandas、FastAPI、React、Vite 等 | 保留原包许可，实际使用版本与依赖清单见 evidence |
| Qwen2.5-1.5B-Instruct-GGUF / llama.cpp | 工程验证使用 Qwen 官方 GGUF 的 Q4_K_M 及 llama.cpp b12846 CPU 版。权重 SHA-256 为 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e。模型文件不随交付包分发。 https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9 |
| AutoDock Vina / Open Babel | 真实运行旧对接测试；依赖独立安装。须保留原软件 LICENSE、版本与引用 |

许可与归属检查尚不支持对整个数据集合公开再授权。科研包供项目内复算；对外展示前按来源逐项处理。

**图神经网络（本轮新增）。** PyTorch 2.5.1（BSD-3-Clause）与 PyTorch Geometric
2.8.1（MIT）承担 `gnn` 路线的训练与前向；两者均为 CPU 构建，未使用 GPU。
本平台不修改上游源码，也不分发其权重以外的任何模型文件：训练得到的权重以
纯数字（JSON）写入归档，可脱离 torch 读取；但**重放一个冻结模型**仍需同版本
torch 才能复现浮点级一致的分数。依赖版本与设备（`device: cpu`）写入模型卡。
旧教学模块 `utils/teach_lab.py` 的 GNN 实现未被 V3 调用。
https://github.com/pytorch/pytorch · https://github.com/pyg-team/pytorch_geometric

**蛋白-配体相互作用（本轮新增）。** PLIP 3.0.1（PharmAI，GPL-2.0；许可证以发行人
`plip` 包的 LICENSE 为准）以**独立可执行文件**方式调用：平台只写输入 PDB、读它输出的
`complex_report.txt`，不导入其源码、不修改、不再分发。因此它的许可不会传染到本仓库，
但**若将来把 PLIP 打进容器镜像再对外分发**，需要在镜像的 NOTICE 中附带其许可证并确认
GPL-2.0 的分发义务——这一条尚未由权利人确认，记在此处而不是当作已解决。
安装注意：本机内网索引没有该包，用官方源安装；Windows 下 `<prefix>/Library/bin` 必须排在
PATH 前，否则 Open Babel 绑定会加载到不注册 PDB 格式的 DLL。
https://github.com/pharmai/plip

**科研编排画布（本轮新增）。** `@xyflow/react` 13.0.3（React Flow，MIT）用于 `frontend/src/Workflow.tsx`
的节点画布；节点数据全部来自 `GET /api/routes` 的登记步骤，前端不硬编码步骤或状态。
许可为 MIT，未修改上游源码。https://github.com/xyflow/xyflow

**论文级导出。** python-docx（MIT）与 openpyxl（MIT）用于生成 `.docx` / `.xlsx`，
运行版本以 conda-forge 安装为准；两者只消费归档中的 `summary.json`、`report.md` 与
`tables/*.csv`，不重新计算任何数值。

**分子动力学（本轮新增）。** OpenMM 8.6.1 承担溶剂化、加氢、能量最小化与生产模拟，
按 MIT 许可使用，未修改上游源码；每次运行的 OpenMM 版本、计算平台与随机种子写入
`summary.json`。配体的 SDF→PDB 转换在进程内由 RDKit 2026.9.2 完成，不再调用外部
`obabel` 二进制——PATH 上的 shim 指向缺失目标时，那次转换会以 WinError 2 失败。
测试使用的 crambin 结构来自 RCSB PDB 1CRN，随仓库保存于 `v3/evidence/md/`，
SHA-256 在测试中断言。
