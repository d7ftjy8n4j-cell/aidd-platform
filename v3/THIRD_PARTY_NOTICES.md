# 第三方数据、软件与模型

AIDD 继承根目录 MIT LICENSE 及原作者署名。Pharm-Lab 基线未发现根许可证，已保留来源与提交；对外分发前需由权利人明确许可范围。软件依赖包的元数据、许可证标识及已安装授权文件位置列入 evidence/*dependency-licenses.json。包元数据不足的条目保留 pending；Pharm 宿主清单还包括继承环境中的软件，并非全部为必要依赖。完整许可证随原包获取。

| 来源 | 本轮用途与处理 |
|---|---|
| TCMSP 教学仓库中的原始属性、关联导出 | 缓存于主案例私有复算包。按上游 Git SHA 固定，保留来源。源仓库公开访问不足以确定 TCMSP 再分发许可。外部公开材料需另核 |
| UniProt / Hetionet | 保留 UniProt 来源、固定文件以及 Hetionet 每条记录的 sources/license 字段。EGFR 疾病边在该快照标为 DisGeNET / ODbL 1.0 |
| ChEMBL | 数据采用 CC BY-SA 3.0，保留 EBI、目标号、原数据卡与快照日期。历史快照未能确定精确 release 编号，公开使用前需补查。 https://chembl.gitbook.io/chembl-interface-documentation/frequently-asked-questions/general-questions |
| PubChem / RCSB PDB | 保存 PUG 属性原始响应及复核日期；旧 Vina 测试查询 5AUW。发表时需分别引用条目、原研究和数据提供者 |
| Open Targets、Europe PMC、STRING、GO、Enrichr / KEGG | 旧流程保存查询条件与来源。论文全文适用原文许可，数据集及通路库须分开核对。KEGG 对服务提供有专门条款。 https://www.kegg.jp/kegg/legal.html |
| RDKit、scikit-learn、SciPy、NetworkX、pandas、FastAPI、React、Vite 等 | 保留原包许可，实际使用版本与依赖清单见 evidence |
| Qwen2.5-1.5B-Instruct-GGUF / llama.cpp | 工程验证使用 Qwen 官方 GGUF 的 Q4_K_M 及 llama.cpp b12846 CPU 版。权重 SHA-256 为 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e。模型文件不随交付包分发。 https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9 |
| AutoDock Vina / Open Babel | 真实运行旧对接测试；依赖独立安装。须保留原软件 LICENSE、版本与引用 |

许可与归属检查尚不支持对整个数据集合公开再授权。科研包供项目内复算；对外展示前按来源逐项处理。
