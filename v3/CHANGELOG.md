# V3.0 P0 首轮

## 竞赛材料：先写「不主张」，再写亮点 · 第五十一轮（2026-12-03）

`Z-01` 是最后一张卡，也是最容易变成宣传页的一张。写法上做了个交换：**「不主张」放在
演示脚本之后、材料清单之前**，把它当成正文而不是免责声明。

`v3/docs/COMPETITION.md` 的内容全部可核对：五个技术贡献各自附复现命令；能力清单分
「有证据」与「不能据此说」两列（例如 PLIP 16 条相互作用是真的，但不能说"该结构在溶液中
稳定"）；15 分钟演示脚本给出三条评委最容易现场验证的动作——超能力问句应被拒答、
不写审核人不给提交、打开"论文与成果"页看到的图表与行数全部来自 zip。

**不主张一节列了 7 项**：没有湿实验由本平台完成、没有真实复合物 MM-GBSA、没有 Smina 实跑、
没有神经嵌入检索、没有多租户鉴权、没有 Docker 本机验收、没有获得任何奖项。
写这一段比写亮点费劲，但它决定了这份材料能不能站住。

软著与原创性材料给了待办清单而不是成品：说明书可由 GATES+STATE 裁成，源代码清单仓库即清单
（60 个模块 / 63 个测试文件），原创性边界靠 `ORIGINALITY.md` + `THIRD_PARTY_NOTICES.md`，
参赛周期内的提交记录需单独导出；界面截图未生成，要起服务后截。

同期把台账数字更新到实测值：确定性套件 **875 passed, 3 skipped, 9 deselected**（联网用例清单
现在是 3 个模块 9 项）。

## 自由能：先决定「能不能说」，再决定「说多少」 · 第五十轮（2026-12-03）

`S-07` 的算术一行就写完了：ΔG = E_complex − E_receptor − E_ligand + ΔG_solvation，逐帧。
难的从来不是这个减法，是**这条轨迹有没有采够**。一个还在往下走的 5 ns 轨迹，均值同样会给出
一个很小的标准误——围绕一个继续跑就会变的数。把这叫"结合自由能"是本方法最常见的滥用，
所以这轮把门禁放在数字前面。

判据（全部写进结果，不通过的每条都单独列出原因）：

- **≥20 帧**，少于这个数不做块统计，`verdict=insufficient_frames`；
- **5 块均值**对比，趋势用最小二乘斜率 × 窗口长度衡量；
- **SEM 相对值 ≤0.10**、**窗口漂移 ≤0.15×|均值|**、**块间跨度 ≤2×0.15×|均值|**。

未通过时：`usable=false` + 原因清单；`headline()` 直接返回「不给自由能估计值：…」；
`figure()` **拒绝出图**——未收敛的剖面画出来一样好看，读者会从图上读出一个数。

单位必须显式声明（`kJ/mol` / `kcal/mol`）并做**隐式换算拒绝**：OpenMM 给 kJ/mol，文献常写
kcal/mol，静默换算是最容易被误读的一步。报告里还写死一句「即使判定为收敛，它也不是实验
结合自由能；MM-GBSA 是近似，无熵项」。

工具化：`python -m v3.free_energy --series energies.csv --unit kJ/mol`，表头固定为
`complex,receptor,ligand,solvation`（顺序有意义，不允许自由表头），收敛退出 0、未收敛退出 2。
实测 120 帧合成序列：`ΔG_bind = -100.22 ± 0.19 kJ/mol`，五块均值与漂移一并打印。

**状态是"部分"**：估计器、门禁、图、CLI 都有测试；但 MD 路线目前只跑 apo，
产出这三条能量序列需要 `S-06` 的配体参数化。不假装已经跑过真正的复合物 MM-GBSA。

## ELN 导出：把「没有设备」写进契约里 · 第四十九轮（2026-12-03）

`W-02` 要一份能被 ELN/LIMS 吃的结构化导出，并且**不许虚构已接设备**。这两件事其实是一件事：
契约要把"平台没有实验室"写成字段，而不是写成脚注。

`ycg.eln/1` 记录：实验（task/状态/时间/操作者与仪器，后两者缺省为 `null`）、项目（问题）、
计划（路线 + **审核人取自归档内 `review.json`**，不是另存一份）、计算证据（tables/figures/handoff）、
已审核实测结果、以及 `device_integration: {connected: false, instruments: [], note: …}`。

两条硬规则：

- **只导出已审核的实测**。未审核的回流是草稿，LIMS 导入草稿等于导入没人签字的数字；
- **不补默认值**。`operator`/`instrument` 由调用方给，没给就是 `null`——平台没做那台实验，
  不该填一个"看起来合理"的名字。

`validate()` 是可被下游依赖的：缺必需字段、schema 不符、`connected` 不是 false、
某条实测没有审核人、某条实测没有结果，都会抛错。端点
`GET /api/projects/{key}/tasks/{task}/eln`，任务未完成 → 409，任务不存在 → 404。

10 项测试：完整导出、设备声明、未完成任务拒绝、缺 summary 拒绝、无审核人时为 null、
三条 validate 拒绝路径、端点 200 与 404。

## 引擎对照：能问的问题只有一个，而它需要两个引擎 · 第四十八轮（2026-12-03）

`S-05` 想的是"Smina 实跑 + 与 Vina 对照"。先找二进制：`sourceforge` 的
`best_release.json` 在 windows 项返回 `null`，`gnina` 的最新 release 只有一个
2.1 GB 的 `gnina.cuda12.8.static`（Linux/CUDA）。**这台机器拿不到可用的 Smina。**

于是把能做的做掉，把不能做的写清楚。`docking.parity()` 回答的问题被收窄到一个：
**两套评分函数是否找到同一结合模式**——同受体、同配体、同盒子各跑一遍，比较顶层姿势的
重原子 RMSD（同一受体坐标系）。分数差只作为附带信息，报告里明写「不同引擎评分函数不同，
分数不可互相比较」，以及「单个体系不能推广」。

三处拒绝比一处计算更重要：

- **引擎不足两个**→ 报错并列出已安装引擎，说明不会用同一引擎跑两遍冒充两套评分函数；
- **原子顺序不一致**→ 报错并指出第几个原子不同，不按索引硬对齐（那会给不同原子算距离）；
- **原子数不同**→ 直接拒绝。

7 项测试覆盖：同一姿势 RMSD=0、已知平移精确测出 5.0 Å、顺序不一致被拒、单引擎被拒、
双引擎对照给出 2.0 Å 与分数差、输出不含原子数组、报告可序列化。

**状态写"部分"而不是"完成"**：实跑需要二进制，`BLOCKERS.md` 第 5 条记了探测证据。
装上 smina 后一条命令即可出对照表，届时这张卡才转成通过。

## GEO 取数：机械部分自动化，唯一需要判断的那步留给人 · 第四十七轮（2026-12-03）

`C-02` 之前的状态是：`omics` 路线能分析表达矩阵，但研究者得自己找到矩阵、解压、改表头、
手打分组表——转录错误正好从这里进来。这轮把**机械部分**做掉：检索、下载、解析、reshape，
只把**一个决定**留给研究者。

**分组绝不推断。** GEO 的样本标题是自由文本（`Lung Tumor_GT00006`、`Normal Lung_GT00006`）。
把标题自动变成 tumor/normal 会是整条流水线上最具后果的静默决定——下游每一个 p 值都建立在
它上面。所以 `group_candidates` 只报候选（标签 + 样本数），`to_uploads` 在拿到显式映射前
**拒绝运行**，报错里带上候选清单；未匹配样本、规则重叠、只剩一组，各自报错并点名，
不静默丢样本。丢弃必须显式选择，并计入 `n_samples_dropped`。

链路：`esearch` + `esummary` → `*_series_matrix.txt.gz` → 解析 `!Sample_*` 元数据与探针表 →
`gene,GSM…` 矩阵 + `sample,group` 表 → 直接通过 `omics.parse_matrix` / `parse_groups`。
下载走 `dataservices`（内容寻址缓存、离线开关、URL+sha256 记录）。`null` 作为缺失值转成空单元格，
列数不符的行计入 `skipped_rows` 而不是被忽略。

接口：`GET /api/geo/search`、`GET /api/geo/series/{gse}`（带分组候选与前 50 个样本，`max_rows`
有界预览并显式标记 `truncated`）、`POST /api/projects/{key}/geo`（写两份 upload）。

**Expression Atlas 没有接，原因写在 GAPS 里**：基因查询端点 `/gxa/json/expression` 当日返回 404，
而能返回 200 的 `/gxa/json/experiments` 忽略基因筛选、吐出 2.6 MB 全量实验元数据，做不了定向取数。
不接就不接，不留一个"看起来支持"的开关。

实测：GSE10072 检索命中 → 下载预览（`max_rows=200`）解析出 4 个样本、候选 `Lung Tumor`/`Normal Lung`
→ 分组规则产出 tumor/normal 矩阵，`omics` 的两个解析器都接受。18 项单测 + 3 项联网用例
（独立成 `test_omics_geo_live.py` 并加入 `NETWORK_MODULES`）。

## 检索评估：融合和词法打平，而这就是结论 · 第四十六轮（2026-12-03）

第三十九轮做了 LSA + BM25 的 RRF 融合，并在四个地方写「不是神经嵌入」。但"融合有没有用"
一直是形容词。这轮把它变成数字：`v3/eval_retrieval.py` 用一份**相关性由构造保证**的语料
（8 篇、每篇一个主题、10 条查询分 verbatim 与 paraphrase 两族），比较 lexical 与 hybrid 的
recall@1/3/5 与 MRR。

结果，照抄脚本输出：

```
lexical:verbatim   4  1.00 1.00 1.00 1.000
lexical:paraphrase 6  0.83 0.83 0.83 0.833
hybrid:verbatim    4  1.00 1.00 1.00 1.000
hybrid:paraphrase  6  0.83 0.83 0.83 0.833
```

**两种模式每一个指标都相同，top-1 十条全一致。** 不是融合坏了，而是这份语料太小：
LSA 只用了 7 维、解释方差 0.877，几乎没有留给同义泛化的空间。所以结论写成
「**并列是测量规模的结果**，既不能据此说 LSA 有用，也不能说它无用」——要下判断需要更大的
语料与人工标注，这在本机做不到，就如实留着。

唯一漏检的一条是强同义改写（"altered protein shape from a point change blocks drug binding"
对 T790M 段落），两族都没检回。这不是缺陷披露，是这份语料唯一真正难的题，也是"词法检索在
措辞差异大时会失效"的实例证据。

防自欺的三处设计：

- **漏检计入分母**：检不回的查询互惠名次记 0，不许从均值里消失（有专门用例断言分母不变）；
- **语料必须仍有难度**：用例断言 `diagnosis.misses` 非空，将来若分词器改动让语料变简单，测试会红；
- **报告由脚本生成**：`v3/docs/RAG-EVAL.md` 是 `python -m v3.eval_retrieval` 的输出重定向，
  不是手写表格，避免数字与代码漂移。

7 项测试覆盖结构、可复现、语料判别力、两族不重叠、口径限制必须出现在正文里。

## 标识解析落地，顺带修掉两个「文档说有、代码没有」 · 第四十五轮（2026-12-03）

`N-01`/`N-02` 要的是「不再只用 DOID」「自动解析写入身份块」。写之前先探了四个端点，
它们今天的状态是：UniProt 2.5 s、Ensembl 3.9 s、OLS4 1.2–8.2 s 正常；**ChEMBL 整站
HTTP 500**（连单条 `target/CHEMBL203.json` 也 500）。这决定了模块的形状。

`v3/resolve.py` 三条硬规则：

1. **多候选不选定**。ChEMBL 对一个登录号返回 3 个 SINGLE PROTEIN，或 OLS 对同一标签返回
   2 条同名条目时，字段留空并把候选全列进 `problems`。取第一行是「激酶家族成员悄悄变成
   目标靶点」的标准路径。
2. **查不到 ≠ 查不了**。`missing` 与 `source_unavailable` 是两个 code，后者带 URL、异常类型
   与尝试次数。今天 ChEMBL 的 500 就是这个用例的活证据：UniProt/Ensembl 照常解析，
   ChEMBL 字段空着并写明原因——空字段不会被读成"数据库里没有"。
3. **每个答案都能重算**。请求全部走 `dataservices`（内容寻址缓存 + 离线开关 + 摘要），
   `provenance` 逐条记 URL、params、sha256、取回时间。

**EFO 的坑**：OLS 的 EFO 本体对 T2D 返回的是 `MONDO:0005148`——因为 EFO 已并入 MONDO。
所以"在 efo 本体里查到了"并不等于"得到了 EFO 标识"。规则是 `obo_id` 前缀必须属于所查本体，
跨本体的结果记入 `notes`，**不写进 EFO 字段**。T2D 实测：`DOID:9352` + `MONDO:0005148`，
EFO 空并有说明。

实测：EGFR → `P00533` / `ENSG00000146648` / 符号 `EGFR` / tax 9606；ChEMBL 若可用则是
`CHEMBL203`，不可用则 `source_unavailable`。5 项联网用例 + 17 项注入式单测（含 HTTP 端点）。
联网用例单独成文件 `test_resolve_live.py` 并加入 `NETWORK_MODULES`，确定性跑法排除它。

### 顺带修掉的两个真缺陷

**① `YCG_HTTP_TIMEOUT` / `YCG_HTTP_RETRIES` 从来没被读过。** STATE、ACCEPTANCE、CHANGELOG
都写着"可覆盖超时与重试"，但全仓库只有三处提到它们：错误提示、`/api/system` 的回显、
以及一条断言错误信息含该字符串的测试。也就是说，用户照提示设了变量，行为一点没变——
而这正是 P0-21 声称"正确处理网络故障"的地方。现在 `with_env_overrides` 真正读取它们，
非法值忽略而非崩溃，且错误信息里的 `超时 read=2s`、`第 1 次` 就是生效值（已实测）。
有 4 项测试，其中一项专门断言"原策略对象不被就地修改"。

**② 取数层在 `v3.science` 之前不可用。** 传输层 `from lab import research` 依赖 science
导入时把固定版本 Pharm-Lab 塞进 `sys.path` 的副作用；先直接调 `dataservices` 会得到一个
深处抛出的 `ModuleNotFoundError`。现在 `vendored_transport` 自己把 `v3.bootstrap.PHARM`
放进 `sys.path`，目录缺失时给出「请先运行 python -m v3.bootstrap」。

## 验证可确定性：把唯一的联网用例标出来 · 第四十四轮（2026-12-03）

同一份代码，全量套件连跑两次都在 `test_identity_route` 上失败：一次是 ChEMBL 90 s 超时×3，
一次是 HTTPError；两次单独重跑都在 8 s 内通过。这是上游可用性问题，不是回归——但"重跑就好了"
不能当结论写进台账，否则下一个人看到的仍是红的。

做法是给联网面**建一份清单**，而不是撒装饰器：`v3/tests/conftest.py` 的 `NETWORK_MODULES`
现在只有一个成员（`test_identity_route.py`，它跑身份路线，实连 ChEMBL/UniProt/Open Targets）。
`pytest_collection_modifyitems` 依清单打 `network` 标记，并支持：

- `-m "not network"` → 不联网，确定性跑法（本轮 **795 passed, 3 skipped, 1 deselected**）；
- `YCG_OFFLINE=1` → 自动跳过并写明「YCG_OFFLINE=1：跳过联网用例」，断网机器不会把网络故障
  报成缺陷。

台账口径不变：全量（含联网）仍是主口径，联网失败**不当作通过项**采信——`docs/GATES.md`
同时列出两种跑法的原始输出与失败原因，让读的人自己判断。

## 剂量-响应：把「拟合成功」与「可辨识」分开 · 第四十三轮（2026-12-03）

`W-01` 要 4PL + CI。4PL 早就有，缺的是**区间**和**失败原因**，而这两样恰好是审稿人问的。

**EC50 区间**：非参数 bootstrap，重采样的是**实测浓度点**。之所以不重采样残差，是因为每个
浓度通常只有一个聚合值，没有组内重复可供重采样；假定一个噪声模型去补，就是给拟合凭空加了
它挣不到的假设。区间写 `ec50_ci95`，成功次数写 `bootstrap.successful`；成功不足一半时
**不给区间**并说明原因——少数成功算出来的百分位不是区间。

**一个我自己踩的坑**：如果某条件从 0.1 到 1000 一路平坦，`curve_fit` 会"成功"返回
`bottom == top` 与一个任意中点的 EC50（优化器没有约束，放哪儿都行）。这正是不该出现的
"编出来的曲线"。现在按幅度/尺度 < 1e⁻⁶ 或 R² 非有限**拒绝**，由 `explain_dose_failure`
报出「各浓度响应完全一致，曲线不可辨识」。回归用例覆盖四种拒绝原因：点太少、不同浓度太少、
非正浓度、响应恒定。

**图上不延伸**：`figures_wetlab.dose_response` 的曲线只在**实测浓度范围内**画（对数网格
120 点，端点即数据端点）。4PL 往外推很平滑、看着一样可信，这正是不能推的理由。EC50 标注
带区间；失败的条件写在图下方「not fitted: 条件（原因）」。

**中文标签在这台机器上是空白框**：matplotlib 没装 CJK 字体，中文 title/legend 会渲染成
缺字符框（既有图表一直都有这个 warning，只是没人看渲染结果）。所以本轮两张新图（剂量-响应、
PLIP 相互作用）的标签一律用英文，与仓库里其他图表一致。这不是偏好，是渲染正确性。

接口：`GET .../feedback/{token}/figure?kind=dose|paired`，未审核 409、记录无剂量序列 422、
未知 kind 422。

测试：`test_wetlab.py` 新增 8 项（区间覆盖真值、可复现、四种拒绝原因、结果含实测点）；
`test_figures_wetlab.py` 新增 5 项（四格式、区间与失败标注、无区间时明写、空序列拒绝、
端点 kind 校验）。

## PLIP 真跑：两处「装了也跑不通」的坑 · 第四十二轮（2026-12-03）

`S-04` 要求「装了→真实相互作用表+图；没装→如实记录」。此前 PLIP 只在单测里被 mock
过，真装上以后一次都跑不出结果。这次装上 `plip 3.0.1`，把三件事依次修掉。

**坑一：内网索引没有这个包。** `pip install plip` 返回 `from versions: none`，与第三十四轮
装 `pypdf` 时同因，走官方源 `-i https://pypi.org/simple` 装成。

**坑二：argv 一直是错的。** 原代码写 `plip -x receptor.pdb -y ligand.pdb -o .`，
但 PLIP 3.x 里 `-x` 是「生成 XML 报告」、`-y` 是「生成 PyMOL 会话」的开关，输入文件要用
`-f`。也就是说旧写法把两个开关当成了文件名——**只要 PLIP 存在就必然失败**，而 mock 测试
掩盖了这一点（mock 不看参数语义）。改成 `-f complex.pdb -o plip -t --nopdbcanmap
--maxthreads 1`，并把受体与配体合并成一个复合物文件。

**坑三：Windows 上 Open Babel 绑定加载到「哑」DLL。** 直接跑报
`pdb is not a recognised Open Babel format`。原因是 python 绑定按 PATH 顺序解析
`openbabel-3.dll`，而不在 PATH 前的那个副本没有格式插件（`SetInFormat('pdb')` 返回
False，`pdbqt` 却 True——这个不对称是定位的关键）。`resolve_plip()` 现在自己把
`<prefix>/Library/bin` 与 `<prefix>/Scripts` 前置，不依赖用户的外部 PATH。

**还有一处真 bug 是我自己写出来的**：把配体重写为 `LIG:Z:1` 时用字符串拼接
（`"HETATM" + serial + atom + ...`），PDB 坐标从第 31 列起，任何一处少一个字符都会让
整个配体平移。第一版就是这样报出 0 条相互作用——不是 PLIP 没找到，是配体被挪走了。
改为按列切片覆盖（`chars[17:20] = "LIG"` 这样），并有专门用例断言坐标列的浮点值不变。

数据取舍写进摘要，不藏在代码里：受体只保留 `ATOM`/`TER`，共晶配体与水作为 `HETATM`
被剥离并计入 `receptor_hetatm_dropped`（5AUW 为 281 条）——否则口袋里会有两个配体，
"这条相互作用属于谁"就说不清了。

实跑 5AUW 链 A / QUE：**16 条相互作用**（疏水 7、氢键 9），归档新增
`tables/plip_interactions.csv`（按类合并列，类名与残基在前）、`plip/report.txt`（PLIP 原文，
留作证据而不是塞进 summary）与 `figures/docking-interactions.{svg,png,pdf,tiff}`。
重原子 RMSD 仍是 0.7403 Å，与第三十三轮记录一致。

新增图 `figures_plip.interaction_map`：一残基一列、纵轴为 PLIP 报告的距离、颜色与形状各
表示类别；不报距离的类别画在下方独立带并注明，不摆假高度。图注写明「几何判据来自 PLIP，
不是结合强度」。

测试：`test_figures_plip.py` 9 项（含真跑 PLIP 一项，未装则跳过）+ `test_docking.py`
新增 5 项（argv 语义、空输入拒绝、列切片保坐标、蛋白剥离、报告解析）。全量见 STATE。

## 论文与成果中心：先能读，才谈导出 · 第四十一轮（2026-12-03）

`P-01` 要的是「归档列表 → 图表/Word/Excel/科研包下载」。归档早就有了，缺的是**能读的入口**：
此前只有「下载整个 ZIP」，评审要看到某张图，得先把包解开。

做法是让索引只描述、不改写：`v3/paper_outputs.py::scan` 走成员表，按用途分组 ——
图表按 stem 归并（`target-venn` 的 svg/png/pdf/tiff 是同一条目，格式按 svg→png→pdf→tiff 排，
因为论文要矢量、TIFF 最大放最后）；CSV 的行数**从文件里数**，读不出来时给 `null` 而不是 0；
归类不了的成员进 `other` 照实列出，不丢。索引里没有任何一个数字是重算出来的。

服务层只做两件事：`GET .../artifacts` 返回索引；`GET .../artifact?path=` 取单个成员。后者的约束
比前者重要：

- 只能取**该归档已存在**的成员（先校验路径，再按原名查 zip 目录，`tables//x.csv` 不会被当成
  `tables/x.csv` 的别名）；`..` 与绝对路径直接 422；
- 一律带 `X-Content-Type-Options: nosniff` 与 `CSP: sandbox; default-src 'none'`。
  归档里的 SVG 是**别人上传或生成的文件**，不能让它在本站源里变成脚本；
- 要下载就 `download=true`，`Content-Disposition` 随之从 inline 变 attachment。

前端 `OutputsCentre.tsx` 只读这两个端点：图直接内联预览（PNG/SVG），表格给行数与大小，
报告与记录按「报告先、机器记录后」排序，卡片/KNIME/对接结构/输入来源收进折叠区。
空态写「还没有已完成的任务」，不摆假图。

一处刻意的取舍：**不做服务端重绘**。若图表没被路线画出来，页面就显示「该归档没有图表」，
而不是拿表格数据现画一张看着像的图 —— 那会让评审看到的图与归档里的不一致。

测试：`test_paper_outputs.py` 12 项（归并顺序、表头-only 表为 0 行、重复成员报错、
三种越界路径、截断标记、真实组学归档的行数、内联 CSP 与 attachment 切换）。
`tsc --noEmit` 与 `vite build` 通过。

## 批次校正：位移估计错了，组间对比会被抹掉 · 第四十轮（2026-12-03）

`C-01` 要求「批次效应校正（报告 + 校正两态，校正方法写明）」。本批写完后有一个用例失败，
查下去不是用例写错，而是**方法本身写错**：

原实现按「批次 × 分组」单元**减去该单元自身均值**。文档里写的是「保留组间对比」，
可一旦每个单元的均值都被压成 0，所有分组的均值就都是 0 —— 下游差异表达得到的
组间差必然为 0。也就是说：代码把要保护的东西删掉了，而注释声称它保住了。

正确估计是**位移**，不是**水平**：

```
offset(批次 b, 分组 g) = mean(单元 b,g) − mean(分组 g 在所有使用批次上的全部样本)
```

减去的是「这个单元比它所属分组的整体水平高出多少」，分组总均值因此逐位不变。
数学上必然成立（各批次偏移按样本数加权求和为 0），代码里不靠推导，直接把
最大偏离算出来写进 `group_mean_max_shift`（实测 0.0），让审核者看数字而不是看保证。

由此带来的判定变化：

- **单样本单元不再自动放弃**：能不能估位移，取决于该分组是否出现在 ≥2 个批次，
  而不是单元里有几个重复。`test_single_sample_cells_are_left_alone_and_named`
  期望的正是这个语义（只有 `other` 组只存在于 B 批次，故只有 `d1` 不可分离）。
- **完全混杂时不动数据**：所有对照在 A、所有病例在 B，位移与生物学是同一个数。
  此时校正后应当**与原始数据逐位相同**，而不是"照跑一遍但结果干净"。
  原来的勾子断言的是后者（`max abs == 0`），已改为 `assert_frame_equal`
  并检查每个单元 `corrected is False`。
- **新增决定性用例** `test_a_real_group_difference_survives_the_correction`：
  真值对照 10 / 病例 20、B 批次 +5 位移。旧实现会把它压成 0 差，
  新实现给出 12.5 对 22.5（差 10）且 A/B 两批彼此一致。这条用例是这次修改的判决书。

报告新增字段：`cells[].reference_batches`（这个单元的位移参照了哪些批次）、
`group_mean_max_shift`（分组均值的最大位移，应恒为 0）。

仍是**不是 ComBat**：无方差/尺度校正、无协变量、无经验贝叶斯收缩；这批文字原样保留。

测试：`v3/tests/test_omics_batch.py` 8 项通过；全量 `760 passed, 3 skipped`。

## 语义检索：LSA + BM25 融合 · 第三十九轮（2026-12-03）

§12 要求语义检索。本机的诚实约束是：没有 `sentence-transformers`，**`huggingface.co` 也不可达**
（2026-12-03 探测超时）。三条路里选第三条：

1. 装个"语义"开关、实际退化成 BM25 —— 假功能，不做；
2. 什么都不做 —— 缺口留着；
3. **用能离线跑的真语义方法**：`v3/semantic.py` 做 TF-IDF → TruncatedSVD（LSA），
   与 BM25 用 RRF 融合。

LSA 捕捉共现结构（同上下文出现的词彼此靠近），BM25 捕捉词形；两者互补。但它**不是神经嵌入**，
对同义改写的召回只是部分——这一点写在 `available()`、`summarise()`、路线报告和本文里，
四处都写，免得被读成"我们上了 transformer"。

防伪设计：

- **逐条可审计**：每个命中同时给 `lexical_rank` 与 `semantic_rank`，审核者看得出这条是靠词形
  还是靠共现进来的；
- **小语料自动退化**：段落少于 4 个时 SVD 是噪声不是结构，于是退回词法并写明原因
  （`ranking.effective == "lexical"` + `reason`）；
- **神经模式明确拒绝**：`mode="neural"` 抛错并给出安装命令与"HF 不可达"的事实，
  不返回一个"看起来像语义检索"的结果；
- **确定性**：SVD 固定种子，融合基于排名（不基于分数尺度），同语料同查询必得同一顺序。

接线：`literature` 路线改用融合排序，`summary.local_literature_index.ranking` 记录
请求模式 / 生效模式 / 权重 / 各段 rank；报告仍写「不是神经语义检索」。

**一处由测试纠正的措辞**：我把报告改成「不是神经嵌入」，结果 `test_literature` 失败——
它要求报告明确写「不是神经语义检索」。测试是对的，那句话才是读者需要的判断；
已改成两者都写（"不是神经语义检索，更不是神经嵌入"）。

测试新增 `test_semantic.py` 11 项。

## 角色编排：选谁与为何跳过 · 第三十八轮（2026-12-03）

`v3/orchestrator.py`（新）。指令对智能体的要求是**三句话**，不是一句：选哪些分析、
为什么选、为什么跳过其余。只给步骤列表，就等于让每一项研究都悄悄走同一条流水线。

**核心不变量**：每个角色恰好出现一次——要么在 `steps`（带触发理由），要么在 `skipped`
（带跳过理由），`steps ∪ skipped` 覆盖全部 8 个角色。`check()` 断言这一点，
以后往 `agents.py` 加角色而忘了更新规则表，会立刻失败而不是被静默漏掉。

选角依据：路线（`ROUTE_ROLES`）+ 问题关键词（`KEYWORDS`，理由里会写出命中的词）；
`has_data` 只能**增加**角色，不能移除路线要求的角色——上传了矩阵不等于组学可以跳过。

**拦截而非硬编**：临床疗效 / 毒副作用 / 「保证有效 / 一定有效」类问题直接 `blocked`，
`steps` 为空、全部角色进 `skipped`，并写清"需要研究者改写问题"。
拦截只用于平台确实做不到的事，不用于"我不确定"。

**确定性，不是模型调用**：这一步决定花多少钱、跑哪些分析，用可审计、零成本的规则比用
模型更合适；模型的重排/否决以后可以加，但不能是唯一决定者。

**接线**：审核通过时把 `role_plan` 写进任务记录，随科研包归档——审阅者事后能看到
本次为什么选这些角色、为什么跳过其余，而不是靠猜。`GET /api/agents/plan` 只读查询。

**一处测试教训**：阻塞词最初按字面枚举（`保证有效`），而真实问法是「保证这个药**一定有效**」，
匹配不到。补了常见变体（一定有效 / 肯定有效 / 确保有效…），因为按短语枚举永远差一个说法。

测试新增 `test_orchestrator.py` 18 项（覆盖面、跳过理由、关键词、数据加成、拦截、`check()` 反例、
归档记录、HTTP 端点）。

## 八专业角色 · 第三十七轮（2026-12-03）

阶段二第一张卡。`v3/agents.py`（新）：文献 / 假设 / 药理 / 组学 / 药物设计 / 结构 / 实验 / 审查
八个角色，各自有独立的 `allowed_tools`。

三条设计约束：

1. **双向过滤。** 发给模型的工具表已按角色裁剪；返回的每个 `tool_calls` 再逐条复核。
   只在发出时裁剪不够（模型可能记得别处的工具名），只在返回时校验也不够（白花 token）。
   越权调用抛 `RoleError`，例如 **reviewer 调 `propose_plan` 会被拒**——这条有独立测试。
2. **文本不等于证据。** 结果里 `text` 与 `tool_calls[].result` 分列，`caveat` 明写
   「text 未经核对；任何数值必须来自 tool_calls」。平台自己的计算与模型的话不混在一起。
3. **没有模型就不产出。** 无密钥、无本地服务时 provider 调用直接报错；角色不会输出占位答案。

另外：`GET /api/agents` 只读展示角色与权限（不含密钥），用于人工核对权限模型。

配置健壮性：`ensure_ready()` 会校验每个角色的允许工具确实已注册——角色声明了不存在的工具时
在启动期就报错，而不是等到「模型从没用过它」才发现。

测试新增 `test_agents.py` 16 项（角色声明、双向隔离、越权拒绝、参数错误、账本记账、HTTP 端点）。

## P0 门禁台账 · 第三十六轮（2026-12-03）

**`docs/GATES.md`（新）**：25 条门禁逐条判定，并给每条一个**能直接跑的复现命令**。
汇总 **通过 20 · 部分 5 · 未通过 0**。

台账刻意分三列：判定（结论）、证据（去哪儿查）、本轮复测（这个结论是现在验的还是早先留下的）。
没有第三列，台账就会退化成"我们觉得做完了"。

**本轮把 11 条命令逐条跑了一遍**，不是引用旧结论：

```
test_studio.py -k headless                  1 passed
test_studio.py -k "cancel or resubmit"      2 passed
test_hardening.py -k "host or header"       6 passed
test_handoff.py                            30 passed
test_offline_pack.py + test_pdf.py          22 passed
test_llm_layer.py                          20 passed
test_entities.py                           31 passed
test_gnn_route.py -k report                 2 passed
test_dataservices.py                       17 passed
test_route_structure.py                     4 passed
test_redock_engine.py                       5 passed
```

**五条「部分」都写清了缺什么**，没有一条用"基本完成"糊过去：

| 门禁 | 缺口 | 归属 |
|---|---|---|
| P0-09 / P0-10 | 云端 provider 密钥；LLM 联网规划未复测 | 外部条件 + M-01/M-02 |
| P0-11 | 跨*路线*自动编排未做（单路线内跨引擎已成立） | M-02 |
| P0-22 | 无多租户鉴权，默认单机 | 未排卡 |
| P0-24 | Docker / 多用户部署未实跑 | 外部条件 |

**顺手修掉一处口径漂移**：`STATE.md` 早先写"`tests/test_task_runtime.py` 在 Windows 跳过一项"，
但仓库里**没有这个文件**；生命周期用例实际在 `test_studio.py`（cancel / resubmit）与
`test_hardening.py`（并发 approve 拒绝）。台账按真实文件写，不再引用不存在的路径。

## 端到端演示与回归测试 · 第三十五轮（2026-12-03）

阶段一开始：先做能证明「整条链路真的成立」的东西，而不是继续加功能。

**`v3/e2e_demo.py`（新）** 起真实的两个进程（`uvicorn v3.api:app` + `v3.worker`），在
**全新临时工作区、离线**条件下走完：建项目 → 人工审核 → worker 执行 → 读结果 → 下载科研包
→ **逐成员复算**。失败时非零退出并打印子进程日志尾部；退出时终止两个子进程。

实跑（258 s）：

```
服务就绪 5.2s · GET / 200 · 13 条路线 · 项目 201 · 审核 201
任务 complete（165 s）· 结果 200 · 科研包 2,544,892 字节
archive.verify → byte-identical · 6 成员全一致 · 偏差 0.0
```

**演示立刻抓出两个只有真跑才暴露的缺陷**——这是它最大的价值：

1. **API 的 `Options` 模型 `extra_forbidden`**：`epochs` 等参数在 HTTP 层直接被 pydantic 拒绝，
   新路线的可调参数根本进不来。已补 `epochs / n_generate / temperature / threads / projection`。
2. **`store.submit` 的「路线→允许参数」白名单漏了新路线**：审核返回 `409 当前路线不接受附加计算参数`。
   已补 `generate` 分支（边界 + 整型校验），并给 `screen` 补 `projection`。

根因是同一个参数要在三处各校验一次（pydantic → store → 路线自身）。**漏一层，功能就等于没有**，
而单元测试全绿也发现不了——只有从 HTTP 边界真正传一次才知道。

**`v3/tests/test_e2e_flow.py`（新，10 项）**：同一链路压进 pytest（TestClient + 单次 worker），
断言归档成员集合、`byte-identical`、`source-index` 与 `sources/corpus.csv` 的哈希一致、
交接未签署、反馈初始为空、以及 worker 锁不残留。

**一条自己造的 bug 也记下来**：E2E 测试最初直接把 `YCG_WORKSPACE` 写进 `os.environ` 且不恢复，
污染了同一会话后续测试（`test_gnn_route` 出现 8 error + 2 fail，因为它在临时目录里找不到缓存数据）。
已改为 `pytest.MonkeyPatch` + teardown `undo()`，并在注释里写明原因——测试互相污染比功能 bug 更难查。

**文档**：`docs/E2E-DEMO.md` 收录本次真实转录，并明确列出这个演示**不证明**什么
（没有点浏览器、没有真实 LLM 联网、没有真实湿实验数据、质量指标不代表正式运行、只覆盖一条路线）。

## PDF 后端落地（解除第三十三轮阻塞）· 第三十四轮续（2026-12-03）

第三十三轮把 PDF 记成了阻塞：三个后端都没装，内网 PyPI 镜像返回 `versions: none`。
诊断结果不是没网，是**镜像源的问题**——改用官方源即可：

```
pip install -i https://pypi.org/simple --no-deps pypdf     # pypdf 7.2.0
```

装上后真实 PDF 立刻可验证（matplotlib 生成，带文本层）：

```
pages 1 · chars 125 · empty 0 · backend pypdf
text 含 "T790M mutation removes the covalent anchor" 与 "C797S and MET amplification"
无文本层的 PDF → PdfError（提示 OCR），不是空字符串
```

**顺带修掉一个真实缺陷**：装后端之后，损坏的 PDF 会让 pypdf 抛它自己的异常，接口因此返回 500。
现在 `extract` 把后端异常统一转成 `PdfError`，损坏文件是 **422 + 原因**，而不是服务器崩。
这条是装上前端时看不见、装上后才暴露的问题，也正是"桩覆盖"不能替代真跑的原因。

新增 3 项真实 PDF 用例（文本层抽取、无文本层拒绝、过短下限），`requirements.txt` 补
`pypdf==7.2.0`、`torch==2.5.1`、`torch-geometric==2.8.1`；`BLOCKERS.md` 第 0 条标记解除。

## 科研编排画布 · 第三十四轮（2026-12-03）

**`frontend/src/Workflow.tsx`（新）**，新增「科研编排」中心，用 `@xyflow/react` 13.0.3 画路线图。

一件必须先说清的事：**没有步骤级进度就不画步骤级进度。** 平台只上报任务级状态与一串进度消息，
并没有"第 2 步完成、第 3 步进行中"这种数据结构。按节点序号涂绿是最容易做、也最容易骗人的实现，
所以画布只做三件事：按 `/api/routes` 的登记顺序列出节点、显示当前任务状态、并明确写出
"平台只上报任务级状态，不做步骤级进度推断；每步产出以归档为准"。

- 节点来源：`GET /api/routes`（后端 `science.ROUTES`），前端不硬编码步骤；
- 空态：没有路线/没有任务时显示"尚未选择研究路线，也没有可展示的任务"，不画假节点；
- 依赖：`@xyflow/react` 13.0.3（MIT，React 19 兼容），已记入 `THIRD_PARTY_NOTICES`；
- 构建：`npm run build`（`tsc --noEmit && vite build`）通过，产物 `dist/assets/index-*.js` 含该组件与标签。

Python 侧本轮无改动，全量仍 `694 passed, 3 skipped`。

## 路线级离线包与 PDF 路由 · 第三十三轮（2026-12-03）

**① 路线级离线包。** `export_route(pack, archive)` 把范围定在**该次归档运行自己的
`source-index.json`**，而不是一张手工维护的 路线→URL 表——表会在某条路线新增数据源的那一刻
过期，而过期的表生成的包**仍然能通过校验**，然后在断网现场中途死掉。

- 覆盖是硬条件：该次运行读过的条目只要有一条不在缓存里，导出就失败，点名摘要并给出该次运行涉及的 URL；
- `pack.json` 里记 `scope`（route / task_id / archive 名），读的人一眼知道这包不是全量缓存；
- CLI 新增 `export-route <pack> --archive <zip>`；
- 校验与安装路径完全复用（逐条 SHA-256、内容寻址），篡改单个 blob 仍被抓到。

**② PDF 不再被当作文本。** 上传接口原先对 PDF 直接 `decode("utf-8")` 后拒绝。现在按
`%PDF-` 魔数路由到 `v3/pdf.py`：

| 情形 | 结果 |
|---|---|
| 有文本层 | 逐页抽取，返回页数、空页数、逐页字符数 |
| 加密 | 明确「已加密」 |
| 无文本层（扫描件） | 明确「需要 OCR」，**不返回空字符串冒充成功** |
| 单页解析失败 | 该页记空，其余页保留 |
| 没有后端 | 报出安装命令，不做降级解析 |

后端按 `pypdf` → `PyPDF2` → `pdfminer` 固定顺序探测，用了哪个写进结果——不同后端连字符断行
处理不同，会改变切分出的段落。

**一条诚实的阻塞**：本机三个后端都没装，且 PyPI 镜像返回 `versions: none`，装不上。
所以决策逻辑用注入桩覆盖 10 项，**真实论文 PDF 的抽取尚未实跑**，已记入 `BLOCKERS.md` 第 0 条。
既有测试 `test_paper_upload` 的断言也随之改动：以前断言「UTF-8」，现在断言走的是 PDF 路径。

**测试**：新增 `test_offline_pack_route.py` 8 项 + `test_pdf.py` 10 项，另拆出一项非 PDF 二进制用例；
全量 `694 passed, 3 skipped`（675 → 694）。

## 投影方法与两张缺失图表 · 第三十二轮（2026-12-03）

三件事，都不靠新增依赖才能成立。

**① UMAP 可选，但「没跑 UMAP」必须看得见。** `chemical_space(projection="pca"|"umap")`：

| 情形 | 行为 |
|---|---|
| 装了 `umap-learn` | 走 UMAP（jaccard、n_neighbors 15、min_dist 0.1、seed 0），参数写入 `projection.parameters` |
| 没装 | **退回 PCA**，写 `projection.available=false` + 原因 + 安装命令；`note` 以「请求的是 UMAP，但…」开头 |
| 未知方法 | 直接报错，不静默降级 |

轴标签与图标题都从**实际执行的方法**生成（`UMAP-1/UMAP-2` 或 `PC1 (12.3%)`），
所以归档里不可能出现「看起来像 UMAP、其实是 PCA」的图。默认仍是 PCA：确定性、可读解释方差。
本机没装 `umap-learn`，真实 UMAP 分支用注入桩覆盖，连同降级与本图标签共 8 项测试。

**② GSEA 图。** `figures.gsea` 读 `tables/gsea.csv`，按 |NES| 取前 15 画水平条，
q≤0.05 高亮、零线可见，出 `omics-gsea` 四格式；`omics_route` 只在 GSEA 表存在时渲染。
被跳过的基因集**不画成零柱**——那是给没跑过的检验造结果。

**③ 湿实验统计图。** `v3/figures_wetlab.py::paired_effect`：左 panel 逐样本配对哑铃图，
右 panel 均值差 + 95% CI；组间方差为 0 时明写 `CI not estimable`，不画零宽区间。
新端点 `GET .../feedback/{token}/figure` 返回 PNG，**只对已审核记录出图**（未审核 409），
数值直接取自归档 `result`、不重算，所以图和统计不可能各说各话。

**测试**：新增 `test_projection_figures.py` 8 项 + `test_figures_wetlab.py` 6 项；
全量 `675 passed, 3 skipped`（661 → 675）。

## 分子生成接入 · 第三十一轮（2026-12-03）

**`v3/generate.py`（新）**：字符级 SMILES 语言模型（LSTM，emb 64 / hidden 128 / 2 层），
外加它的**审计口径**——两者一起交付，因为「生成了 500 个分子」听起来像结果，其实不是。

口径上的四条硬约束：

1. 每个比例都带分母；**非法结构计入有效性分母**，不剔除。剔除会把「我们生成了垃圾」
   改写成「我们生成了 93% 有效的分子」。
2. 新颖性用**规范化精确匹配**，不是新化学；骨架新颖率单独报告——一个串可以是新的，
   却坐在语料已经占满的骨架上。
3. 语料的 `pIC50` 列**不参与训练**，输出里**没有任何活性列**；报告首段即写「这不是活性预测」。
4. 超长序列直接剔除不截断（截断后的串往往是另一个甚至无法解析的分子），剔除条数入卡。

**实跑（20 轮，8 线程，语料 10,203 条 → 保留 10,127 条，词表 41）**

```
T=0.8: 有效性 38.3% (115/300)  唯一性 93.0%  新颖性 85.0%  骨架新颖 58.2%  多样性 0.765
T=1.0: 有效性 17.7% ( 53/300)  唯一性 100%   新颖性 86.8%  骨架新颖 66.7%  多样性 0.775
漏斗: 可解析 300 → Lipinski → 无警报 → 与语料不重复 → 同时满足若干
```

温度越低越合法、越高越多样，这是可解释的取舍，所以 `temperature` 作为选项入归档，
默认取 0.8。**有效性 38% 说明模型容量与训练量不足**，报告如实这么写，而不是归因于「语料难」。

**一条测出来的复现结论**：8 线程训练两次权重逐位相同；1 线程与 8 线程**不同**。
因此线程数写进卡片与设置，重放必须同线程数——这条写进了报告与模型卡，不靠口头约定。

**归档复算**：6 个成员（`model.json`、`summary.json`、`report.md`、`handoff.json`、
`tables/generated.csv`、`tables/generated_candidates.csv`）`verdict: byte-identical`。
第一次验收失败过：重放时选项落在 `approved_plan` 里而不是记录顶层，于是按默认 300 条重跑，
差异被如实报成 divergent；改成与 worker 一致的顶层 `options` 后逐位一致。

**测试**：新增 `test_generate.py` 26 项 + `test_generate_route.py` 13 项。

## 靶点专属 GNN 接入 · 第三十轮（2026-12-03）

环境核实：`torch 2.5.1` 与 `torch-geometric 2.8.1` 已装在 `ycg-v3` 环境里
（均为 CPU 构建，`torch.version.cuda is None`；GPU 存在但不参与训练）。
GAPS 里「缺 PyTorch / 缺 PyG」两条结论因此**已过期**，本轮改正。

**先审计，后否决。** `utils/teach_lab.py::train_gnn_model` 用的是随机分层 8:2 划分：
同一 Murcko 骨架会同时出现在训练与测试两侧。这是 P0-A 明令禁止的数据泄漏，
换个名字也不能把它变成留出估计。它的原子特征还把原子序数与原子质量当连续标量输入。
因此该函数**一行业务代码都没被搬进 V3**，只保留在历史模块里。

**`v3/gnn.py`（新）**，三条硬约束：

1. 划分与 `v3/model.py` **完全同一过程**（非手性 Murcko + `GroupShuffleSplit(seed=42)`），
   并把留出集算成 `split_signature`；实测两条路线的留出分子**逐分子相同**，
   骨架交集为 0。两个模型的指标因此可以并排，而不是"各自切分后的近似对比"。
2. 权重以**纯数字**导出（42 个数组、38,087 个参数），不是 pickle：
   归档脱离训练环境也能打开、能重算、不会被反序列化成代码执行。
3. 验证集只从**训练骨架**里切（seed 7），早停不碰留出集；否则 best epoch 是泄漏的产物。

**实跑（`chembl_egfr_activities.csv`，1606 分子清洗后）**

```
留出 278（228 阳性 / 50 阴性），骨架交集 0
GNN  ROC-AUC 0.8894 · AP 0.9731 · 平衡准确率 0.8130 · 15 轮（最佳第 3 轮）· 38,087 参数
RF*  ROC-AUC 0.8768 · AP 0.9673 · 平衡准确率 0.5500   （*同一留出集，见 egfr_rf）
```

平衡准确率的差距主要来自森林的阈值未校准（0.5 处偏向阳性），**不是**"GNN 更好"的证据；
两者都基于同一历史快照的单次骨架留出，都不构成前瞻性性能。

**归档与复算**：`gnn` 路线产出 8 个成员（`model.json`、`tables/model_membership.csv`、
`summary.json`、`report.md`、`handoff.json` + 三张卡），`archive.verify` 判定
`byte-identical`，8 个成员全部逐位一致。两次独立训练得到的 `model.json` 也逐位相同。

**一处诚实性修正**：墙钟耗时原先写进模型卡，导致每次重放必然分叉。它不是科学证据，
已从卡片与摘要中移除（改由任务运行时记录），并在 code comment 里写明理由。

**测试**：新增 `test_gnn.py` 24 项 + `test_gnn_route.py` 10 项；全量
`622 passed, 3 skipped`（原 588 + 新增 34）。

## KNIME 列定义导出 · 第二十九轮（2026-12-02）

§09 列出「KNIME 兼容导出」，此前既没有文件也没有说明。KNIME 读 CSV 本身不难，
真正会在导入时出事的是**列类型**：化学 ID 被当数字会丢前导零，含空值的数值列会变成字符串。

**`v3/knime.py`（新）**，每个归档自动附加两个成员：

- `knime/columns.json`：逐表逐列推断 `long` / `double` / `boolean` / `string`，
  带 `missing` 计数与 `reason`（为什么是这个类型），并写明推断规则；
- `knime/README.md`：CSV Reader 具体步骤（分隔符、引号、编码、Spec 页签），
  以及「ID 列一律设 String」的原因。

类型**从归档值推断**，不是人工声明；`missing` 只计数不填充——「0 缺失」和「有缺失」在
KNIME 的统计节点里行为不同。没有 CSV 表格的路线（如 `target`）写一份说明，
而不是生成一个空 schema 假装导出成功。

**实跑**

```
egfr_rf（YCG_OFFLINE=1）  complete 复算通过   归档 30 成员
knime/columns.json · knime/README.md
model_membership: 1606 行
  molecule_chembl_id string / smiles string / label long / scaffold string / split string
  heldout_score double missing=1328   ← 训练行本来就没有留出分数，不是数据损坏
target（无表格路线）  complete 复算通过   归档 14 成员 → 仅 knime/README.md（写明未生成列定义）
```

作为 captures 写入，因此不参与逐位复算。

**测试**：新增 `test_knime.py` 8 项（整数/浮点/布尔/字符串区分、前导零 ID 落为 long 且记录理由、
缺失计数、混合值降级字符串、整列为空、确定性、无表格路线给说明、空表报错）；
全量 **588 passed / 3 skipped**（93.14 s）。

**文档**：GAPS 的 KNIME 行改为已具备、FEATURE_MATRIX 新增行、STATE 新增小节、
ACCEPTANCE 测试数同步。

## 两侧靶点 Venn + 路由结构守卫 · 第二十八轮（2026-12-02）

GAPS 里 Venn 一直标着「未开始（有明确原因）」：归档只有交集表，画 Venn 就是估计。
本轮先把**两侧**补齐，再画图。

**`tables/target_sets.csv`**：`network` 与 `herb_disease` 两条路线输出
`side=drug|disease` + `gene` 的长表。新增成员属于 `added_members_not_in_archive`，
旧归档仍可复算。

**`figures.venn_targets`**：从这张表重算两侧计数与交集，出 `target-venn` 四格式；
表缺失或只有一侧时**不出图**（返回空），所以旧归档不会被一张估算的图污染。

**实跑（`YCG_OFFLINE=1`，走已装离线包）**

```
herb_disease  complete 复算通过   归档 26 成员
tables/target_sets.csv · figures/target-venn.{svg,pdf,tiff,png}
tables/intersection.csv 42 个基因
```

**过程中自己造成并修掉的一个结构事故（记录下来）**

用脚本把 `_target_sets()` 插到 `network.analyze` 与 `science.run` 的**函数体中间**，
于是函数体被从插入点切断：后面的几百行变成助手函数里的不可达代码，`run` 变成返回 `None`。
表现是任务 `failed: TypeError: 'NoneType' object is not a mapping`，而单元测试当时仍全绿
（因为没人测「run 返回了什么」）。修复方式是把两个助手移到模块末尾，并新增
`test_route_structure.py` 4 项守卫：`science.run` 仍含 `def table(`、`network.analyze`
仍含 `return outputs`、未知路线仍被拒、两个助手在模块级可调用。

**测试**：新增 `test_venn.py` 4 项（计数来自表、无表不出图、单侧拒绝、重复基因不放大）
+ `test_route_structure.py` 4 项；全量 **580 passed / 3 skipped**（104.79 s）。

**文档**：GAPS 的 Venn 行改为已具备并删掉「有明确原因」、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 本地文献索引：上传 / 分段 / BM25 / 去重 · 第二十七轮（2026-12-02）

§12 要求「用户上传论文、文献分段、检索重排序、文献去重」。此前 `rag.py` 只有 Europe PMC
题录关键词检索，用户自己手上的综述完全进不了平台。

**先划清边界**：没有 embedding 模型，也没有向量库。所以本轮做的是**词法**能力，
并且在方法名、摘要 note、报告正文三处都写「词法检索，不是神经语义检索」——
把 BM25 叫成语义检索是最容易犯、也最难被发现的错。

**`v3/rag_index.py`（新）**

| 能力 | 实现 |
|---|---|
| 分段 | `split_text`：按段落切；超长段在句末切，找不到句末则硬切并标 `hard_cut`；**短段落保留**——一句话可能就是答案（第一版丢掉了它，检索直接返回 0 条，被测试抓到） |
| 检索 | `BM25`（k1=1.5, b=0.75）：拉丁词小写切分 + 中文二元组；`search` 返回 rank/score/chunk_id/source/text |
| 去重 | `dedupe`：DOI → PMID → 归一化标题，归并后保留 `merged_from` 来源链并返回合并数 |

**接线**：`POST /api/projects/{key}/paper-files`（UTF-8 文本、≤5 MiB、≥40 字符；PDF 字节被拒
并提示先转文本）；`literature` 路线在拿到题录后，对上传文献建索引并出
`tables/passages.csv` + `summary.local_literature_index`，报告追加「本地文献（用户上传）」小节。
Worker 为 literature 路线装载上传件（`load_papers`），因此上传→审核→运行链路是通的。

**实跑（HTTP + 真实 Worker）**

```
project 859bea9e…   upload 201  chars 258  sha 2e1e70ae…
RESULT complete 复算通过   归档 12 成员
local_literature_index: n_documents 1 / n_chunks 4 / n_hits 3
  method BM25（拉丁词 + 中文二元组；词法检索，不是神经语义检索）
passages.csv: 1 0.508832 egfr-resistance-review.txt#1 …
              2 0.318735 egfr-resistance-review.txt#2 "…T790M 突变在 ATP 口袋入口…"
```

**测试**：新增 `test_rag_index.py` 8 项（分词、分段与短段保留、句末切分、BM25 命中、
空查询/空语料拒绝、去重与 merged_from、标题归一化、方法自述）、`test_paper_upload.py` 3 项
（UTF-8 接受、二进制拒绝、过短拒绝）、`test_literature.py` 2 项（上传后索引与口径、无上传时保持纯远程）；
全量 **572 passed / 3 skipped**（103.04 s）。

**文档**：GAPS 的上传/分段/检索/去重四行据实改写（语义检索仍标未开始）、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 前端四中心 + 系统自检 · 第二十六轮（2026-12-02）

§17 要求把单页工作台拆成功能中心。此前是一个页面 + 路线下拉：文献结果、证据摘要、环境状态
都要靠翻归档才知道。本轮拆出四个入口，全部接真实接口。

**`GET /api/system`（新）**

返回 Python 与包版本、实现文件摘要、已装/支持的对接引擎、Open Babel 与 PLIP 的路径、
可选组件（openmm / shap / python-docx / openpyxl）的布尔值、离线与缓存策略。
**只报「有/没有」和路径，不返回任何密钥**——有测试逐个关键字断言。

**`Centers.tsx`（新）**

| 入口 | 内容 | 数据来源 |
|---|---|---|
| 科研工作台 | 原有 11 条路线流程、计划审核与结果视图 | 不变 |
| 文献中心 | 检索词 + 审核人 → 建项目 → 审核 → 轮询 → 题录表（#/声明类型/标题/PMID/DOI/年份） | 同一套 `/api/projects`，**不绕过审核门禁** |
| 证据中心 | 任务 × 模型 ID × 数据卡/模型卡摘要 × 加性残差 × 科研包下载 | `/projects`、`/result` |
| 系统管理 | 版本、引擎、Open Babel/PLIP、可选组件、取数策略、实现摘要 | `/api/system` |

侧栏新增「功能中心」导航，主区按中心切换；工作台原有 JSX 整体包进一个分支，行为不变。

**实跑**

```
GET /api/system → 200
  routes 11 · engines installed ['vina'] · open_babel True
  optional {openmm: True, shap: True, python_docx: True, openpyxl: True}
  policy {offline: False, cache: True}
GET /        → 200（dist 已重建：37 modules → 含 Centers）
```

**测试**：新增 `test_system_api.py` 5 项（版本、引擎集合、可选组件为布尔、路线与策略、
不含 api_key/secret/password/sk- 等字样）；`tsc --noEmit` 与 `vite build` 通过；
全量 **559 passed / 3 skipped**（90.73 s）。

**文档**：GAPS 的「12 个功能中心」改为「部分具备」并列出四个入口、系统管理行改为已具备、
FEATURE_MATRIX 新增两行、STATE 新增「前端四个入口」小节、ACCEPTANCE 测试数同步。

## 多路线离线覆盖 + Open Babel 解析集中 · 第二十五轮（2026-12-02）

上一轮只证明 `egfr_rf` 能离线重跑。本轮把覆盖面扩到**所有依赖外部数据的路线**，
过程中撞出一个会让 `redock` 直接失败的真缺陷。

**离线覆盖面（同一台机、只换缓存）**

| 路线 | 在线 | 离线（装 pack 后） |
|---|---|---|
| `target` | complete / 复算通过 | complete / 复算通过 |
| `literature` | complete / 复算通过 | complete / 复算通过 |
| `redock` | complete / 复算通过 | complete / 复算通过 |
| `herb_disease` | complete / 复算通过 | complete / 复算通过 |
| `network` | complete / 复算通过 | complete / 复算通过 |
| `egfr_rf` | 上一轮 | complete / 复算通过 |

pack：16 条目 / 4,196,851 字节（缓存 5.4 MB），`verify` 逐条校验通过。

**撞出的缺陷：`redock` 被 PATH 上的坏 obabel 打死**

第一次在线跑 `redock` 得到 `ValueError: obabel 退出码 1`。原因与上一轮批次对接相同：
Windows 上 `obabel` 在 PATH 里是 Anaconda shim，底层二进制缺失。上一轮只在
`docking_batch` 里修，`redock` 走的是 vendored `vina_worker`，仍会踩。

修复：把 `ensure_obabel()` 上移到 `docking.py`（引擎层），`docking_batch` 改为委托，
`redock` 在两个引擎之前调用它，并把解析到的二进制写进 `summary.obabel_binary`。
两条路线共用一份实现，避免下次再分裂。

**测试**：新增 2 项（解析到当前环境的二进制且 PATH 首位为其目录；缺失时明确报错），
全量 **554 passed / 3 skipped**（90.59 s）。

**文档**：GAPS/FEATURE_MATRIX 的离线行改为「覆盖 6 条路线」、STATE 的命令换成
`all-routes-pack`、ACCEPTANCE 测试数同步。

## 森林内分歧 · 第二十四轮（2026-12-02）

§09 把「模型不确定性」列为要求。此前只有适用域（`in_domain`）——「在不在域内」和
「这个分数有多稳」是两件事。本轮补后者，并且**只补一个站得住的口径**：集成内部分歧。

**`model.vote_stats()`**

返回 64 棵树叶子概率的均值、population std、5–95 分位与极值。均值与 `predict` 的分数
逐位相同（有断言），所以它描述的就是归档模型本身，不是另一个模型。

**接线**：`screen` 为候选清单逐条写 `tables/screen_uncertainty.csv`（rank / score /
vote_std / p05 / p95 / n_trees / 最近训练相似度 / 是否在域），摘要写
`model_uncertainty`：方法、树数、阈值（`SPREAD_FLAG = 0.05`）、实测数、命中数、最大分歧分子。

**新增表而不是改旧表**：把列加进 `screen_predictions.csv` 会让所有既有归档在复算时报
「不一致」。新成员属于 `added_members_not_in_archive`，`archive.verify` 一向容忍，旧归档照常通过。

**口径（写进代码与摘要，不是脚注）**：这是集成内部的分歧，**不是抽样置信区间，也未校准**；
分歧小只说明这组树彼此一致，不说明预测正确。

**实跑（800 候选 / top 20 / 骨架配额）**

```
complete 复算通过   归档 38 成员
model_uncertainty: n_trees 64 / n_measured 20 / flag_threshold 0.05 / n_flagged 0
                   highest_spread_std 0.026486
```

最大分歧 0.0265 低于 0.05 —— 这本身就是结论：在这批候选上「分歧」几乎不区分分子，
拿它当筛选依据会误导。摘要 note 写明了这一点。

**测试**：新增 `test_uncertainty.py` 4 项（均值等于 predict、std/分位与手工 numpy 计算一致、
口径文案、坏结构拒绝）+ `test_screen.py` 断言 1 项；全量 **552 passed / 3 skipped**（97.87 s）。

**文档**：GAPS 的不确定性行改为「已具备（有限口径）」并列出仍未做的抽样不确定度与共形预测、
FEATURE_MATRIX 新增行、STATE 新增小节、ACCEPTANCE 测试数同步。

## 离线数据包 + 导出确定性修复 · 第二十三轮（2026-12-02）

P0-15 要求「一个端到端案例能离线复算」。归档自带的 `复算通过` 早已成立，但**换一台机器
重跑**不行：`YCG_OFFLINE=1` 下 `egfr_rf` 直接失败，因为本地 HTTP 缓存里没有
`target/CHEMBL203.json`。也就是说第三方只能验证一份已存在的归档，不能自己跑一遍。

**`v3/offline_pack.py`（新）**

- `export`：把缓存逐条导出为内容寻址 pack（`blobs/<sha256>` + `pack.json` 记录
  url / params / 摘要 / 抓取时间 / 上游版本）。缓存自带的摘要与负载不符时**拒绝导出**，
  不把这个矛盾传下去；
- `verify`：逐条重算 SHA-256 与长度，缺文件或摘要不符即报错；
- `install`：先 `verify`，再写回工作区缓存，`fetched_epoch` 保留原始抓取时间；
- CLI：`python -m v3.offline_pack export|verify|install`。

**离线读取的新鲜度语义（`dataservices.py`）**

离线模式命中缓存时**不再因 TTL 过期而拒绝**——没有别的来源，仅因「旧」就拒用一份摘要
已校验的副本，会让每个离线包到期作废。取而代之：返回 `freshness: stale|fresh` 与
`cache_age_s`，让调用方看见数据有多旧。在线模式 TTL 行为不变（有测试）。

**实证（同一台机、只改缓存）**

```
装上 pack： YCG_OFFLINE=1 → egfr_rf → complete 复算通过
清空缓存： YCG_OFFLINE=1 → egfr_rf → DataServiceError: 离线复算缺少缓存：
           https://www.ebi.ac.uk/chembl/api/data/target/CHEMBL203.json（来源 chembl）
```

**顺带修掉一个真缺陷：Word/Excel 导出并不逐位稳定**

全量测试在本轮第一次跑出 `test_the_export_is_deterministic` 失败——单独跑却通过。
原因：python-docx 与 openpyxl 在保存时写入**当前时间**（`dcterms:created/modified`）
和 ZIP 条目时间戳，所以同一份结果隔一秒导出就不同；旧测试两次调用落在同一秒，掩盖了它。
修复：固定 core properties、保存后把包内 `docProps/core.xml` 的时间戳钉成常量、
ZIP 条目用固定 `date_time` 重写。测试改为中间 `sleep(1.2)`，让它以后真的能抓到这类回归。

**测试**：新增 `test_offline_pack.py` 9 项（导出/校验/篡改检测/缺文件/安装后离线可读/
过期副本仍可用且标注/在线仍会重取/无缓存仍拒绝），全量 **547 passed / 3 skipped**（91.40 s）。

**文档**：GAPS 新增离线包行、STATE 增「离线重跑（第三方）」小节、FEATURE_MATRIX 新增行、
ACCEPTANCE 测试数同步。

## 模型归因（SHAP）· 第二十二轮（2026-12-02）

§09 要求 SHAP 模型解释。此前 `v3/` 里没有 `import shap`，也没有任何归因产物——
模型会给 0.98 分，但没人知道这 0.98 是被哪几个描述符推上去的。

**依赖先验证再动手**：`shap 0.54.1` 有 `cp312-abi3` 轮子，`Requires-Dist` 里**没有 numba**，
所以不需要降级 numpy 2.5.5（清华镜像在本机不可用，改用官方索引）。装后 `numpy/sklearn`
版本未变，`requirements.txt` 钉到 `shap==0.54.1`，`THIRD_PARTY_NOTICES.md` 记 MIT 与出处。

**`v3/explain.py`（新）**

- 解释对象是**归档模型本身**：打分走 `model.score_features`，与 `predict` 共用同一条树遍历
  （新增的 `score_features` 被 `predict` 复用，避免两条路径漂移）；
- `shap.PermutationExplainer` + `maskers.Independent`，背景是训练分子按 SMILES 排序后的
  等距抽样 40 个（确定性，不用随机种子抽）；
- 每条结果给 `base_value`、逐特征 `shap`、`score`，并计算**加性残差**
  `|base + Σshap − score|`，写进结果；
- `max_evals` 不小于 `2×特征数+1`（shap 的硬要求，低于它会在库里抛错），实际值写进
  `library.max_evals`；
- 未安装 shap 时抛 `ExplainError`，`screen` 路线写 `available: false` 与安装命令，不伪造。

**接线**：`screen` 对候选清单前 3 名做归因 → `tables/shap_contributions.csv`、
`summary.model_explanations`、`figures/screen-shap`（四格式，横轴为平均 |SHAP|）。

**实跑证据（HTTP + 真实 Worker，800 候选 / top 20 / 骨架配额）**

```
complete 复算通过   归档 37 成员
method   shap.PermutationExplainer（背景 40 个训练分子等距抽样）
library  shap 0.54.1 · seed 7 · max_evals 25
max_additivity_residual 8.882e-16
rank-1   score 0.985614  base 0.873025
         HBA +0.0448 · RingCount +0.0203 · AromaticRings +0.0140 · MolMR +0.0138
figures  screen-shap.{svg,pdf,tiff,png}
```

**测试**：新增 `test_explain.py` 10 项（同一模型、长度校验、加性、同种子确定性、背景声明、
口径含「不是因果证据」、空输入/坏分子/缺库降级、表格覆盖全部特征）+ `test_screen.py`
归因断言 1 项；全量 **538 passed / 3 skipped**（90.28 s）。

**文档**：GAPS 的 SHAP 两行改为已具备、FEATURE_MATRIX 新增行、STATE 新增小节、
ACCEPTANCE 测试数同步。

## 化学信息学读数 · 第二十一轮（2026-12-02）

§09 要求药效团、Butina 聚类、最大公共子结构，§18 要求化学空间图。此前四个关键词在 `v3/`
里一个都没有，筛选结果只能说「前 20 个分子」——而 20 个分子常常只是 2 个骨架的类似物。

**`v3/cheminformatics.py`（新）**

- `butina_clusters()`：Morgan r=2 / 2048 bit，Butina 距离阈值 0.4；返回簇号、簇大小、
  单例数、最大簇占比，无法解析的输入逐条列出；
- `mcs()`：rdFMCS（元素 + 键序比较、仅完整环、带超时），返回 SMARTS、原子/键数、
  覆盖度与截断说明；
- `pharmacophore_profile()`：RDKit BaseFeatures 家族计数（Donor/Acceptor/Aromatic/…）；
- `chemical_space()`：Morgan 位矩阵的 PCA 二维投影 + 解释方差。
  **明确写成 PCA，不是 UMAP / t-SNE**——装配 UMAP 需要新依赖，把 PCA 图叫「化学空间嵌入」
  属于夸大。

**接线**：`screen` 路线把四项写入 `summary.cheminformatics`，明细入
`tables/shortlist_clusters.csv` 与 `tables/screen_space.csv`，并由 `figures.chemical_space`
渲染 `screen-chemical-space` 四格式。少于 3 个分子时投影直接标记不可用，不画两个点冒充平面。

**一处上游 API 变化**：本机 RDKit 2026.09 的 `Butina.ClusterData` 只接受压缩下三角距离
（n(n-1)/2），不接受方阵；按此构造后才跑通。

**实跑证据（HTTP + 真实 Worker，800 候选 / top 20 / 骨架配额排序）**

```
complete 复算通过   归档 32 成员（含 4 个化学空间图文件）
clusters:  20 个候选 → 9 簇，最大簇 6（30%），单例 4
MCS:       6 原子 / 6 键，SMARTS [#6]1:&@[#7]:&@[#6]:&@[#7]:&@[#6]:&@[#6]:&@1，coverage 1.0
pharmacophore: Acceptor 111 / Aromatic 67 / Donor …（20 个分子合计）
space:     PCA 解释方差 10.6% / 6.3%，注明「不是 UMAP / t-SNE」
```

**测试**：新增 `test_cheminformatics.py` 18 项 + `test_screen.py` 读数断言 1 项；
全量 **527 passed / 3 skipped**（84.96 s）。

**文档**：GAPS 两行由「未开始」改为已具备并保留 UMAP 缺口、FEATURE_MATRIX 新增行、
STATE 新增小节、ACCEPTANCE 测试数同步。

## 批量对接路线 · 第二十轮（2026-12-02）

§14 要求「批量虚拟筛选」，`docking.batch_screen()` 早就有并发、批量上限和失败隔离，
但**没有任何路线调用它**——只有单测在测。也就是说平台能对接一个分子，却不能对接一批。

**`docking_batch` 路线（新，`v3/docking_batch.py`）**

- 输入是上传的受体 PDB 与配体库：SDF 多维记录（必须自带三维）或每行 `SMILES[,名称]`
  （用 ETKDGv3 + MMFF94 生成三维，每个配体种子 = seed + 序号，方法写进摘要）；
- **平台不猜口袋、不猜链**：`center`/`size` 由研究者给出，多链受体会明确拒绝并列出链；
- 每个配体独立失败隔离；制备阶段被拒（无法解析、二维构象）与对接失败分开计数，
  全部逐条进表，不静默丢弃；
- 输出 `tables/docking_batch.csv`、最优配体的 `docking/best-poses.pdbqt`、
  `summary.json`（无时钟）、报告与 `ycg-handoff/1` 交接（无成功姿势时只交接「失败原因」命题）；
- 引擎由服务端实测：未安装即失败并列出已安装引擎，不换引擎冒充。

**两个真实缺陷（实跑暴露，已修）**

1. `docking.dock()` 的 PDB 路径要求 `settings["chain"]`，批量路线最初没传，三个配体全部
   `KeyError: 'chain'`——任务「完成」但零成功。现在链必须显式给出或受体只有单链。
2. Windows 上 `obabel` 在 PATH 里是 Anaconda shim（底层二进制缺失）。新增
   `ensure_obabel()`：优先用当前环境 `<prefix>/Library/bin/obabel.exe` 并把它放在本进程
   PATH 首位，找不到就明确失败，不用其他工具冒充结构转换。

**实跑证据（HTTP + 真实 Worker + 真实 Vina 1.2.5）**

```
project 84ba3be6…            （上一轮：链修复前，3/3 全失败，如实记录 KeyError）
project fcc24ded…
upload receptor  201  2504 atoms / chains [A] / 534 residues
upload ligands   201  3 molecules, rejected 0, format smiles
approve          201  -> task fcc24ded…
complete         复算通过
MEMBERS 14  含 docking/best-poses.pdbqt、native/best-run.{json,log}、tables/docking_batch.csv
SUMMARY engine=vina 1.2.5 · n_complete=3 · n_failed=0
RANKING luteolin −9.53 < kaempferol −9.124 < quercetin −9.007 kcal/mol
```

**测试**：新增 `test_docking_batch.py` 28 项（SDF/SMILES 解析与二维拒绝、搜索盒与链校验、
失败隔离、上限截断、无引擎时不换引擎、无成功姿势时的交接、路由注册）+ 前端
`BatchDockSettings`/`BatchDockResults`；全量 **508 passed / 3 skipped**（83.71 s）。

**文档**：STATE 路线 10 → 11、GAPS 的「批量虚拟筛选」由「已实现未接入」改为已具备、
FEATURE_MATRIX 新增行、ACCEPTANCE 测试数同步。

## 数据卡与模型卡 · 第十九轮（2026-12-02）

§09 要求「数据卡、模型卡」，而此前 `v3/` 里没有任何 card 产物——只有一个测试断言
「ROC 图的 AUC 要等于模型卡记录的指标」，而模型卡本身并不存在。也就是说模型的可信度
全部散落在报告正文与代码常量里，第三方无法在不读源码的前提下判断一个分数能不能用。

**`v3/cards.py`（新）**

- `dataset_card()`：来源 URL / 抓取时间 / 快照 SHA-256、靶点、终点与 pIC50 定义、
  标签边界、计数（文件行数 / 清洗后 / 训练 / 测试 / 测试阳性）、逐步清洗阶段、骨架划分、
  许可与局限；
- `model_card()`：模型 SHA-256、路线、阈值、**有序**特征列表与来源、超参数、训练数据卡
  摘要（链式绑定）、骨架留出指标、校准状态、适用域（含训练区间）、外部核验、适用 / 不适用 / 局限；
- 硬性拒绝：未登记靶点（`CHEMBL9999` 之类）不能发卡——EGFR 模型不得被贴成别的靶点；
  `calibration.state=calibrated` 必须同时给 `method` 与 `evidence`；`not_estimable` 必须给理由；
  局限列表为空直接报错（卡片的意义就是声明边界）；
- `external_validation` 缺省为 `not_run_in_this_archive` 并附「不要把本次骨架留出 AUC 当作
  外部预测性能」——沉默绝不读作通过；
- 字节确定性：键排序、固定分隔符、无时钟，`digest()` 与归档字节一致。

**接线**：`science.attach_training_cards()` 同时服务 `egfr_rf` 与 `screen`，写
`cards/{dataset,model}-card.json` 与 `model-card.md`，并把两个摘要写进 `summary.json`。

**实跑证据**

- `egfr_rf`：HTTP + 真实 Worker，`complete`、`复算通过`；归档新增 3 张卡；
  模型卡记录 ROC-AUC 0.8768、平均精确率 0.9673、平衡准确率 0.5500、训练 1328 / 测试 278（阳性 228）；
- `screen`：同一入口，`complete`、`复算通过`；归档 26 成员含 3 张卡，`model_id` 与
  `summary.json` 一致，数据卡摘要与 `egfr_rf` 相同；
- 测试：新增 `test_cards.py` 24 项 + `test_screen.py` 路线链路断言 1 项；全量
  **478 passed / 3 skipped**（84.91 s）。

**文档据实修正**：GAPS 里 GSEA、效应量、撤稿提示、Ensembl/ChEMBL 格式校验四处标着
「未开始」，实际已在 `omics.py` / `wetlab.py` / `rag.py` / `entities.py` 实现；ACCEPTANCE
与 STATE 的测试数（348 / 442）同步到实测 478。

## 论文级导出与 MD 时间序列 · 第十八轮（2026-12-02）

§18 要求 Word/Excel 导出与 RMSD/RMSF/Rg 等曲线，而 MD 此前**只有终态标量**——一条
轨迹只报最后一帧，看不出漂移，而漂移正是读者要找的东西。

**MD 逐帧观测量（`v3/md.py`）**

- 运行改为分块推进，每块结束后采样：`tables/frames.csv` 给 `time_ps`、骨架 RMSD、
  回转半径、势能；`tables/rmsf.csv` 给逐残基 RMSF（实测 crambin 46 个 Cα，首值
  `A:1:THR 0.002071 nm`）；
- RMSF 在两帧以下返回空：单帧的 RMSF 恒为 0，看起来像"极其刚性"，那是假象；
- 面积上界**不进入时间序列**：它只取决于原子组成，画成曲线是一条直线，会误导。

**曲线（`v3/figures_md.py`）**：`md-trajectory`（三联：RMSD / Rg / 势能）与 `md-rmsf`
各出 SVG/PDF/TIFF/PNG。图为 captures，不参与逐位复算。

**Word / Excel（`v3/exports.py`）**

- 每个归档附加 `report.docx`（摘要键值表 + 报告正文 + 结果表）与 `tables.xlsx`
  （每表一页，冻结首行；无表路线回落为摘要页）；
- 缺库时写 `export-unavailable.txt` 说明缺哪个库与安装命令——静默没有 Word 文件比
  说明原因更糟；
- 表格超 200 行/30 列会截断并在文件中写明"完整数据见同名 CSV"，避免撑破归档限额；
- 同输入字节稳定（无时间戳/随机 id），测试用 python-docx / openpyxl 重新打开验证，
  不是只看"字节非空"。

**复算策略随之调整（据实）**：`tables/frames.csv` 与 `tables/rmsf.csv` 在 MD 的复算
策略里声明为不比较——它们的数值坐在与终态相同的建模噪声上，小涨落的相对偏差会超过任何
有用容差（实测 10 ps 时 RMSF 偏差 31%）。终态观测量表仍按 rel_tol 0.25 比较。

**新增依赖**：`python-docx`、`openpyxl`（conda-forge 实装），已写入 requirements 与
THIRD_PARTY_NOTICES。

**未做**：Venn 图。归档里只有交集表，没有交集两侧的集合级表；画出来会是估计。需要在
交集路线补 `tables/target_sets.csv` 后再画——已记入 GAPS，不假装完成。

**测试**：新增 `test_exports.py` 12 项；全量 **442 passed / 3 skipped**。

## 模型层抽象 · 第十七轮（2026-12-02）

§11 要求统一的 Provider 接口、工具注册表与成本预算。此前是一段内联的
`requests.post`：单一端点、单一工具、只有 `max_tokens` 一个上限。

**新增 `v3/providers.py`**

- 三家预设（DeepSeek / OpenAI / 本地 llama.cpp）——三者同为 OpenAI chat-completions
  协议，模块里如实写明，不假装三套协议；
- 选择顺序固定且可报出：`YCG_LLM_PROVIDER` → 有密钥的预设（deepseek 优先）→ 本地；
  显式写了不存在的名字是**错误**，不静默回退；
- 每次调用追加一行 `llm-ledger.jsonl`（provider/模型/purpose/prompt/completion/total/
  累计/预算），`YCG_LLM_TOKEN_BUDGET`（默认 200k）用尽即拒绝下一次调用；
- `describe()` 只报"有没有密钥"，密钥不出现在任何返回体里（有测试断言）。

**新增 `v3/toolregistry.py`**

- 注册表 + 权限模型：`read`（只读，可在对话中执行）与 `propose`（产出待审核决定），
  **没有 `execute`**；非只读工具在对话中被请求即拒绝；
- schema 由注册表生成，模型看到的工具列表与执行时的白名单同源；
- 已注册两个：`describe_routes`（返回真实路线，让模型不必猜）与 `propose_plan`。

**`planner.propose` 重构为有界工具循环**

- 最多 3 轮：模型可以先用只读工具，再出计划；超过轮次直接失败，不无限重试；
- 只读工具的结果以 `tool` 消息回灌，测试断言第二轮请求里确实带上了它；
- 返回值新增 `provider`、`ledger`、`rounds`、`read_tool_calls`，便于归档与审计。

**新增 `GET /api/model`**：当前 provider、工具及其权限、单次上限、预算余额与已花费。

**测试**：新增 `test_llm_layer.py` 20 项；全量 **430 passed / 3 skipped**。

**未复测**：本会话没有 API 密钥，无法重跑真实联网工具调用（P0-09）。离线路径已覆盖，
真实调用需在有密钥的环境复验，这一点记在台账里，不当作已通过。

## 对接引擎与 PLIP 接线 · 第十六轮（2026-12-02）

差距台账里 Smina 与 PLIP 是「已实现、无路线调用」。本轮把它们接进 `redock`，并借这次
真实运行发现两件必须记录的事实。

**接线**

- `redock` 新增 `engine`（`vina` / `smina`）与 `plip` 两个选项，`Options` 严格校验，
  `store` 只放行这两个键；
- 引擎由 `docking.available_engines()` 实际探测：未安装则任务失败并列出已安装引擎，
  **不换引擎冒充**；smina 走 `docking.dock`，vina 保留原有 `vina_worker` 路径不动；
- `plip=true` 用共晶配体作对照跑 PLIP；缺失时记录原因与回退，不伪造相互作用表；
- 前端增加引擎下拉与 PLIP 复选，参数随审核请求下发。

**真实运行（实测）**

```
engines installed: ['vina']
status: complete | 复算通过
engine: vina | version: AutoDock Vina v1.2.5
poses: 9 | best rmsd: 0.7403 Å
PLIP: 未获得（服务器未安装 PLIP，未做相互作用分析）；姿势与分数仍然可用
```

**两个必须记录的事实**

1. **本机 `obabel` 原本是坏的**：PATH 上的 `obabel.exe` 是 anaconda base 的 shim，目标
   二进制缺失（WinError 2），重对接必然失败。已在 `ycg-v3` 环境实装 conda-forge
   Open Babel 3.1.0（`%CONDA_PREFIX%\Libraryin`），并验证可转换。
2. **受体制备不逐位复现**：同一 5AUW 输入两次制备的 `receptor.pdbqt` SHA-256 不同，
   1166 行差异**全在加氢坐标**；配体制备、姿势与分数逐位一致。因此 `archive` 为 redock
   声明：仅 `docking/receptor.pdbqt` 不参与逐位比较（理由写入归档），其余成员仍按
   `byte-identical` 复算。同时记录：最优 RMSD 随 Open Babel 版本变化
   （3.1.0 实测 0.7403 Å；旧环境 3.2.1 记录 0.7389 Å），跨版本比较须说明制备差异。

**顺带修掉的导入缺陷**：`redocking.py` 在导入期依赖 `lab`（靠先导入 `science` 才在
`sys.path` 上），任何直接导入都会 `ModuleNotFoundError`。已改为在用到处导入，并把手
文件上限改为本地常量。

**测试**：新增 `test_redock_engine.py` 5 项（未知引擎、缺引擎不替代、快照不一致、
选项白名单、引擎白名单）；全量 **410 passed / 3 skipped**。

## 实体标识与结构警报 · 第十五轮（2026-12-02）

差距台账里 §10 的统一实体标识与 §09 的 PAINS/Brenk 是两项空白。它们都不需要新的外部
依赖（RDKit 自带 InChIKey 与两个滤器），因此一起做实，并且都接到路线上，不做成只能被
自己测试调用的模块。

**新增 `v3/entities.py`（§10）**

- 四类记录：化合物（canonical/isomeric SMILES、InChIKey、PubChem CID、ChEMBL 分子）、
  靶点（基因符号、UniProt、ChEMBL 靶点、Entrez、Ensembl、物种、靶点类型）、
  结构（PDB、链、来源、分辨率、配体、口袋）、疾病（DOID/EFO/MONDO）；
- 格式在边界校验：InChIKey 正则、UniProt（含 isoform）、Ensembl、DOID/EFO/MONDO、PDB；
  分辨率 ≤0 直接拒绝，>3.5 Å 记 `quality`；
- 跨库交叉核对：给的 InChIKey 会用 RDKit 从 SMILES 重算。连接性不同 → `conflict`；
  连接性相同而立体化学不同 → `stereo`。这正是「只比字符串」会漏掉的那类错误；
- 多候选不拍平：两个 UniProt 记 `ambiguous` 并列出全部，不当成「第一个」；
- `same_entity` 只按标识判定；只有名称时返回 `None`，绝不返回 `True`；
- 接线：`target`/`herb_disease` 路线把身份写入 `reference.json` 与 `summary.json`，
  有问题时报告追加「标识核对提示」。实跑归档可见 EGFR / P00533 / CHEMBL203 / 1956
  与槲皮素 `REFJWTPEDVJJIY-UHFFFAOYSA-N`（connectivity `REFJWTPEDVJJIY`）。

**新增 `v3/alerts.py`（§09）**

- RDKit 内置 PAINS（480 条）与 BRENK（105 条），离线可复现；
- 三个明确的不做：**不把命中当结论**（文本里写明是复核理由）、**不把解析失败当干净**
  （`parsed=false`、`alert_count=null`、`clean=null`）、**不静默过滤**（只标注）；
- 接线：`screen` 路线逐候选加 `alerts` 与 `alert_count`，summary 记 `structural_alerts`
  （含 `scanned/flagged/clean/unparsed/hits_per_catalog` 与口径说明），报告写出命中数；
  前端候选表增加「结构警报」列。实跑 800 候选：739 命中、61 干净、0 无法解析
  （BRENK 996 次、PAINS 50 次）。

**测试**：新增 `test_entities.py` 31 项、`test_alerts.py` 8 项、`test_identity_route.py`
1 项（路线级，防接线回退）；全量 **405 passed / 3 skipped**（83.92 s）。

## 数据访问层 · 第十四轮（2026-12-02）

原指令 §10 要求数据库服务具备超时、限流、重试、缓存、版本记录与来源记录。此前只有
内联在 `science.fetch_source` 里的超时与重试，其余四处没有，且每条路线各自决定取数
行为。本轮把这些策略收到一处，并建立差距台账。

**新增 `v3/dataservices.py`**

- **内容寻址缓存**：响应按 `url + 排序后的参数` 的 SHA-256 落盘，工作区内的
  `http-cache/` 保存原始字节与元数据；复跑与离线复算读到的是**当初用过的那份字节**，
  不是「现在再取一次、可能已经变了」的响应；
- **按主机限流**：每个来源声明最小请求间隔（批量导出 2 s、标识查询 0.5 s），
  避免四十个标识变成一秒四十个请求；
- **有界重试**：超时、连接错误、429 与 5xx 退避重试；**404 之类的永久错误原样抛出**，
  不重试也不用新异常掩盖原因（既有契约测试仍通过）；
- **来源与版本记录**：每份文档带 `url`、`method`、`params`、`retrieved_utc`、
  `sha256`、`bytes`、`source`、`attempts`、`elapsed_s`、`cache`，以及 ETag /
  Last-Modified 归一化后的 `version`；
- **离线语义**：`YCG_OFFLINE=1` 或显式离线时只读缓存，缺缓存即报错并指出缺哪个 URL，
  不联网补取、不用替代数据继续；
- `YCG_HTTP_CACHE=0` 可关闭缓存；`YCG_HTTP_TIMEOUT` / `YCG_HTTP_RETRIES` 仍照旧生效。

`science.fetch_source` 保留为路线调用的接缝，内部委托该服务，返回的 `(raw, meta)`
契约不变——因此八条路线全部获得缓存与限流，无需逐条改动。

**差距台账**：新增 [GAPS.md](GAPS.md)，按原指令章节列出未实现项与核实方式（GNN、
PAINS/Brenk、SHAP、药效团/UMAP/Butina/MCS、LSTM、KNIME、模型卡、统一实体标识、
EFO/MONDO/Ensembl、provider 抽象、8 个角色、语义检索、GSEA、前端中心化、
Word/Excel、Venn/GSEA/RMSF 曲线）。其中 Smina / 批量对接 / PLIP 更正为
**已实现并有测试、但没有任何路线调用**，而不是「未实现」。

**测试**：新增 `test_dataservices.py` 17 项（缓存命中不联网、跨客户端复用、
参数进键、二进制往返、TTL 过期、离线缺缓存拒绝、瞬时错误退避重试、永久错误不重试、
429 重试、限流间隔、异主机不延迟、元数据字段齐全、来源映射、`fetch_source` 接线）；
全量 **365 passed / 3 skipped**（70.67 s）。

## 分子动力学路线 · 第十三轮（2026-12-02）

第 04 节主线的第 12 步（分子动力学及结合自由能估算）此前只有文档与旧模块，V3 主线没有
可执行的路线；上传驱动的两条路线（omics / md）虽然单元测试通过，却**无法从工作站运行**。
本轮把这两件事一起做实，并修掉过程中暴露的三个真实缺陷。

**新增：`md` 路线**（`v3/md.py`、`v3/md_route.py`）

- 上传受体 PDB 与配体 SDF（`POST /api/projects/{key}/md-files`），上传时即解析校验，
  不可用的结构在排队前被 422 拒绝；
- OpenMM 8.6.1 加氢、溶剂化、能量最小化、生产模拟（PME + HBonds + Langevin 中间积分器），
  记录力场、水模型、非键方法、约束、摩擦、步长、温度、种子、计算平台与引擎版本；
- 观测量：骨架 RMSD、回转半径、**表面可及面积上界**（孤立球加和，字段名与报告都写明
  不是 Shrake-Rupley SASA）、势能；真实 DCD 轨迹连同 SHA-256 入包；
- 湿实验交接口径不变：命题带否证条件，`signed_by_platform` 恒 false。

**修复的三个真实缺陷**

| 缺陷 | 表现 | 处理 |
|---|---|---|
| Worker 从不装载上传文件 | omics/md 从界面提交必然 `failed`，报文「需要上传 expression.csv」 | `worker.py` 在对应路线装载项目库中的上传件；新增经 API 的回归用例 |
| 配体体系被静默丢弃 | `build_system` 在配体分支建好体系后又用溶剂化前的拓扑重建一次 | 只在溶剂化后建一次体系 |
| 外部 `obabel` 依赖脆弱 | PATH 上的 shim 指向缺失目标，转换以 WinError 2 失败 | 改为进程内 RDKit 转换，并记录 RDKit 版本 |

**科学标注修正**

- 参数 `ns` 实际以 ps 计，报告却写「ps」——改名为 `ps`，避免单位错标；
- 表面可及面积是孤立球加和上界，原字段名 `sasa_nm2` 会被读成真实 SASA——改名
  `sasa_upper_bound_nm2`，报告与方法说明同步；
- MM-GBSA 估算极性项未计算，原实现把面积标成 kJ/mol 且帧数由调用方声明——改为按实际
  传入帧计数、面积乘已声明的表面张力系数、极性项与总数保持为空；
- 报告与限制里保留：短时轨迹不证明复合物稳定，也不给结合自由能。

**复现类别声明**

加氢内置最小化在 OpenMM 8.6.1 上不逐位复现（同参复跑坐标差约 3e-4 Å，实测粒子数
7665 / 7668）。路线因此声明 `environment-dependent`：归档复算只比较观测量表
（`rel_tol=0.25`），实测偏差逐次写入结果，`trajectory.dcd` 等成员标注为未复算。容差与
理由都写在路线里，读者能看到数字和它的来源。

**测试**：V3 **348 passed / 3 skipped**（本轮 67.22 s）；新增 `test_md.py` 28 项、
`test_md_route.py` 9 项、`test_upload_routes.py` 4 项。此前那个「自己抛错再自己断言」
的假 MM-GBSA 测试被替换为真正让模块拒绝空拓扑的用例。

## 竞争假设轮 · 第十二轮（2026-12-02）

第 04 节主线的第 3 步（科学假设构建）此前只能产出「一条命题 + 一个否证条件」，
现在计划可以声明**互相竞争的假设**以及**所选路线如何区分它们**。

**计划模式扩展**（`v3/planner.py`）

- 新增 `Hypothesis`：`statement` + `supporting` / `contradicting`（**证据文件名**，
  不是结论）+ `status`（`supported` / `contradicted` / `insufficient_evidence`）；
- `Plan` 增加 `hypotheses`（最多 4 条）与 `discrimination`（本路线如何区分这些假设）；
- 额外字段仍被 `extra="forbid"` 拒绝，模型不能夹带置信度之类的自造字段。

**门禁**（`route_issue`）

| 情况 | 结果 |
|---|---|
| 只列一条假设，未写区分方式 | **拒绝**（409） |
| 列多条假设，未写区分方式 | **拒绝** |
| 假设既无支持也无反对证据 | **拒绝**，要求补充或标 `insufficient_evidence` |
| 只有反证、无正证 | 允许——反证也是证据 |

原有的「甘草 + 糖尿病」冲突检查不受影响，测试对此做了断言。

**界面**：审核面板列出竞争假设及其状态、支持/反对证据文件，并新增「本路线如何区分
这些假设」输入框。

**测试**：`v3/tests/test_hypotheses.py` 14 项，全套 **201 passed**。

**边界**：计划阶段声明的是「打算用什么证据区分」，**不是**已证实的支持关系——
支持与反对要等路线跑完才有实际证据。

## 对接引擎统一轮 · 第十六轮（2026-12-02）

**新增 `v3/docking.py`**：Vina 与 Smina 的统一接口、批量虚拟筛选、PLIP 相互作用。

**引擎不混为一谈**：`ENGINES` 同时声明两个引擎，各自记录二进制路径、版本与说明——
Smina 的分数与 Vina **不同尺度**，跨引擎分数不可互比。`require_engine()` 在缺引擎时
明确报「未安装」，并写明**平台不会用另一个引擎替代，也不会用模拟分数代替**。

**批量虚拟筛选**：`batch_screen()` 带并发上限（2，同一受体多个配体）；**单个配体失败
不中断整批**——失败条目带原因列出，并统计成功/失败数，汇总里写明「未被静默丢弃」；
排名按最优分。

**PLIP**：缺失或执行失败时返回 `available=False`，写明「姿势与分数仍然可用；相互作用表
缺失且不伪造」。**不做静默降级**——一张看起来有相互作用而其实没有的图比没有图更糟。

**测试**：`v3/tests/test_docking.py` 16 项，全套 **307 passed, 2 skipped**。

**未验证的部分（必须说清）**：本机只有 obabel 3.2.1，**没有 vina / smina / plib 可执行
文件**，因此两项真实搜索用例被跳过——**这条代码路径未经真实引擎验证**。需要在装有
Vina 1.2.5 与 Smina 的机器或容器上补跑，并把结果记入 `v3/evidence/`。批量筛选尚未
接入前端，也未定义归档包格式。

## 组学轮 · 第十五轮（2026-12-02）

第 04 节主线的第 7 步（生物信息学及组学证据分析）此前整段缺失，现补上第一条真实通路。

**新增第 9 条路线 `omics`**（`v3/omics.py` + `v3/omics_route.py`）

上传两个文件——**表达矩阵**（CSV/TSV，首列为特征名）与**样本分组表**
（`sample,group[,batch]`）——然后：

1. **判定数据类型**：计数（非负整数）还是对数尺度；
2. **QC 只报告不删除**：缺失比例、因完整度不足未纳入的特征数、因方差过低未纳入的
   特征数、样本离群（robust MAD）、样本量不足的组；
3. **按类型归一化**：计数 → CPM + log2；对数 → 按基因中位数中心化；
4. **PCA**：报告前两个主成分的解释方差；
5. **差异表达**：两组 Welch t（不等方差）+ BH 校正，|log2FC| ≥ 1 判显著；
6. **火山图与热图**：各出 SVG/PDF/TIFF/PNG，入 captures；
7. **与靶点集合交叉**：报告重叠基因，并写明「交叉只说明基因出现在靶点集合中，
   不说明该基因是靶点」。

**最重要的一条**：**计数矩阵被明确拒绝**。差异表达在计数尺度上需要负二项模型，
本平台未提供该模型，因此拒绝并说明原因——而不是给一个在计数尺度上没有意义的
t 检验 p 值。

**诚实边界**

- **不下载 GEO / Expression Atlas**，矩阵由研究者上传，平台记录其摘要；
- **批次与协变量记录但未建模**：限制里明确写「未校正的批次结构可能抬高假阳性」，
  审核项里要求「若组别与批次混杂，差异表达结论不成立」；
- **只支持两组比较**；
- 无 GSEA。

**接口**：`POST /api/projects/{key}/omics-files` 接收两类文件（上传时即校验，
不可用的矩阵当场拒）；文件按内容寻址存储；Worker 装入后运行；交接证据等级为
`omics`。

**测试**：`test_omics.py` 29 项 + `test_omics_route.py` 19 项，全套 **291 passed**。

## 湿实验设计要素轮 · 第十四轮（2026-12-02）

建议测定此前只说「测什么」，实验室拿到后仍要自己补齐对照、统计与样本量。现在交接
里的每一类测定都必须带上完整的设计形状。

**新增 `v3/design.py`**：5 类测定的共享设计模板（细胞活性 / 体外酶活性 / 靶点表达
定量 / 蛋白定量 ELISA / 亲和力测定 / 文献人工筛选）。

每个建议测定现在必须含五类要素：

| 要素 | 内容 |
|---|---|
| `controls` | 阳性对照、阴性对照、基线/上样对照——**对照的类别，不是对照的具体做法** |
| `statistics` | 主要读出、次要读出、计划检验（含 BH 校正）、效应量 |
| `sample_size_basis` | 样本量由**效应量与检验效能**共同决定；重复单位是生物学重复而非技术重复；**平台不代填具体 n** |
| `reagents` | 该测定类别所需的试剂与设备类别 |
| `ethics` | 安全与伦理须清理的事项（样本来源、审批编号、去标识化、出版方许可） |

**门禁**：`build()` 与 `validate()` 都拒绝缺 `controls` / `statistics` /
`sample_size_basis` 的建议测定，错误信息点名缺哪一项。一个只写了「测什么」的测定
不是实验室能执行的东西。

**仍然不写方案**：平台依旧不给剂量、浓度、时长、绝对样本量，也不给随机分组方案。
测试逐类别扫描模板全文，确认不含 mg/kg、μmol、n=6、给药剂量、随机分组等要素。

**测试**：`v3/tests/test_design.py` 12 项，全套 **243 passed**。

## 湿实验数据扩展轮 · 第十三轮（2026-12-02）

实验回流此前只支持一种形状：两条件、配对样本、每样本一个测量。真实湿实验数据
的形状要多得多，现在补上常见的那几种。

**新增 `v3/wetlab.py`（长表分析）**

| 能力 | 实现 |
|---|---|
| 多组 | 两两比较：Welch t（不等方差）+ Mann-Whitney U（非参） |
| 剂量响应 | 4PL 拟合（scipy `curve_fit`），输出 EC50 / 上平台 / 下平台 / Hill / R² |
| 效应量 | **Hedges' g**（含小样本偏差校正 J = 1−3/(4df−1)）+ bootstrap 差值区间 |
| 多重检验 | Benjamini-Hochberg，跨全部比较校正，输出 q 值 |
| 异常值 | 按 robust MAD 规则**只标记不删除**；同时给出「剔除被标记行」的同口径结果 |

**输入**是长表：`sample_id,condition,dose,value,unit,replicate,batch`。`dose` 留空
表示该条件不含剂量序列（这是合法行）；其余字段必须齐全。

**三条不可越过的线**（都写进了代码与测试）

1. **异常值只标记不删除**：`outliers_removed` 恒为 0；被标记的行号与值列在
   `outliers_flagged` 里，剔除后的结果另列，研究者自己决定是否剔除；
2. **不伪造重复**：重复数就是文件里的行数；
3. **不换算单位**：文件声明一个单位，每行必须一致。

**接口**：`feedback` 端点新增 `layout="long_csv"` 与 `assay` 端点类型（细胞活性 /
酶活性 / qPCR / Western Blot 定量 / ELISA / 蛋白-配体结合 / 其他）；前端新增长表
模式表单与结果面板（各组比较、剂量曲线、被标记行）。

**测试**：`v3/tests/test_wetlab.py` 30 项。关键项用**已知真值合成数据**回测：
4PL 从真值生成再拟合回真值（EC50/top/bottom/hill 误差 <1%）、Hedges' g 对已知数据
核对、BH 单调性核对、异常值不删除。全套 **231 passed**。

**边界**：仍**没有真实实验数据**，只有公开数据与合成数据做方法核验；4PL 假定单调
无异常点；嵌套重复测量暂按样本均值处理，不做混合效应模型。

## 文献检索轮 · 第十一轮（2026-12-02）

第 04 节主线的第 2 步（文献检索与研究空白分析）此前整段缺失，现补上第一条真实通路。

**新增 `v3/rag.py` + `v3/literature.py`，新增第 8 条路线 `literature`**

- 检索 Europe PMC REST（免 key），**原始响应字节入包**并记 SHA-256；
- 逐条归一化为引用：PMID / DOI / 标题 / 作者 / 期刊 / 年份 / 摘要可得性 /
  开放获取 / 声明类型 / 证据等级；
- **校验规则是「全部」不是「任一」**：一条引用声称的每一个标识都必须出现在本次
  响应里——真 DOI 不能为假 PMID 背书。这条规则最初写成「任一匹配」，测试当场
  抓到并改掉了；
- 声明类型按记录自身的 `pubTypeList` 判定（reported / review / method /
  retracted），不从摘要措辞猜测作者意图；
- 撤稿与更正记录被**标出而不是丢弃**。

**边界写进了产物**

- 报告与交接都写明**只取得题录与摘要、未获取全文，不得表述为已读全文**；
- 报告明确写**本结果不判断研究空白**——空白与否是研究者的领域判断，平台只提供
  可核查的检索集合；
- 交接的证据等级为 `literature`，与数据库关联、模型预测、结构计算分开。

**实测**：本机对 Europe PMC 实跑 `EGFR inhibitor gefitinib resistance NSCLC`
返回 5 条，全部带 PMID（claimed 2 / review 3），原始响应
SHA-256 `c6939aab93c1d218f33d810fd30496f1681ea5c6fa757f496f5add038f15d333`，
端点实测 21 s。

**测试**：`test_rag.py` 21 项 + `test_literature.py` 14 项，全套 **187 passed**。

**未做**：无向量检索、无分段重排、无全文 PDF 解析（归 R-07）；`suggested`
（作者提出的推测）无法从元数据可靠判定，因此**不自动标注**——宁可缺标签也不错标。

## 模型诊断图表轮 · 第十轮（2026-12-02）

补齐「这个模型到底能不能用」的四张图，并把负结果画出来。

**新增 `v3/figures_model.py`**

- **ROC**：骨架留出集 + 外部 pooled initial + **外部阴性压力组**三条曲线；压力组
  必须出现——它是模型是否可用于筛选的关键证据。
- **PR**：同上三条曲线，点线为各类阳性率基线。
- **混淆矩阵**：阈值 0.5 下三个队列的 2×2 矩阵，格内写计数。
- **校准**：预测概率 vs 实际频率的可靠性图，每个箱标样本数。

**数据来源纪律**：四张图只读已归档的表（`tables/model_membership.csv` 与
`tables/external_predictions.csv`），ROC/PR/AUC 在模块内现算，**不调用 sklearn**。
好处是图与 `summary.json` 的一致性可以被测试钉死，而不是靠人眼比对；代价是
每次渲染要重算一次曲线（本数据规模下可忽略）。

**已验证的一致性**

- 图上 ROC-AUC 与模型卡 `roc_auc` 逐位相同：0.8767543859649123；
- 阴性压力组 AUC 0.7228195937873357，与归档 `summary.json` 一致；
- 压力组混淆矩阵读出 tn=0、fp=31、**特异度 0.0000**——负结果未被美化。

**测试**：`v3/tests/test_figures_model.py` 新增 12 项（AUC 对齐 sklearn、单类时
ROC 未定义、PR/AP 形状、压力组特异度必须为 0、AUC 对齐归档值、图与模型卡 AUC
一致、四类图各出 4 格式、同输入字节相同、无模型表不产图），全套 **152 passed**。

**未做**：无 bootstrap 置信带（外部测定样本量太小，带子比点更不可靠）；校准图只画
pooled 外部样本；不做分测定子集的 ROC。

## 证据等级轮 · 第九轮（2026-12-02）

把「这句话由什么证据支撑」写进交接文件本身，而不是留给读者猜。

**问题**：此前每条命题只有 `falsifier` 和 `supported_by`，没有证据等级。数据库关联、
机器学习预测和结构计算可以互相印证，但**不能相加成一个「结论成立」**——缺少等级
标注时，读者容易把不同性质的证据当成同一种东西。

**实现**（`v3/handoff.py`）

- 新增 9 级枚举 `literature / database / omics / ml_prediction / structure /
  biochem / cell / animal / clinical`，附中文标签；`EXPERIMENTAL_LEVELS` 标出哪些
  等级来自真实测量。
- `proposition(..., levels=[...])`：未声明等级时 `build()` 直接拒绝交接（命题无等级
  正是这套契约要防的事）；未知等级、非列表、空列表均被拒；接受单个字符串，去重。
- 交接文档新增 `evidence_levels` 汇总：`levels_present`、`labels`、
  `has_experimental_evidence`、`computational_only`，并写明「本交接的证据全部来自
  计算与数据库关联，尚未包含任何实验测量」。
- `attach_levels()`：报告末尾追加「证据等级：…」一行，与交接同源，读者只看
  `report.md` 也能知道结论停在计算层。
- 七条路线各自声明等级：`network`/`target` = database；`egfr_rf` = ml_prediction；
  `egfr_external` = ml_prediction + biochem；`screen` = ml_prediction + database；
  `redock` = structure。

**兼容性**：归档读取器不校验 handoff schema，因此旧科研包仍可字节级复算；新交接
才会被 `validate()` 拒绝。

**测试**：`v3/tests/test_handoff.py` 新增 11 项（无等级被拒、非法等级、字符串等级、
去重、汇总内容、实验等级标记、validate 三条拒绝路径、旧包复算），全套 **140 passed**。

**未做**：等级是声明不是自动推断——平台不能凭证据内容自行判级，仍需研究者审核；
`literature` 与 `omics` 两级目前无路线产生，待 R-06/R-11。

## 收口后第一批 · 第八轮（2026-12-02）

主线只剩 V3.0 后的第一轮修补：把刚做完的 `screen` 路线真正接到界面上，并修掉 CI
里两处因收口而失效的断言。

**`screen` 路线接入前端**（R-01）

- 路线下拉补 `EGFR · 候选分子批量筛选`；示例问题补第 6 条「用仓库内真实 ChEMBL
  候选库批量筛选 EGFR 候选分子，并按骨架配额排序」。
- 新增 `ScreenSettings`：最大筛选数（100–10000）、候选清单条数（10–200）、
  仅保留 Lipinski 通过、排序方式（分数 / 骨架配额），选项随 approve 提交。
- 结果页显示筛选漏斗、候选清单前 20 条与多样性摘要（唯一骨架数、单骨架最大占比）。
- `/api/projects/{key}/tasks/{task}/result` 新增 `screen` 预览表（flow / shortlist /
  predictions）。

**测试**（`v3/tests/test_hardening.py` 新增 5 项，共 129 passed）

- `screen` 在 `/api/routes` 中可见且有输入说明；
- `screen` 接受自己的选项并返回 201；
- 越界参数被拒（API 层 422、store 层 ValueError）且**不入队**；
- 混入其它路线的选项被拒；
- **前端路线清单不得落后于后端**：解析 `main.tsx` 的 `names` 映射，与
  `science.ROUTES` 对比，缺项即失败。

**CI 修正**

- 依赖审计断言 `len(direct) == 12` 在加入 `matplotlib` 后失效，改为 13；
- 审计脚本把 `requirements.txt` 的注释行也算成依赖，改为跳过 `#` 开头行。

## 公平骨架排序轮 · 第七轮（2026-12-02）

把 `screen` 的候选清单从「按分数截断」推进到「按骨架公平分配名额」。

**问题**：分数排序下，同系列类似物常同分，K 个名额可能被单一化学型占满；
上一版的骨架轮转（等权 round-robin）则反过来让 1 个分子的骨架与 200 个分子的
系列各占 1 个名额，大系列被饿死，也没有量化多样性代价。

**实现**（`v3/screen.py`）

- 新增 `_scaffold_quotas(sizes, top_k, exponent=0.5, priority=None)`：
  先给每个骨架 1 个保底名额，剩余名额按 `n ** 0.5` 加权做最大余数分配；
  组容量不足的名额回流；名额不足以覆盖全部骨架时按最优分数选骨架。
- `select_shortlist(..., diag=...)` 在 `ranking="scaffold"` 下按配额轮转、
  组内按 `(-score, smiles)` 降序；`diag` 输出配额与骨架统计（不改返回表）。
- `summary.json` 的 `shortlist_diversity` 增加 `scaffold_coverage`、
  `max_single_scaffold_share`、`scaffolds_available_in_pool`、
  `mean_score`、`mean_score_if_pure_score_ranking`、`score_cost`、`quota_exponent`；
  `report.md` 在 scaffold 模式下写明配额规则、平均分变化与单骨架占比。
- 兼容性：`ranking` 默认仍为 `score`，既有归档的字节级复算不受影响。

**测试**：`v3/tests/test_screen.py` 新增 11 项（配额守恒/组容量/预算不足/
确定性/类似物聚集被拆散/组内排序/小池兜底/score 模式 diag），
全套 `python -m pytest v3/tests -q`。

**未做**：配额指数 0.5 与 K 的敏感性扫描；用真实 ChEMBL 库对比
MaxMin 指纹多样性（当前按骨架分组，不做指纹空间球排除）。

## 候选筛选与图表导出轮 · 第六轮（2026-12-02）

补齐「训练 → 筛选 → 对接」主线中唯一缺失的一环，并实现论文级图表导出。

**新增 `screen` 路线**（`v3/screen.py`）

用存档活性数据现场训练骨架留出模型，再对**未参与训练的真实 ChEMBL 分子**打分：

```
候选集 10203 条 → 剔除无效 0、训练重叠 1606（canonical SMILES 与 InChIKey 双判）、
重复 0 → 实际打分 300~400 → 适用域 81.8%~90.3% → Lipinski 通过 274 → 候选清单 20
```

- 排除逻辑同时比对 canonical SMILES 与 InChIKey，训练结构不会泄漏进筛选。
- 适用域沿用与 `egfr_external` 相同的判据：全部描述符在训练范围内且与最近训练分子
  Tanimoto ≥ 0.4。
- **回溯核对**（候选集自带测定值，未用于任何调参）：全体活性比 73.5%，分数最高 100 个
  中 86 个达标（95% CI [0.79, 0.93]），域内 79.8% vs 域外 45.2%。
- 报告明确写出：候选集本身是活性富集集合，**富集幅度不可外推为真实命中率**；
  该冻结模型在独立阴性组特异度为 0，不得用于自动决策。
- 记录候选清单多样性：20 条候选对应 **15 个唯一 Murcko 骨架**——二维描述符无法区分
  位置异构体与同系物，它们会得到完全相同的分数；需要多样性时应按骨架分组后排序。

**新增 `v3/figures.py`（SVG / PDF / TIFF）**

富集气泡图、核心靶点条形图、筛选分数分布、成药性面板。固定尺寸/DPI/调色板，
元数据去除时间戳。图表写入 `captures/` 而非 `outputs/`：随归档保存并参与完整性校验，
但复算不重渲染——渲染器版本差异不应让归档过期。`screen` 与 `network` 两条路线生效。

**依赖**

`v3/requirements.txt` 增加 `matplotlib==3.10.6`（此前 V3 无绘图依赖）。

**修复**

`screen` 报告的字符串拼接曾因三元表达式优先级导致域内/域外比例整段丢失，已修正。

**实测**

- V3 测试 **111 passed**（新增 `test_screen.py` 15 项：边界、去重、域判定、RO5、
  自洽性、交接绑定、图表三格式）。
- 闭环实跑：LLM 自主选择 `screen` 并正确解释为何不是 `egfr_rf`；归档复算 **byte-identical**，
  `added_members_not_in_archive` 为空。

## P0 收口与文档校正轮 · 第五轮（2026-12-02）

**P0-01 收口**

`raw.githubusercontent.com` 偶发 `RemoteDisconnected`，使联网契约测试假失败。
`lab/research.py` 的 `timeout=(6,30)` 受 bootstrap 哈希保护不可改，因此新增
`pharm-lab/tests/_net.py`：仅在联网测试模块内为 `requests` 注入更长超时
（connect 15 s / read 300 s）与 4 次退避重试。离线测试保持严格行为。

实测：

```
test_public_contract（单独）      Ran 2 tests in 287.961s — OK
   Huangqi compounds: 19 | drug genes: 156 | disease genes: 15 | OT release: 26.09
   Online 5AUW + CID 5280343 to Vina: 9 poses
完整套件（PHARM_LIVE_SOURCES=1）  Ran 13 tests in 116.671s — OK
```

一次完整套件运行曾因上游瞬时断连出现 1 error，重跑通过；已在 ACCEPTANCE §三 记录。

**文档校正**

- `v3/STATE.md` 仍停留在「四阶段集成」，根 `README.md` **完全未提及 V3**——评审会误认为
  项目只有 Streamlit 教学平台。两份文档已重写：STATE 反映当前环境、六条路线、
  测试命令与已知限制；README 顶部新增两个应用的对照表与启动方式，并声明
  Legacy 的指标不适用于 V3。
- `v3/ACCEPTANCE.md` 按本轮实测重写为 25 项台账，逐项给出证据与必须随结论说明的限制。

## 容器化验证轮 · 第四轮（2026-12-02）

在 WSL2 中安装 Docker 29.1.3，完成镜像构建、compose 启动与罐内真实科研运行；
完成 P0-21 压测。证据见 `ycg-v3-workspace/docs/ROUND4-VERIFICATION.md`。

**新增**

1. `.dockerignore`：排除 `.git`、`node_modules`、`v3/vendor`、历史模型权重与本地运行数据，
   避免把数百 MB 打进构建上下文。
2. `v3/tests/stress_probe.py`：对运行中工作站的压力/容量探针（非 mock）。

**结果**

- 镜像 `ycg-research-studio:3.0` 构建成功（22/22 步），`v3.bootstrap` 在容器内
  通过 `CORE_HASHES` 校验；容器内 `streamlit` 未被导入，无 UI 依赖成立。
- `docker compose up`：api `healthy`，worker 由 `service_healthy` 触发启动；
  从 Windows 主机经 `127.0.0.1:8000` 可访问 SPA 与 API。
- 罐内提交 `target` 任务 → `complete 复算通过`，归档 64,697 B，含 `handoff` 且证据绑定有效。
- 卷共享验证：api 与 worker 均挂载 `/dev/sdd`，看到同一批 SQLite 与归档文件。
- 压测：32 并发创建全成功（p95 0.844 s）；8 个并发 approve 竞争时恰好 1 个 201、
  7 个 409；385,824 B CSV 被 422 拒绝；运行中任务可取消；读路径 p95 32 ms。

**修复（均为本轮测试自身的错误）**

压测规模不足（4000 行仅 125 KB，未达 256 KiB 上限）导致假失败，改为 12000 行；
并发竞争用例按排序后索引取响应导致错位，改为按状态码筛选。

**环境**

Docker Hub 直连超时，改用 `docker.m.daocloud.io` 镜像加速（返回 401 视为可达）。
WSL 允许 root 直接启动，无需 sudo 密码。

## 真实 LLM 接入轮 · 第三轮（2026-12-02）

接入 DeepSeek Provider，打通 P0-09 / P0-10；加固 P0-21 / P0-22；落盘 P0-23。
证据见 `ycg-v3-workspace/docs/ROUND3-VERIFICATION.md`。

**新增 / 修改**

1. `planner.py`：`max_tokens` 由硬编码 240 改为默认 1600 并可由 `YCG_LLM_MAX_TOKENS` 覆盖。
   推理模型会把思考计入该预算，旧值导致 `finish_reason=length`、`tool_calls` 缺失，
   却被报成 `KeyError`（看起来像「不支持工具调用」）。现区分预算耗尽 / 未返回工具调用 /
   工具名越界三类失败并给出可操作诊断。
2. `science.py`：数据源超时与重试可配置（默认 read=180 s / 4 次），用 `_TimeoutProxy`
   只覆盖 timeout、不改 Pharm-Lab 字节；永久性 HTTP 错误不重试且原样抛出。
3. `archive.py`：缺失/畸形成员统一为 `ValueError`（原为 `KeyError`/`JSONDecodeError`，
   会使 API 变成未处理的 500）；复算只比较归档**声明的**成员，当前代码多产出的成员
   报告为 `added_members_not_in_archive`，避免新增交接后所有历史科研包过期失效。
4. `tests/test_hardening.py`：新增 24 项加固测试（主机允许列表、本地变异门禁、
   输入边界、路径探针、并发提交、归档完整性、提供方故障）。
5. `v3/Dockerfile`：`hadolint` 零告警（根目录旧 Dockerfile 仍有 2 条）。
6. `docs/LICENSING.md`：授权、来源、第三方许可、原创性与 AI 辅助声明。

**实测**

- `deepseek-flash` / `deepseek-v4-pro` 均返回合法 `propose_plan` 工具调用。
- 完整闭环：自然语言 → LLM 计划（1374 tokens，reasoning 683）→ 人工审核 →
  TEMSP/UniProt/Hetionet/STRING/Enrichr 真实计算 → 复算通过（归档 1.9 MB）。
- 门禁：人为指定跳过交集的计划在 approve 时返回 **409**；遗漏 STRING/富集亦被提示。
- V3 测试 **96 passed**；Legacy 75 passed, 1 skipped；Pharm 13 OK (skipped=2)。

**未完成**

Docker 运行时仍未验证（WSL 内 `sudo` 需交互密码，`newuidmap` 缺失使 rootless 不可用）；
压力/容量测试未做；无多租户鉴权。

## Windows 本机复核轮 · 第二轮（2026-12-01）

关闭 P0-01 / P0-08 / P0-12 / P0-18，补齐 V3 部署工件。证据见
`ycg-v3-workspace/docs/ROUND2-VERIFICATION.md`。

**新增**

1. `v3/Dockerfile`：V3 运行时镜像（node 构建前端 → python 3.12 运行时），
   构建期执行 `v3.bootstrap` 并保留哈希校验，非 root，含 HEALTHCHECK。
   根目录 `Dockerfile` 仍服务 Legacy Streamlit，两者用途不同。
2. `docker-compose.yml`：`api` + `worker` 共享单一数据卷（SQLite 与归档必须同卷）。
   容器内绑定 `0.0.0.0` 仅为端口映射，`TrustedHostMiddleware` 允许列表未放宽。

**修复（含上一轮的错误更正）**

3. `science.py` 新增 `trained_handoff`，为 `egfr_rf` 补齐湿实验交接。
   上一轮声明「6/6 路线已接入」有误，实际为 5/6：该路线输出由 `science.py`
   内部独立分支生成，未经 `target_handoff`。现 6/6 均已逐路线实跑验证。
   `egfr_rf` 交接显式写出类别不平衡：平衡准确率 0.5500，50 个阴性中仅 5 个被正确判定。

**实测**

- Pharm-Lab：离线 `Ran 13 tests OK (skipped=4)`；置 Vina 与 Open Babel 于 PATH 后
  `OK (skipped=2)`，转通过者含 `test_real_executable_and_reproducible_archive`。
- `egfr_rf`：1328 训练 / 278 测试，骨架交集 0，ROC-AUC 0.8768，平衡准确率 0.5500；
  `model_id` 与 PHASE4 记载的冻结模型 SHA-256 一致，训练可复现。
- `redock`：Vina 1.2.5 实跑，9 个姿势，最佳姿势重原子 RMSD **0.7389 Å**；
  口袋中心与 pharm-lab README 记载逐位一致。
- `feedback`：R `sleep` 配对检验 `mean_difference=1.58`、`ci95=[0.700114, 2.459886]`，
  与 R 的 `t.test(paired=TRUE)` 一致；离线复算一致；错误父包被拒绝。

**环境**

AutoDock Vina 1.2.5（官方直链被重置，经镜像取得，SHA-256 `b5a23b22…`）；
Open Babel 3.2.1；补装 `matplotlib-venn` / `pyvis` / `jsonpickle` 供 Pharm 测试。

**修复：跨两仓库的测试时序脆弱性**

`Streamlit AppTest` 默认墙钟预算为 3 秒。页面首次导入 rdkit / matplotlib / py3Dmol
实测需 4.88 秒，超时被伪装成产品缺陷（`RuntimeError: AppTest script run timed out after 3(s)`），
而页面行为本身正确。为 `tests/test_page_boundaries.py`（7 处）与
`pharm-lab/tests/test_extended.py`（5 处）、`test_structure_lookup.py`（6 处）
共 18 处 `AppTest.run()` 显式传入 `timeout=30`，断言强度不变。
修复后：`test_page_boundaries.py` 10 passed；Pharm `OK (skipped=2)`；
Legacy 全量 `75 passed, 1 skipped`。此类脆弱性会在冷启动或低配机器上随机失败，
修复后结论与机器快慢解耦。

**未完成**

Docker 未安装，镜像与 compose 未实际运行；LLM 密钥缺失；Pharm-Lab 与 TCMSP 授权未确认；
联网契约测试存在一次 `raw.githubusercontent.com` 超时（判为瞬时波动，未重试收口）。

## Windows 本机复核轮（2026-12-01）

在 Windows 10.0.26300 上以 Python 3.12.16（V3）与 3.11.15（Legacy）独立复核既有实现，
并修复三项真实缺陷。详细证据见 `ycg-v3-workspace/docs/ROUND1-VERIFICATION.md`。

**修复**

1. `bootstrap.py`：Pharm-Lab 检出改为强制 `core.autocrlf=false` / `core.eol=lf`。
   仓库 B 仅声明 `* text=auto`，在全局 `autocrlf=true` 下检出为 CRLF，导致 `CORE_HASHES`
   字节校验必然失败。校验失败时现区分「行尾转换」与「真实内容变更」并给出可操作诊断。
2. `archive.py` + 新增 `replay_compare.py`：跨平台离线复算引入分级判定。
   原实现用字节相等比较，而 numpy/BLAS 的 SIMD 归约顺序在 MSVC 与 GCC 上不同，
   导致同一输入产生 ULP 级差异（实测最大相对偏差 1.3e-15）并使复算恒失败。
   现返回 `byte-identical` / `numerically-equivalent`（附最大相对偏差）/
   `divergent` / `uncomparable`；结构、字符串、整数与超容差差异仍然失败。
3. 新增 `handoff.py` 并接入全部 6 条路线：此前 `handoff.json` 仅 `target` 与
   `herb_disease` 产出，`network`/`egfr_rf`/`egfr_external`/`redock` 缺失。
   统一契约 `ycg-handoff/1` 要求每条命题带 `falsifier`、绑定内容寻址证据、
   `signed_by_platform` 恒为 `false`，且拒绝含有实验方案细节的表述。

**本机实测**

- Legacy：`75 passed, 1 skipped`（跳过项为 `tests/test_task_runtime.py:33`，
  Windows 无 POSIX SIGTERM）。与「76 项」的差异为平台限制，已记入部署注意事项。
- V3：原 34 passed；新增 38 项后 **72 passed**，零回归。
- 前端：`tsc --noEmit` + `vite build` 通过，单端口服务 SPA 与 API。
- 真实科研路线端到端（在线获取，无模拟数据）：
  `target`、`herb_disease`、`network` 均 `complete 复算通过`；
  `egfr_external` 离线复算 `numerically-equivalent`。

**实测科研数值（甘草 × DOID:9352）**

成分 280 → OB/DL 筛得 92 → 交集 42 基因（含 EGFR：P00533 / 1956 / CHEMBL203）；
STRING 身份核对 42/42，边 179；GO 检验 5407 项 q<0.05 284 项；
KEGG 检验 320 项 q<0.05 101 项，最显著为 AGE-RAGE 糖尿病并发症通路（q=1.69e-10）。
核心靶点排序 IL6 → AKT1 → TNF → EGFR → SERPINE1。

**未完成**

`egfr_rf` 训练重跑、Vina 实跑、真实实验数据回流、真实 LLM 密钥、Pharm-Lab 授权确认、
Docker 与多用户部署、Pharm-Lab 四套件独立重跑。

## V3.0 阶段性集成

本次集成引入独立的 Legacy 与 V3 CI，保留四阶段祖先提交。依赖特批仅适用于 #5、指定仓库与分支、稳定基准和单一文件 `v3/requirements.txt`，内容固定为 Git Blob `c4c2ee01cef2a728ff4c0a1f87c07ce558b453fa`。专项依据为 [PR #6](https://github.com/d7ftjy8n4j-cell/aidd-platform/pull/6)。

**回滚流程。** 从最新 `origin/master` 建立回滚分支，核对 `v3.0-integration.1` 指向的普通合并提交及第一父提交 `6ca5af35ab3ad45343455cffde02f8dffe637e75`，执行 `git revert -m 1 v3.0-integration.1`。通过独立回滚 PR 审核受保护文件的删除、回归测试和 Streamlit 健康检查后再合入。后续已有其他变更时审查反向补丁和冲突。该流程保留原提交、标签和备份；本次依赖特批不适用于回滚 PR。


首个 P0 工作站已获总工程师验收。第二阶段的当前状态、实际结果和剩余门禁见 [PHASE2.md](PHASE2.md)。以下保留首轮记录。

2026-11-30：建立双库基线、环境清单和审计。Pharm 数据获取移出 UI 缓存；AIDD 公共模块按需导入。实现本地科研工作台、结构化计划、审核、任务状态、取消和重提、来源归档与复算。新增甘草/糖尿病与 EGFR 参考分析、独立 EGFR 骨架留出训练路线。加入了范围遗漏防护，保留早期模型误选与工具调用失败记录。
