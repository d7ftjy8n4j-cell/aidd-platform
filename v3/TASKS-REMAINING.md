# V3.0 剩余任务清单（对照 P0 总控指令）

> 生成于 2026-12-02。来源：P0 总控指令 24 节 + 第 04 节 19 步科研主线 + 第 20 节 25 条门禁
> 与当前代码/文档的逐条比对（见 TASKS-REMAINING 的 gap 分析轮）。
>
> 优先级沿用指令第 21 节：P0 = 科学真实性/核心流程/架构/基础可用性；P1 = 专业功能与科研质量；
> P2 = 高级自动化与多用户；P3 = 插件/桌面/长期研究。**P0 未清不得开 P2/P3。**
>
> 状态标记：`待办` / `进行中` / `待验证` / `已验收` / `阻塞`。
> 工作量是单 Agent 串行、含调试的粗估，不是承诺。
> 编号 `R-xx` 与 ROADMAP 的 P1/P2/P3 条目独立，避免冲突。

## 一、总表

| ID | 优先级 | 目标 | 粗估 | 依赖 | 状态 |
|---|---|---|---|---|---|
| R-01 | P0 | `screen` 路线接入前端（当前 API 可达、UI 不可选） | 0.5 h | — | **已验收** |
| R-02 | P0 | 文档事实修正（架构/功能矩阵/验收台账/测试数） | 0.5 h | — | **已验收** |
| R-03 | P0 | 分支 `v3/p0-container-llm-screen` 的去向（push / 合 master / 保留本地） | 0.2 h | 人工决策 | 待办 |
| R-04 | P0 | 证据等级字段 `evidence_level`（文献/数据库/组学/ML/结构/生化/细胞/动物/临床） | 4–6 h | — | **已验收** |
| R-05 | P0 | 论文级图表第二批：ROC / PR / 混淆矩阵 / 校准曲线 | 6–8 h | R-04 | **已验收** |
| R-06 | P1 | RAG 最小闭环：Europe PMC 检索 → PMID 校验 → 分段 → 引用标注 | 2–3 d | — | **已验收** |
| R-07 | P1 | RAG 第二阶段：向量索引 + 重排序 + 撤稿/更正提示 | 2–3 d | R-06 | 待办 |
| R-08 | P1 | 多假设输出（H1..Hn + 支持/反对证据表 + 冲突检测） | 1–2 d | R-04 | **已验收** |
| R-09 | P1 | 湿实验数据扩展：qPCR / WB / ELISA / 细胞活性 + 4PL 剂量响应 + 效应量/CI | 2 d | — | **已验收** |
| R-10 | P1 | 湿实验设计要素：样本量依据、对照、试剂、伦理条目 | 1 d | R-09 | **已验收** |
| R-11 | P2 | Omics-Lab 最小闭环：上传矩阵 → QC → PCA → 差异 → 火山/热图 → 与靶点交叉 | 3–5 d | — | **已验收** |
| R-12 | P2 | 结构模拟扩展：Smina 接入 + 批量虚拟筛选 + PLIP 相互作用 | 2 d | — | **部分完成**（代码就绪，本机无 vina/smina/plip 可执行文件，未实跑） |
| R-13 | P2 | MD / MM-GBSA 最小可复现跑通（单例，标局限） | 3–5 d | — | 待办 |
| R-14 | P2 | 前端拆中心：文献 / 证据 / 系统管理 + Plotly 或 ECharts | 3–4 d | R-06, R-11 | 待办 |
| R-15 | P3 | 多智能体最小集：Literature / Hypothesis / Reviewer 三角色 | 3 d | R-06, R-08 | 待办 |
| R-16 | P3 | PostgreSQL + Celery/Redis 迁移（或显式决策不做并归档理由） | 2–3 d | — | 待办 |
| R-17 | P3 | 自定义工作流编排（React Flow + 后端 plan schema 扩展） | 2–3 d | R-11, R-12 | 待办 |
| R-18 | P3 | 竞赛材料（技术报告 / 申报书事实修订 / PPT）——指令第 24 节要求最后做 | 3–5 d | R-01..R-17 中已完成项 | 待办 |

## 二、任务卡

### R-01 · `screen` 路线接入前端

- **目标**：研究者可在 UI 新建筛选项目，而不是只能走 API。
- **涉及文件**：`v3/frontend/src/main.tsx`（`names` 映射、`examples` 示例按钮、路线下拉、筛选结果表）、`v3/frontend/src/PhaseTwo.tsx`（`ScreenSettings`、`Settings` 类型）、`v3/api.py`（`/result` 返回 `screen` 预览表）、`v3/tests/test_hardening.py`。
- **实施方式**：`names` 增加 `screen:'EGFR · 候选分子批量筛选'`；示例按钮补第 6 条；新增 `ScreenSettings`（max_screen / top_k / ro5_only / ranking）并把选项随 approve 提交；结果页显示筛选漏斗、候选清单与多样性摘要。
- **验收标准**：`npm run build` 通过；`/api/routes` 响应含 `screen`；UI 路线下拉可选择 `screen`；越界参数被 422/409 拒绝且不入队。**已达成**（129 passed）。
- **测试命令**：`cd v3/frontend && npm run build`；`python -m pytest v3/tests -q`。
- **已知限制**：筛选结果沿用通用表格预览，无三维结构查看器；R-14 再改。
- **后续依赖**：无。

### R-02 · 文档事实修正

- **目标**：文档不再写与代码不符的数字。
- **涉及文件**：`v3/ARCHITECTURE.md`（§3「六条路线」→ 七条；§8 删掉已实现的图表导出）、`v3/FEATURE_MATRIX.md:30`（screen 行补配额排序与 `score_cost`）、`v3/ACCEPTANCE.md:14`（111 → 129）、`v3/STATE.md`、`README.md`、`v3/README.md`（五条 → 七条路线）。
- **验收标准**：`grep -n "六条" v3/ARCHITECTURE.md` 为空；FEATURE_MATRIX 的 screen 行提到 `ranking=scaffold`；各文档测试数与实跑一致（129）。
- **测试命令**：`python -m pytest v3/tests -q`（数字来源）。
- **已知限制**：只改事实，不改叙事。
- **后续依赖**：R-05/R-06 完成后需再回填一次。**状态：已验收**（README 测试数于第八轮补正）。

### R-03 · 分支去向（需要你拍板）

- **目标**：`v3/p0-container-llm-screen`（32 文件 +3908/−160，HEAD `7f60923`）有明确归宿。
- **三个选项**：① `git push -u origin v3/p0-container-llm-screen`；② 合回 `master` 并推送；③ 留在本地不推。
- **验收标准**：选项确定并执行，`git status` 干净。
- **已知限制**：推送是可见的远程操作，需你确认。
- **后续依赖**：影响 R-04 之后的提交落点。

### R-04 · 证据等级字段

- **目标**：每个结论能标出证据来源等级，禁止「不同等级简单相加」。
- **涉及文件**：`v3/handoff.py`（`EVIDENCE_LEVELS` / `proposition(levels=)` / `build()` 汇总 / `validate()` 强制 / `attach_levels()` 写回报告）、`v3/{network,science,egfr_validation,redocking,screen}.py`（各自声明等级）、`v3/tests/test_handoff.py`。
- **实施方式**：枚举 `literature | database | omics | ml_prediction | structure | biochem | cell | animal | clinical`；每条 proposition 至少 1 个等级 + `supported_by` 文件；`validate` 拒绝空等级与非法值；交接文档新增 `evidence_levels` 汇总（是否含实验证据、是否仅计算）；报告末尾附「证据等级：…」一行，与交接同源。
- **验收标准**：7/7 路线产出 `evidence_levels`；未声明等级的命题被 `build()` 拒绝；非法等级被 `ho.validate` 拒绝；旧包复算不受影响（归档读取不校验 handoff schema）。
- **测试命令**：`python -m pytest v3/tests/test_handoff.py -q`（30 项）、`python -m pytest v3/tests -q`（140 passed）。
- **已知限制**：等级是**声明**而非自动推断——平台不能凭证据内容判断等级，仍需研究者审核；`literature` 与 `omics` 等级目前没有路线产生，待 R-06/R-11 接入。
- **后续依赖**：R-05、R-08、R-15 依赖此字段。**状态：已验收**。

### R-05 · 图表第二批（ROC / PR / 混淆矩阵 / 校准曲线）

- **目标**：把「模型到底能不能用」画出来，含负结果。
- **涉及文件**：`v3/figures_model.py`（新增，4 个渲染器）、`v3/figures.py`（`apply_style()`、`render_model()`）、`v3/science.py` 与 `v3/egfr_validation.py`（传入 `captures`）、`v3/tests/test_figures_model.py`。
- **实施方式**：数据只来自已归档的表——`tables/model_membership.csv`（骨架留出的 `label` 与 `heldout_score`）与 `tables/external_predictions.csv`（逐测定 `label`/`raw`/`calibrated`/`cohort`/`pooled`）；ROC/PR 在模块内从这些列现算，**不调用 sklearn**，因此图与 `summary.json` 的关系由测试钉死；固定 DPI/尺寸/调色板、去时间戳；写入 `captures/`。
- **验收标准**：4 类图 × SVG/PDF/TIFF/PNG；图的 AUC 与 `summary.json` 完全一致；阴性压力组**必须出现在图上**，特异度 0 不得美化；无模型表的路线不产图；同输入两次渲染字节相同。
- **测试命令**：`python -m pytest v3/tests/test_figures_model.py -q`（12 项）、`python -m pytest v3/tests -q`（152 passed）。
- **已知限制**：外部测定只有 11 项测定、131 行，ROC 曲线步数粗、置信区间很宽，图上已标 n；校准图只画 pooled 外部样本，不画分测定子集；不做 bootstrap 置信带。
- **后续依赖**：R-04。**状态：已验收**。

### R-06 · RAG 最小闭环

- **目标**：第 2 步「文献检索与研究空白分析」不再断。
- **涉及文件**：新建 `v3/rag.py`（检索与校验）、`v3/literature.py`（路线）、`v3/tests/test_rag.py`、`v3/tests/test_literature.py`；`v3/science.py`（ROUTES + 调度 + question 透传）、`v3/planner.py`（Plan 接受 `literature`）、`v3/handoff.py`（ROUTES）、`v3/api.py`（Options + result 预览）、`v3/store.py`（选项校验）、`v3/worker.py`（传 question）、前端 `main.tsx` / `PhaseTwo.tsx`。
- **实施方式**：Europe PMC REST（免 key）→ **保存原始响应字节**并入包 → 逐条归一化为引用 → `verify()` 逐条核对 PMID/DOI **必须都在本次响应中**（规则是「全部」不是「任一」：真 DOI 不能为假 PMID 背书）→ 按记录自身 `pubTypeList` 标注声明类型（reported / review / method / retracted / suggested）→ 证据等级 `literature` → 报告与交接都写明**未获取全文**、**不判断研究空白**。
- **验收标准**：返回带 PMID 的结果；PMID/DOI 格式校验；引用不在本次响应中即拒绝生成；原始响应与 SHA-256 入包；报告与交接不出现「已读全文」；撤稿/更正记录被标出而非丢弃；界面可选择该路线并显示引用表。
- **测试命令**：`python -m pytest v3/tests/test_rag.py v3/tests/test_literature.py -q`（21 + 14 项）、`python -m pytest v3/tests -q`（187 passed）。
- **已知限制**：**只做检索与校验，不做向量检索、不做分段重排、不下载全文 PDF**（向量与重排归 R-07）；中文文献覆盖弱；Europe PMC 实测 21 s（限速）；`suggested`（作者推测）类型当前无法从元数据可靠判定，故未自动标注——宁可缺标签也不错标。
- **后续依赖**：R-07、R-14、R-15。**状态：已验收**。

### R-07 · RAG 第二阶段

- **目标**：语义检索与重排序，撤稿/更正提示。
- **涉及文件**：`v3/rag.py`、`v3/requirements.txt`（embedding 依赖，需评估体积）、`v3/store.py`。
- **验收标准**：同一 query 的 top-10 与关键词版有可解释差异；撤稿记录能命中并显式提示；索引可离线重建。
- **已知限制**：本地 embedding 模型体积与 CPU 耗时；pgvector 未上（R-16 之前用 numpy 落盘）。
- **后续依赖**：R-16（若上 PG）。

### R-08 · 多假设输出

- **目标**：第 3 步从「一条命题」升级为「多假设 + 支持/反对证据」。
- **涉及文件**：`v3/planner.py`（`Hypothesis` 模型、`Plan.hypotheses` / `Plan.discrimination`、`route_issue` 门禁）、`v3/tests/test_hypotheses.py`、前端 `main.tsx`（显示竞争假设与区分说明）。
- **实施方式**：每个假设含 `statement` + `supporting` / `contradicting`（**证据文件名**，不是结论）+ `status`（supported / contradicted / insufficient_evidence）；`discrimination` 说明所选路线如何区分这些假设。门禁规则：**只列一条假设且未写区分方式 → 拒绝**；多条假设但未写区分方式 → 拒绝；假设既无支持也无反对证据 → 拒绝（除非显式标 `insufficient_evidence`）。
- **验收标准**：见上；门禁不得削弱原有「甘草+糖尿病」冲突检查（测试断言）。
- **测试命令**：`python -m pytest v3/tests/test_hypotheses.py -q`（14 项）、`python -m pytest v3/tests -q`（201 passed）。
- **已知限制**：假设的**证据文件**由计划提出，实际支持/反对证据要等路线跑完才有；因此计划阶段只能声明「打算用什么证据区分」，不能声称已证实。LLM 产出的假设仍需人工审核。
- **后续依赖**：R-15。**状态：已验收**。

### R-09 · 湿实验数据扩展

- **目标**：第 17 步从「配对 t 检验」扩到常见实验类型。
- **涉及文件**：`v3/wetlab.py`（新建）、`v3/tests/test_wetlab.py`（新建）、`v3/feedback.py`（`layout="long_csv"` 走新分析、`assay` 端点类型）、前端 `v3/frontend/src/Feedback.tsx`（长表模式表单与结果面板）。
- **实施方式**：统一长表 schema（`sample_id,condition,dose,value,unit,replicate,batch`）；**多组**两两比较（Welch t + Mann-Whitney U）；**剂量响应**用 4PL（scipy curve_fit，含 EC50/Hill/R²）；**效应量** Hedges' g（含小样本偏差校正 J）+ bootstrap 差值区间；**多重检验** BH 校正；**异常值按 robust MAD 规则标记、绝不删除**，同时给出「剔除被标记行」的同口径结果供研究者判断。
- **验收标准**：4PL 用**已知真值合成数据**回测（EC50/top/bottom/hill 误差 <1%）；Hedges' g 对已知数据核对；BH 单调性核对；异常值只标记、`outliers_removed` 恒为 0；单位不一致、重复标识、非有限值、非法剂量全部被拒；界面可导入长表并显示比较、剂量曲线与被标记行。
- **测试命令**：`python -m pytest v3/tests/test_wetlab.py -q`（30 项）、`python -m pytest v3/tests -q`（231 passed）。
- **已知限制**：**没有真实实验数据**，只能用公开数据与合成数据做方法核验——这一点必须写在报告里；4PL 假定单调且无异常点；不做非线性混合效应模型（重复测量嵌套结构暂按样本均值处理）；不做剂量序列的 Hill 不确定性区间。
- **后续依赖**：R-10。**状态：已验收**。

### R-10 · 湿实验设计要素

- **目标**：交接方案可被实验室直接执行。
- **涉及文件**：`v3/handoff.py`（`assay()` 增字段、`REQUIRED_ASSAY_FIELDS`、`assay_with_design()`）、`v3/design.py`（新建，5 类测定的设计模板）、`v3/tests/test_design.py`（新建）、各路线的 `ho.assay(` → `ho.assay_with_design(`。
- **实施方式**：每个建议测定必须含 **controls**（阴性与阳性对照）、**statistics**（主要/次要读出 + 计划检验 + 效应量）、**sample_size_basis**（由效应量与检验效能共同决定，**不给绝对 n**）；另附 **reagents**（试剂与设备）与 **ethics**（安全与伦理条目）。设计模板按测定类别共享，保证各路线措辞一致；`build()` 与 `validate()` 都拒绝缺项的交接。
- **验收标准**：每条路线产出的 assay 都带齐 5 类要素；缺 controls/statistics/sample_size_basis 被 `build()` 拒绝（错误信息点名缺哪项）；`validate()` 同样拒绝被削弱的交接；模板全文不含 mg/kg、μmol、n=6、给药剂量、随机分组等具体方案要素（测试逐类别扫描）。
- **测试命令**：`python -m pytest v3/tests/test_design.py -q`（12 项）、`python -m pytest v3/tests -q`（243 passed）。
- **已知限制**：平台不具备实验设备，仍不签署方案；试剂清单只列**类别**不列货号与用量；文献筛选类测定的「样本量」是全量普查而非效能计算，已在模板中显式说明。
- **后续依赖**：无。**状态：已验收**。

### R-11 · Omics-Lab 最小闭环

- **目标**：第 7 步不再断。
- **涉及文件**：新建 `v3/omics.py`（分析与图表）、`v3/omics_route.py`（路线）、`v3/tests/test_omics.py`、`v3/tests/test_omics_route.py`；`v3/science.py`（ROUTES + 调度）、`v3/planner.py`、`v3/handoff.py`、`v3/store.py`（uploads 表）、`v3/api.py`（上传端点）、`v3/worker.py`、`v3/figures.py`（`render_omics`）、前端 `main.tsx`。
- **实施方式**：上传**表达矩阵**（CSV/TSV，首列特征名）与**样本分组表**（`sample,group[,batch]`）→ 判定数据类型（计数 vs 对数）→ **QC 只报告不删除**（缺失率、低方差特征数、样本离群、小样本组）→ 按类型归一化（计数 → CPM+log2；对数 → 中位数中心化）→ PCA → 差异表达（两组 Welch t + BH，|log2FC| ≥ 1）→ 火山图 + 热图 → 与靶点集合交叉 → 组学证据等级交接。
- **验收标准**：**计数矩阵被明确拒绝**（差异表达在计数尺度需负二项模型，平台未提供就说明而不是给一个无意义的 p 值）；QC 每条过滤都计数上报；批次信息记录并在限制中写明未校正；火山图/热图各 4 格式入 captures；交叉只报告重叠并声明「不说明该基因是靶点」。
- **测试命令**：`python -m pytest v3/tests/test_omics.py v3/tests/test_omics_route.py -q`（29 + 19 项）、`python -m pytest v3/tests -q`（291 passed）。
- **已知限制**：**不下载 GEO / Expression Atlas**（矩阵由研究者上传）；**无 GSEA**；只支持两组比较；批次与协变量**记录但未建模**（未校正的批次结构可能抬高假阳性，限制里写明）；不做嵌套重复测量的混合效应模型。
- **后续依赖**：R-14、R-17。**状态：已验收**。

### R-12 · 结构模拟扩展

- **目标**：第 12 步补批量与相互作用。
- **涉及文件**：新建 `v3/docking.py`（统一引擎接口 + 批量筛选 + PLIP）、`v3/tests/test_docking.py`（新建）。
- **实施方式**：`ENGINES` 同时声明 **vina** 与 **smina**，各自记录二进制路径、版本与「Smina 数值与 Vina 不同尺度」的说明，**跨引擎分数不可互比**；`available_engines()` / `require_engine()` 在缺引擎时明确报「未安装」并声明**不会用另一个引擎替代、不会用模拟分数代替**；`batch_screen()` 批量筛选带并发上限（2）、单配体失败隔离（失败条目带原因列出，不静默丢弃）、按最优分排名；`plip_interactions()` 在 PLIP 缺失或失败时返回 `available=False` 并写明「相互作用表缺失且不伪造」。
- **验收标准**：缺引擎时明确报缺；缺 PLIP 时显式降级而非静默；批量中一个配体失败不影响其余且被记录；排名按最优分；引擎与版本写入 run 记录；搜索盒内无受体原子时拒绝。
- **测试命令**：`python -m pytest v3/tests/test_docking.py -q`（16 passed, 2 skipped），全套 **307 passed, 2 skipped**。
- **已知限制**：**本机只有 obabel 3.2.1，没有 vina / smina / plip 可执行文件**，因此两项真实搜索用例被跳过——**代码路径未经真实引擎验证**；需要在有 Vina 1.2.5 与 Smina 的机器（或容器）上补跑并把结果记入 `v3/evidence/`。批量筛选尚未接入前端，也未产出归档包格式。
- **后续依赖**：R-17。**状态：部分完成**——代码与测试就绪，缺实跑证据与前端入口。

### R-13 · MD / MM-GBSA 最小跑通

- **目标**：第 13 步从「未接」到「单例可复现」。
- **涉及文件**：新建 `v3/md.py`；`v3/Dockerfile`（OpenMM 依赖）。
- **验收标准**：单受体-配体复合物 1 ns 以内跑通；输出 RMSD/RMSF/Rg/SASA 曲线与轨迹哈希；明确标注「短时模拟不证明稳定性」；CPU 版可跑（GPU 可选）。
- **已知限制**：耗时长、镜像体积大；MM-GBSA 只做单点估算。
- **后续依赖**：无。

### R-14 · 前端拆中心

- **目标**：从 5 个组件扩到「工作台 / 文献 / 证据 / 系统」四个入口。
- **涉及文件**：`v3/frontend/src/`（新增路由与组件）、`v3/frontend/package.json`（Plotly 或 ECharts）。
- **验收标准**：四入口可切换；证据中心可按等级筛选；文献中心显示 RAG 结果与 PMID 链接；构建产物由 API 同源托管。
- **已知限制**：不追求 12 中心全铺，先保证每页有真实数据。
- **后续依赖**：R-06、R-11。

### R-15 · 多智能体最小集

- **目标**：第六阶段从「路线选择器」升级为「三角色协作」。
- **涉及文件**：`v3/planner.py`（角色 prompt + 多工具）、`v3/science.py`（工具注册表）、`v3/store.py`（角色调用记录）。
- **验收标准**：Literature → Hypothesis → Reviewer 三角色各有独立工具与输出；Reviewer 能拒绝缺证据的假设；每次工具调用可追溯；成本上限可配。
- **已知限制**：三角色不覆盖 Omics/DrugDiscovery/Structure/WetLab；幻觉风险上升，需 R-08 的证据绑定。
- **后续依赖**：R-17。

### R-16 · PostgreSQL + 任务队列

- **目标**：第 07 节推荐架构落地，或显式记录「不做」的理由。
- **涉及文件**：`v3/store.py`（SQLAlchemy + Alembic）、`v3/worker.py`（Celery/Redis 或保留单 Worker 并说明）。
- **验收标准**：二选一——① 迁移完成且现有测试全绿、并发压测不退化；② 写入 `DECISIONS.md`：当前单研究者定位下不迁移，列出触发条件。
- **已知限制**：迁移会改动 `store.py` 全部 SQL；单 Worker 已有文件锁与 `one_active` 唯一索引，先评估收益。
- **后续依赖**：R-07。

### R-17 · 自定义工作流编排

- **目标**：第 4 步「用户自定义工作流」。
- **涉及文件**：`v3/frontend`（React Flow）、`v3/planner.py`（plan schema 扩展为 DAG）、`v3/worker.py`（依赖顺序执行）。
- **验收标准**：可拖拽 3 个以上模块并保存；DAG 环检测；依赖失败时下游标记跳过；执行记录与手写路线一致。
- **已知限制**：不做插件市场。
- **后续依赖**：R-11、R-12。

### R-18 · 竞赛材料

- **目标**：P0–P2 完成后再做（指令第 24 节明确排最后）。
- **涉及文件**：`v3/reports/`、`docs/`。
- **验收标准**：技术报告每个数字有 code/test 出处；申报书与 `ORIGINALITY.md` 一致；PPT 每页可回溯到代码或归档。
- **已知限制**：组委会资格未确认，文档不得宣称已获认可。
- **后续依赖**：全部前置。

## 三、明确不做（写进 DECISIONS 而非无限期挂着）

1. 通用大模型微调——指令第 11 节已排除；LLM 只提案。
2. 把计算预测表述为临床疗效——永久排除。
3. 删除负结果（`egfr_external` 特异度 0）——永久排除。
4. 用随机数或降级结果伪装训练模型——永久排除。
5. 12 个前端中心一次性全铺——按 R-14 逐个来，避免空壳页面。
6. 为竞赛包装而新增无证据功能——指令第 20 节禁止。

## 四、建议执行顺序（两个迭代）

**迭代 1（清 P0，约 1 天）**：R-01 → R-02 → R-04 → R-05，R-03 由你拍板。
**迭代 2（补第 2 步断点，约 1 周）**：R-06 → R-08 → R-09，之后视情况 R-11 或 R-12。

每轮结束按指令第 23 节格式报告：完成项、改动文件、实际命令、真实测试结果、科研有效性审查、未解决问题、真实阻塞、下一阶段、Commit。
