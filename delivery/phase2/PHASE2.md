# 第二阶段 · 人类药理网络与结构验证

总工程师已明确验收首个 P0 工作站 c7d67bf。第二阶段在独立分支 research/prometheus-phase2 开发。此前的 STATE、ACCEPTANCE 等首轮记录是历史基线。本页和 evidence/phase2/ 记录本次交付及其验收边界。

## 直接查看或重跑

用交付包顶层 restore.py 恢复到新的 workstation 目录，按 START.md 安装 Python 依赖并启动。首页“科研项目”内预置两个已完成的真实工程案例。打开项目后选“查看结果”，即可查看证据、选择网络节点或切换三维姿势。回看已完成项目不调用远程数据库或 Vina。两项审核的署名均为自动化工程验收。原有 P0 工作区可单独保留。

新建“PPI 与富集案例”，选择计划来源并审核 STRING 阈值与富集背景。默认甘草、DOID:9352、OB≥30%、DL≥0.18、STRING 最低分 700/1000。在交集内通过严格的 preferred name 与人类标识映射下载 STRING v12.0 functional，不扩展邻居。所有交集基因进入图，包括孤立点。排名采用节点度、介数与接近中心性的平均名次。各库独立用超几何分布计算上尾概率并执行 BH 校正，纳入背景内可检验的全部条目。交互图仅改变显示；完整表在科研包内。

新建“DAPK1 重对接案例”。在项目页获取真实 RCSB 与 PubChem 响应后，审核 5AUW 链 A、UniProt P53355、人类物种、槲皮素 CID 5280343、QUE A 400、盒中心与边长。勾选确认并提交。服务器必须找到属于当前项目的同一结构快照；Worker 从已审核的原始字节读取输入。固定 20×20×20 Å、种子 2026、单 CPU、exhaustiveness 8。如需新算或离线复算本案例，须在 PATH 配置 vina 和 obabel。实测为 AutoDock Vina 1.2.7 和 Open Babel 3.1.0。Linux 可安装原生二进制；Windows 用户需要适配系统的可执行文件。本轮在 Linux 验证，未实测 Windows 原生计算。应用只显示本次记录的实际结果。

## 科研结果与敏感性

| STRING 最低分 | 富集背景 | 功能关联边 / 孤立点 | GO 达 q<0.05 | KEGG 达 q<0.05 |
|---:|---|---|---:|---:|
| 700 | 各库全部注释基因 | 179 / 1 | 284 | 101 |
| 900 | 各库全部注释基因 | 57 / 3 | 284 | 101 |
| 700 | 甘草可映射靶点与各库注释交集 | 179 / 1 | 0 | 0 |
| 900 | 甘草可映射靶点与各库注释交集 | 57 / 3 | 0 | 0 |

四次计算复用同一组原始来源。网络输入为 42 个交集基因，其中 42 个通过 STRING 映射；两库各有 41 个交集基因落入注释背景。以全库为背景时，GO 检验 5,407 项，KEGG 检验 320 项。以药材可映射靶点为背景时，分别检验 2,287 项、255 项。后一种背景回答“疾病交集相对这味药的已知候选靶点是否过度代表某类功能”。结果对背景高度敏感，不能把全库显著条目数解释为已经证实的作用通路数。

5AUW 具体盒中心为 (−22.774, 3.647, −9.287) Å。9 个姿势中，评分最优姿势的 Vina 分数为 −9.579 kcal/mol，与晶体 QUE 的 22 个重原子的 RMSD 为 0.7414 Å。RMSD 使用原受体坐标系，按制备前坐标核对原子序号，再枚举完整分子图等价映射取最小值，全程不对配体做平移或旋转拟合。此结果检验该特定结构的构象恢复。当前简化制备省略水、辅因子及所选链以外的组分，不能由此证明亲和力、疾病作用或其他靶点的对接精度。

## 文件、命令与验收

| 任务 | 实现 | 验收证据 |
|---|---|---|
| S2-01 基线与分支 | 首轮提交和可恢复 Git 包，阶段交接记录 | evidence/phase2/acceptance-record.md、baseline-replay.json |
| S2-02 PPI 与富集 | v3/network.py；复用 Pharm lab/research.py 与 analysis.py；输出兼容旧 replay.py 的 experiment.json 及 12 表 | legacy-parity.log、sensitivity.json、network.zip |
| S2-03 结构审核、Vina 与 RMSD | v3/structure_review.py、redocking.py、api.py、store.py、worker.py、archive.py | redock.zip 包含原始与制备结构、全部姿势、引擎 stdout、运行参数与各姿势对照值 |
| S2-04 工作台 | frontend/src/PhaseTwo.tsx、ScienceViews.tsx、main.tsx；本地加载 Cytoscape.js 与 3Dmol.js | final-browser.log、final-viewer.log、frontend-build.log |
| S2-05 恢复与回归 | v3/tests/test_phase2.py、交付恢复程序 | pytest.log、offline-replay.json、交付文件摘要 |

在 workstation 目录用已激活的虚拟环境执行：

```bash
python -m pytest -q v3/tests
python -m v3.archive ../cases/network.zip
python -m v3.archive ../cases/redock.zip
python v3/vendor/pharm-lab/replay.py ../cases/network.zip
```

旧版兼容验证也已直接用未修改的首轮 Pharm 独立检出执行。科研包汇总、报告、结构和表格需逐字节重算一致。Vina 原始 stdout 和运行时间保留为首跑记录，按归档摘要核对；可复算输出比较不包含实时耗时。不同原生引擎版本或 CPU 浮点实现可能产生不同姿势，程序会报告差异。

## 状态变化与待办

P0-07 与 P0-12 在此次指定案例上已接入前端、Worker 与复算包。仅实现甘草/T2D 的研究网络和人类 DAPK1 的单一共晶重对接；任意新靶点、任意口袋、批量筛选与 Smina 统一调度尚待验证。两个案例彼此独立，DAPK1 不能据此列为甘草/T2D 已验证作用靶点。湿实验原始数据回流、多租户隔离、Windows 原生运行及历史数据的对外授权仍待完成。第二阶段的工程实跑证据可供总工程师独立验收。

第三方前端组件为 Cytoscape.js（MIT）和 3Dmol.js（BSD-3-Clause）；交付内保留随包许可证。原始科学快照只供项目内复算；公开分发 TCMSP、Enrichr/KEGG 等仍须逐源核对授权，参见 THIRD_PARTY_NOTICES.md。
