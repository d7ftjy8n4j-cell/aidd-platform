# 代码与科研审计

范围覆盖两个固定提交的全部跟踪文件。对 96 个 Python 文件作 AST 解析，索引函数、导入及缓存、会话调用；逐文件签名覆盖二进制和依赖声明。重点细读科研主链、模型卡、复算、分子准备、预测降级、测试及 CI。未独立复核每个训练实验的原始实验室记录。FEATURE_MATRIX.md 将执行证据与静态检查分开。

## 两套历史资产如何衔接

Pharm-Lab 的 lab/research.py 冻结来源响应、解析标识并输出映射审计。lab/analysis.py 的集合、排名与富集不依赖 UI。replay.py 可重新生成 12 张旧版表。研究数据获取原先在模块顶层导入 Streamlit 以缓存 HTTP，本轮把缓存移入 lab/workflow.py，保留老页面的缓存与清除语义。

AIDD 的 utils/teach_lab.py 已有独立描述符计算。旧 utils/__init__.py 导入 pipeline，继而导入 chem_filter 和 Streamlit，使单纯导入描述符也需要 UI 依赖。V3 延迟装载已有公共符号；旧调用方式由 76 项回归测试覆盖。大部分旧交互仍在 1,670 行的 app.py 及 pages/ 中。md_utils.py、docking_utils.py 等仍有前端依赖。完整位置见 *.inventory.json 的 ui_lines。

两个项目都有结构检索、对接、分子标识与导出逻辑。Pharm-Lab 保留来源快照、Vina 输入输出和离线复算；AIDD 提供分子描述符、模型及历史活性数据。本轮经人类 UniProt P00533、Entrez 1956、ChEMBL CHEMBL203 接入同一靶点。TCMSP 的 MOL_ID、PubChem CID 和 ChEMBL 分子编号保留各自命名空间。本轮以两库完整 InChIKey 核对参考分子，甘草成分记录和标准参考物分别出表。

## 复核发现

| 位置 | 可复查的现象 | 对本轮验收的影响 |
|---|---|---|
| data/raw/chembl_egfr_activities.csv 和同名 meta.json | LF 检出 SHA-256 以 b61f866d 开头，CRLF 原导出以 79068a1e 开头。用二进制读取并将 LF 换成 CRLF 可完全重现后者 | 保留原始字节并校验两个明确摘要。数据卡 A 的历史 CSV 也有相同换行现象 |
| aidd-platform/artifacts/external_validation_metrics.json | 历史同靶点、跨快照保留集 224 条，ROC-AUC 0.53315；该文件还记录教学快照与 legacy 集重合 1,998 条 | 禁止把教学快照当作部署模型独立外部验证。本轮骨架留出属于同库内部验证 |
| aidd-platform/utils/teach_lab.py 的 clean_activity_data | 重复结构优先保留 pIC50 最大值；当前指定快照清洗日志可查 | 多来源、多次测定的扩展需要 assay 条件分层与冲突处理 |
| aidd-platform/real_predictor.py、chem_filter.py、molecule_utils.py | 加载 pkl，有特征数警告；Brenk 名称对应五组简化规则；部分性质计算异常返回 0 | V3 新模型绑定特征顺序及靶点，不接收任意 pickle；新描述符检查有限值，V3 未开放旧结构警报 |
| aidd-platform/md_utils.py 的 run_md_simulation | removeHeterogens 与代码说明明确为 apo 模拟 | 旧模拟不能证明配体复合物稳定性 |
| pharm-lab/lab/research.py 的 drug_evidence | 歧义拦截按 gene 检测，多 accession 同基因可能以竖线保留 | V3 跨引擎 EGFR 桥要求单一 P00533，其他路线须扩展多标识审核 |
| 两仓库 requirements.txt | 老界面分别要求 Streamlit >=1.60 与 ==1.50；旧 AIDD 的 rdkit-pypi 固定版需适配 Python | 使用三套独立环境。V3 在零 Streamlit 环境测试 |
| v3/planner.py | 本地小模型曾遗漏工具调用或把含甘草与糖尿病的问题路由到单靶点 | 保存失败记录，缺少工具调用返回 503；显式范围冲突需修改后才能批准 |
