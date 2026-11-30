# 功能矩阵

## V3.0 阶段性集成

| 本次集成功能 | 实际验证 |
|---|---|
| 旧版 Streamlit 入口 | Python 3.11、原根依赖、76 项回归及 HTTP 健康检查 |
| V3 工作站 | Python 3.12、独立依赖、固定 Pharm-Lab、34 项测试、React 构建、FastAPI、Worker 与科研包复算 |
| EGFR 外部验证 | 工作台和报告展示筛选用途未通过；压力组 31 个阴性全部误判 |
| 实验数据回流 | 配对数据导入、审核和离线复算；项目自身生物学结论仍待真实实验验证 |


A 表示所列范围有运行证据，B 表示实现已定位但完整科研案例待跑，C 表示部分实现，D 表示仅界面或文档，E 表示本轮系统无此能力，F 和 G 分别标识科研与许可、安全、兼容性问题。测试夹具只验相应边界。

| 归属 / 功能 | 级别 | 证据、边界 |
|---|---|---|
| Pharm 成分、OB/DL、UniProt、Hetionet、交集 | A | 主案例，8 项输出离线复算，保留未映射及筛选记录 |
| 黄芪文献、Open Targets 分页与离线重用 | A | tests/test_public_contract.py 实际联网及断网重读测试 |
| STRING、PPI 排名、GO/KEGG、BH | A/B | lab/analysis.py 的背景、零命中、BH、空网络测试通过；完整实时 STRING 和两库富集未纳入 V3 主案例 |
| 比较及旧版 ZIP 全表复算 | A/B | tests/test_extended.py 比较测试；replay.py 可解析历史版本，本轮 V3 用自己的格式 |
| 结构在线选择、SDF/PDB 转换、Vina | A | Pharm 全套实跑 13 项，5AUW/CID 5280343 联网得到 9 个姿势，见 pharm-regression-live.log。V3 工作台尚未调度该引擎 |
| AIDD ChEMBL / PubChem / 描述符 / Morgan 指纹 | A/B | V3 实跑两个身份服务与描述符；旧指纹分析见 chem_insight_safe.py，尚待独立科研复核 |
| AIDD RF/GNN、教学模型、注册表与降级 | A/F/G | 旧测试覆盖预测标签、特征与模型卡；V3 RF 独立实跑骨架留出。旧 GNN 未在本轮重训，部署权重与当前 sklearn 版本不同 |
| SHAP、不确定性、UMAP、Butina、MCS、药效团、KNIME | B | utils/shap_utils.py、uncertainty_utils.py、cluster_engine.py、mcs_utils.py、pharmacophore_streamlit.py、knime_export_utils.py。端到端逐项科研输出待验 |
| Lipinski、PAINS 与简化 Brenk 规则 | B/F | chem_filter.py；旧 Brenk 实现不覆盖完整规则库 |
| Smina、PLIP、批量对接、3D、激酶相似性 | B | docking_utils.py、interaction_utils.py、utils/batch_docking_utils.py、structure_viz.py、pages/kinase_similarity.py；本轮实跑的是 Pharm 的 Vina |
| OpenMM、MM-GBSA、LSTM 分子生成 | B/F | md_utils.py、utils/mmgbsa_utils.py、utils/molecular_generation_utils.py。apo 轨迹局限保留，未实跑长模拟或生成训练 |
| V3 可审核计划、持久任务、导出与复算 | A/C | 本地真模型提交结构化工具调用；三条有界路线。用户可编辑，队列支持取消和重新提交。尚无通用工作流编辑器 |
| 组学 / RAG / 湿实验原始数据回流 / 多用户认证 | E | 本轮只输出绑定证据的实验审核建议。尚无独立组学、全文检索或实验回流验收 |
