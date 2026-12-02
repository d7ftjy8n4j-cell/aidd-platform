# 🧬 药尘光 · 靶点导向的 AI 药物发现教学设计平台

[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io)
[![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org)
[![RDKit](https://img.shields.io/badge/RDKit-3D9970?logo=python&logoColor=white)](https://www.rdkit.org)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikit-learn&logoColor=white)](https://scikit-learn.org)
[![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python)]()
[![License](https://img.shields.io/badge/License-MIT-green)]()

🔗 **在线体验**：[https://yaochg.streamlit.app/](https://yaochg.streamlit.app/)

---

## 📌 本仓库包含两个独立应用

| 应用 | 入口 | 技术栈 | 定位 |
|---|---|---|---|
| **药尘光 V3.0 · YCG Research Studio** | `v3/` · [启动说明](v3/STATE.md) | FastAPI + React + 独立 Worker | 科研工作站：真实数据、证据链、可复算 |
| 教学平台（本 README 以下内容） | `app.py` | Streamlit | AIDD 教学演示 |

两者**互不依赖**：`v3/` 不导入 `streamlit`（有测试断言），`app.py`/`pages/` 不导入 `v3`；
依赖清单分别是 `v3/requirements.txt`（Python 3.12）与 `requirements.txt`（Python 3.11）。

```bash
# V3 工作站（科研用途）
pip install -r v3/requirements.txt && python -m v3.bootstrap
cd v3/frontend && npm ci && npm run build && cd ../..
python -m v3.start --port 8000        # → http://localhost:8000

# 或容器化
docker compose up --build
```

V3 的状态、六条研究路线、测试命令与已知限制见 [v3/STATE.md](v3/STATE.md)；
当前验收台账见 [v3/ACCEPTANCE.md](v3/ACCEPTANCE.md)。

> ⚠️ 以下内容描述的是 **Legacy 教学平台**，其结论与指标不适用于 V3 的科研结果。

---

## 📖 项目简介

**药尘光**是一款面向 **AIDD（AI 辅助药物设计）教学** 的交互式 Web 平台，**不限定单一靶点**：输入任意靶点名（EGFR、HER2、BTK…）即可检索真实活性数据、清洗、现场训练模型并预测新分子。平台集成 **随机森林（RF）** 与 **图神经网络（GNN）** 双引擎，覆盖从公共数据库挖掘、分子活性预测、成药性评估、化学空间探索、蛋白-配体结构分析、分子对接、分子动力学模拟到 MM-GBSA 结合自由能计算的全流程。

> ℹ️ **内置模型说明**：平台的 RF / GNN 预训练模型仍基于 **ChEMBL EGFR（CHEMBL203）** 活性数据训练（AUC ≈ 0.87 / 0.85），可直接用于 EGFR 相关分子的预测；**其他靶点请在 🎓 教学实验室 现场下载数据、现场训练小模型**。

> *"双核驱动，理形相生"* —— 随机森林捕捉「经验之理」，图神经网络感知「结构之形」，双引擎相互验证，让 AI 决策透明可解释。

**教学定位**：适合药学、化学、生物信息学等专业的本科生/研究生，零基础上手，浏览器即开即用。通过渐进式标签页引导，直观对比传统特征工程与深度学习方法在药物发现中的表现。

---

## 🧭 AIDD 学习路径（13 个顶层标签页，部分含子标签）

> 🎓 **教学实验室** 位于首页之后（第 2 个标签），它同时承担「数据获取」职责——
> 原「📦 数据获取」标签页已并入本页（ChEMBL 靶点检索 / PubChem 相似性 / CSV·Excel 上传）。

| 阶段 | # | 页面 | 子标签 | 教学目标 |
|:---:|---|------|------|----------|
| 🔰 入门 | 1 | 🏠 **首页** | — | 建立整体认知 + 快速上手引导 |
| 🎓 教学 | 2 | 🎓 **教学实验室**（含数据获取） | — | ChEMBL / PubChem / CSV 取数 + 下载→清洗→现场训练 RF/GNN→预测，小模型可复用 |
| 🤖 预测 | 3 | 🧪 **分子预测** | — | RF + GNN 双引擎 + SHAP 解释 + 不确定性 |
| 🧪 评估 | 4 | 🧪 **分子评估** | 🛡️药物筛选 · 🔍化学依据 | Lipinski / PAINS / Brenk + 描述符 + 相似性 |
| 🎯 设计 | 5 | 🎯 **药效团设计** | — | 3D 药效团特征提取与模型生成 |
| 🗺️ 探索 | 6 | 🗺️ **化学空间** | 🧩分子聚类 · 🧩公共子结构 | Butina 聚类 + UMAP + MCS 骨架发现（可调用教学实验室小模型打分） |
| 🔬 结构 | 7 | 🔬 **结构分析** | 🔗3D可视化 · 💊相互作用 | 3D 渲染 + PLIP 非共价作用检测 |
| 🔗 对接 | 8 | 🔗 **分子对接** | 🔗单分子 · 🧩批量 | Smina 精确对接 + 虚拟筛选排序 |
| ⚛️ 模拟 | 9 | ⚛️ **分子动力学** | ⚛️MD模拟 · ⚛️MM-GBSA | OpenMM 全原子 MD + 结合自由能 (ΔG) |
| 🧬 拓展 | 10 | 🧬 **激酶相似性** | — | KLIFS-IFP 激酶组选择性分析 |
| | 11 | 🧬 **分子生成** | — | LSTM 自回归生成新颖候选分子（内置数据集为 EGFR 抑制剂，支持小模型打分筛选） |
| ⚡ 整合 | 12 | ⚙️ **自动化流程** | — | 预测→筛选→药效团→相似性一键串联 |
| 📊 总结 | 13 | 📊 **模型与系统** | 📈性能 · 🏗️架构 · 📚关于 | 模型评估 + 双引擎架构 + 技术栈 + 项目背景 |

> **设计理念**：遵循「数据获取 → 单点分析 → 多维探索 → 结构可视化 → 计算模拟 → 流程整合 → 总结反思」的 AIDD 认知规律。  
> 每个标签页和子标签均有 **🎓 教学弹窗**，点击即可学习相关理论——从 Lipinski 五规则到 AMBER 力场，从 SHAP 瀑布图到 LSTM 温度采样。

### 🗂️ 功能速览

| 模块 | 页面 | 一句话说明 |
|------|------|------|
| 📥 数据层 | 教学实验室（含数据获取） | ChEMBL / PubChem 检索 + CSV 上传 + 下载→清洗→现场训练→预测四步闭环 |
| 🤖 预测层 | 分子预测 | RF + GNN 双引擎 + SHAP 解释 + 不确定性估计 |
| 🧪 评估层 | 分子评估 | 成药性 (Lipinski) + 毒性 (PAINS/Brenk) + 理化性质 |
| 🎯 设计层 | 药效团设计 | 3D 药效团特征提取 |
| 🗺️ 探索层 | 化学空间 | Butina 聚类 + UMAP + MCS 骨架发现 |
| 🔬 结构层 | 结构分析 | 3D 渲染 + PLIP 相互作用检测 |
| 🔗 对接层 | 分子对接 | 单分子精确对接 + 批量虚拟筛选 |
| ⚛️ 模拟层 | 分子动力学 | OpenMM MD + MM-GBSA 结合自由能 |
| 🧬 拓展层 | 激酶相似性 · 分子生成 | KLIFS 选择性 + LSTM 从头设计 |
| ⚡ 整合层 | 自动化流程 | 预测→筛选→药效团→相似性一键串联 |
| 📊 总结层 | 模型与系统 | 性能 + 架构 + 技术栈 + 背景（四合一） |

---

## ✨ 核心功能详解

### 📦 数据获取（现并入 🎓 教学实验室）—— AIDD 的起点
- **ChEMBL 检索**：按靶点名称（如 EGFR / HER2 / BTK，**不限定靶点**）获取化合物活性数据，支持 IC50 / Ki / Kd / EC50 与物种过滤
- **PubChem 相似性搜索**：输入 SMILES，按 Tanimoto 相似度查找类似化合物
- **文件上传**：支持 CSV / Excel，自动检测 SMILES 列
- **一键流转**：获取结果可直接送入分子聚类或自动化流程

### 🧪 分子活性预测 —— 双引擎核心
- **随机森林（RF）**：12 个 RDKit 分子描述符（200 棵决策树），5 折交叉验证 AUC ≈ **0.868**
- **图神经网络（GNN）**：3 层 GCN，13 维原子特征，端到端学习分子图拓扑
- **三种模式**：标准（RF）、高级（GNN）、双模型对比
- **可解释性**：
  - **SHAP 瀑布图**：分解每个描述符对预测的贡献
  - **不确定性估计**：通过随机森林 200 棵树的投票方差评估预测可信度
- 支持批量 SMILES 与 CSV 导出

### 🛡️ 药物筛选 —— 成药性关卡
- **Lipinski 五规则（Ro5）**：MW ≤ 500、LogP ≤ 5、HBA ≤ 10、HBD ≤ 5
- **毒性警报**：PAINS（泛测定干扰化合物）+ Brenk（不良子结构）
- 支持单分子评估与批量筛选，输出统计报告与可视化图表

### 🔍 化学依据 —— 分子性质剖析
- 分子描述符计算（LogP、TPSA、HBA/HBD、可旋转键等）
- 基于 Morgan 指纹的参考分子相似性搜索
- RF 与 GNN 分子表示对比

### 🎯 药效团设计 —— 活性特征提取
- 从多个活性分子中提取共同药效团特征（氢键供/受体、疏水区、芳香环）
- 生成 3D 药效团模型，指导分子优化方向

### 🧩 分子聚类 —— 化学空间探索
- **Butina 算法**：基于 Tanimoto 距离的层次聚类
- 支持 Morgan / RDKit 指纹，可调距离阈值
- **UMAP 降维可视化**：化学空间 2D 投影，按簇着色
- 簇浏览器展示代表分子结构，支持一键送入自动化流程

### 🧩 最大公共子结构（MCS）—— 骨架发现
- 识别多个活性分子的最大公共子结构
- 可视化公共骨架，辅助骨架跃迁与先导化合物优化
- 预置 EGFR 抑制剂系列模板（示例，可替换为自定义分子组）

### 🔗 3D 结构可视化 —— 蛋白-配体观察
- PDB ID 或本地文件加载蛋白-配体复合物
- 多种显示样式：cartoon、stick、sphere、surface
- 实时旋转、缩放、平移，支持自定义配色
- 推荐示例结构（EGFR 体系）：3POZ（Takeda-285）、1M17（埃罗替尼）、2ITY（吉非替尼）

### 💊 蛋白-配体相互作用 —— 分子间作用力
- 自动检测氢键、疏水接触、π-π 堆积、盐桥等非共价相互作用
- 2D 相互作用图谱 + 3D 可视化联动
- 支持从 MD 模拟页面直接衔接数据

### 🔗 分子对接 —— 计算结合模式
- 基于 Smina（AutoDock Vina 分支）的配体-蛋白对接模拟
- 自定义对接盒子（grid box），可视化结合姿态与打分

### 🧩 批量对接 —— 虚拟筛选方法论
- 多配体 SMILES 并行对接至同一靶点蛋白
- 按结合能排序，对比分析不同配体的亲和力
- 参考 TeachOpenCADD T015 + T018

### ⚛️ 分子动力学模拟 —— 蛋白-配体动态行为
- 基于 **OpenMM** 对蛋白-配体复合物进行全原子 MD 模拟
- 三步标签页：输入设置 → 执行监控（异步模拟 + 实时进度） → 轨迹分析
- 支持轨迹下载与下游分析衔接
- 参考 TeachOpenCADD T019

### ⚛️ MM-GBSA —— 结合自由能估算
- 从 MD 轨迹计算蛋白-配体结合自由能 (ΔG = G_complex - G_receptor - G_ligand)
- 使用 GB-Neck2 隐式溶剂模型，基于 OpenMM + MDTraj，单轨迹协议
- 支持多帧采样、结果可视化与下载

### 🧬 激酶相似性 —— 选择性分析
- 基于 **KLIFS-IFP** 相互作用指纹比较不同激酶的结合模式
- 预置 12 种激酶：EGFR, ErbB2, ErbB4, CDK2, CDK4, MET, KDR, LCK, SRC, ABL1, BRAF, p38α
- 评估化合物对 EGFR 家族成员（示例）及脱靶激酶的选择性

### 🧬 分子生成 —— AI 驱动的从头设计
- 字符级 LSTM 自回归生成新 SMILES 分子
- 借鉴 **REINVENT** 范式，支持温度采样和迁移学习（内置迁移学习数据集为 EGFR 抑制剂，可替换为其他靶点）
- 参考 TeachOpenCADD T034

### ⚙️ 自动化流程 —— 一键全流程
按需组合 6 大模块，串联为完整筛选管线：
1. 🌲 随机森林预测
2. 🧠 GNN 预测
3. 💊 ADME / Ro5 筛选
4. ⚠️ 不良子结构筛查
5. 🎯 药效团匹配
6. 🔍 相似性搜索

支持单分子、CSV 批量、从其他页面导入数据。

### 🎓 教学实验室 —— 亲手走一遍四步闭环
- **步骤 1 下载**：输入任意靶点名（EGFR / HER2 / BTK …），选活性类型（IC50 / Ki / Kd / EC50）与下载量（默认 300，最大 2000），从 ChEMBL 拉取**真实**活性数据并换算 pIC50
- **步骤 2 清洗**：去重 → SMILES 有效性检查 → 活性阈值过滤（≥ 阈值记活性、≤ 阈值−1 记非活性、中间地带丢弃）→ 计算 12 个 RDKit 描述符；每一步的**剩余/移除数量**都用 `DataStage` 记录并逐个展开
- **步骤 3 现场训练**：随机森林（12 个描述符，秒级，含 ROC 曲线与特征重要性）与 GNN（13 维原子特征，5~50 轮可调，**训练曲线逐 epoch 实时刷新**）
- **步骤 4 预测**：输入 SMILES，看刚训练出的 RF 与 GNN 分别给出什么活性概率与判断
- 教学核心：*不给你答案，给你流程*——阈值是人为定的、特征是人的假设、小数据集的 AUC 会虚高，这些都直接摆在页面上

### 📊 模型与系统 —— 总结与反思
将「模型分析」「技术详情」「关于项目」三合一，包含：
- **模型性能**：RF / GNN 的 AUC、准确率、特征重要性排序、混淆矩阵、训练曲线
- **双引擎架构图**：SMILES → RF 分支 / GNN 分支 → 集成决策
- **技术栈一览**：Streamlit + PyTorch Geometric + RDKit + scikit-learn + OpenMM + SHAP
- **项目背景**：数据来源（ChEMBL 13,286 化合物）、开源协议、致谢

### 📤 KNIME 导出 —— 对接外部工作流
- 支持将平台分析结果导出为 KNIME 兼容格式（CSV + 元数据 + 工作流描述符）
- 与 TeachOpenCADD-KNIME W1-W8 工作流对齐
- 一键下载 ZIP 包，可直接导入 KNIME Analytics Platform

---

## 🚀 快速开始

### Windows 一键启动（推荐）

双击仓库根目录下的 **`启动药尘光.bat`** 即可。它会：

1. 设置两个 OpenMP 环境变量（`KMP_/OMP_DUPLICATE_LIB_OK=TRUE`）——缺了它们 Windows 下 import shap / torch 会崩 (0xC06D007F)
2. **直接调用 `egfr-md` 环境里的 `python.exe`**（依次找 `%APPDATA%\mamba`、`%USERPROFILE%\miniforge3|miniconda3|anaconda3`、`%LOCALAPPDATA%\mamba` 下的 `envs\egfr-md\python.exe`，都找不到才回退 `conda activate egfr-md`）——所以**不要求 conda 出现在 PATH 里**
3. 先探测 8501：**服务已在跑就只打开浏览器**，不会起第二个实例（旧版会在 8502 起第二份，却把浏览器指向旧的 8501）
4. 否则启动 Streamlit，并**等 `/_stcore/health` 返回 200 之后才打开浏览器**（旧版是启动前就 `start`，必然先看到一个「无法访问此网站」）
5. 退出码非 0 时打印常见原因（端口被占用 / 缺依赖）并暂停窗口，方便照着修

可用环境变量覆盖：`set YCG_PORT=8600`（换端口）、`set YCG_NO_BROWSER=1`（不自动开浏览器）、`set YCG_PYTHON=<python.exe>`（指定解释器）。

> ⚠️ 两个前提：已创建 `egfr-md` 环境（见下方 conda 安装步骤）并安装 `requirements.txt`；系统里有 `curl.exe`（Windows 10 1803+ 自带，用于探测端口）。
>
> 🔧 **维护提醒**：这个 `.bat` 的 `rem` 注释必须保持**纯 ASCII**。cmd.exe 在 `chcp 65001` 下遇到成片的非 ASCII 注释会丢失字节对齐，把中文残句当命令执行（控制台冒出 `'xx' is not recognized as an internal or external command`）。中文只放在 `echo` / `title` 行——那些是给用户看的输出，不受影响。

### 本地运行（推荐 conda）

```bash
# 1. 克隆仓库
git clone https://github.com/d7ftjy8n4j-cell/aidd-platform.git
cd aidd-platform

# 2. 创建虚拟环境（需要 conda 以支持 OpenMM/OpenBabel 等编译依赖）
conda env create -f environment_md.yml
conda activate egfr-md

# 3. 安装 PyPI 依赖
pip install -r requirements.txt

# 4. 启动应用
streamlit run app.py
```

### 最小化安装（仅核心预测功能）

```bash
pip install streamlit rdkit-pypi scikit-learn pandas numpy
streamlit run app.py
```

> 无 conda 环境时，分子对接（需 OpenBabel + Smina）、分子动力学（需 OpenMM）、MM-GBSA（需 OpenMM + MDTraj）和蛋白-配体作用分析（需 PLIP）将自动降级但其他功能正常。

### 🧪 运行测试（开发）

`tests/` 下的单测需要 `pytest`：它不属于运行时依赖，单独放在 `dev-requirements.txt`，`environment_md.yml` 的 `pip:` 段也包含它。

```bash
# 1. 安装测试依赖（一次性）
conda activate egfr-md
pip install -r dev-requirements.txt

# 2. 在仓库根目录运行全部单测
set KMP_DUPLICATE_LIB_OK=TRUE
python -m pytest -q
```

> `KMP_DUPLICATE_LIB_OK=TRUE` 用于绕开 Windows 下 numpy/scipy/matplotlib 混装的 OpenMP 冲突（与 `启动药尘光.bat` 设置的是同一个变量）。
> 若不想激活环境（`Python` 的 `Scripts` 目录不在 PATH 上），改用 `conda run -n egfr-md python -m pytest -q`，或直接调用环境内的解释器，例如 `"%USERPROFILE%\AppData\Roaming\mamba\envs\egfr-md\python.exe" -m pytest -q`。

### Windows 兼容性说明

- **UTF-8 输出**：代码已内置 stdout/stderr UTF-8 重配置，GBK 控制台不会再因 emoji 输出崩溃
- **SHAP 三层防护**：Windows 下 numpy/scipy/matplotlib 混装可能触发原生崩溃（0xC06D007F）。应用内置：
  1. OpenMP 环境变量（`KMP/OMP_DUPLICATE_LIB_OK=TRUE`）
  2. `is_shap_available()` 子进程探测（崩溃隔离，主进程永不挂）
  3. SHAP 不可用时自动降级为 RF 原生 Gini 特征重要性图
- 若遇到 BLAS 相关崩溃，建议统一用 pip 重装数值栈：
  ```bash
  pip install --ignore-installed --force-reinstall numpy==1.26.4 scipy==1.12.0 matplotlib==3.8.4
  ```

### Streamlit Cloud 一键部署

1. 将代码推送到 GitHub 仓库
2. 登录 [share.streamlit.io](https://share.streamlit.io)
3. 点击 **New app** → 选择仓库 → 主文件设为 `app.py`
4. 点击 **Deploy**（已内置 `packages.txt` 和 `Dockerfile`）

---

## 📁 项目结构

```
.
├── app.py                      # 主入口（st.navigation 13 页，5 组合并标签）
├── 启动药尘光.bat              # Windows 一键启动器（直连 env python + 端口就绪后开浏览器）
├── requirements.txt            # PyPI 依赖（Streamlit Cloud 兼容）
├── dev-requirements.txt        # 开发/测试依赖（pytest，仅本地）
├── packages.txt                # apt 系统依赖
├── environment_md.yml          # conda 全栈环境（含 OpenMM/OpenBabel）
├── Dockerfile                  # Docker 镜像
├── .gitignore / .gitattributes # 工程规范（LF 统一 / 忽略缓存）
├── 🧪 tests/                   # pytest 单测（含 test_teach_lab.py，完全离线不访问网络）
│
├── 🧠 模型                     # rf_egfr_model_final.pkl / gcn_egfr_best_model.pth
├── 🔧 引擎                     # 12 个核心模块（predictor / filter / docking / md / …）
├── 📂 pages/                   # 12 个页面模块（clustering / pipeline / docking / md / teach_lab / …）
├── 🛠️ utils/                   # 11 个工具模块（fetcher / cluster / pipeline / shap / teach_lab / …）
└── 🧩 components/              # 可复用组件（knime_export / teach_lab_model：小模型打分）
```

> 完整文件清单见仓库。核心逻辑集中在根目录 `.py` 模块中，页面 UI 在 `pages/`，纯工具函数在 `utils/`。

---

## 🎯 使用指南

### 推荐学习路线（AIDD 教学 · 12 步）

| 步骤 | 操作 | 学习目标 |
|:--:|------|----------|
| 1 | 🎓 **教学实验室** → 从 ChEMBL 检索 EGFR 抑制剂数据，并走完下载→清洗→训练→预测 | 了解公共数据库 + 数据清洗与训练全流程 |
| 2 | 🧪 **分子预测** → 输入吉非替尼 SMILES，对比两种模型 | 体验 AI 预测，理解 RF vs GNN + SHAP |
| 3 | 🧪 **分子评估** → 评估吉非替尼的成药性与毒性风险 | 掌握 Lipinski 规则 + 理化性质 |
| 4 | 🎯 **药效团设计** → 从已知活性分子提取药效团特征 | 理解活性关键基团 |
| 5 | 🗺️ **化学空间** → 聚类降维 + MCS 骨架发现 | 探索化学空间与结构-活性关系 |
| 6 | 🔬 **结构分析** → 加载 2ITY 观察 3D 结合 + 相互作用 | 理解蛋白-配体三维结合 |
| 7 | 🔗 **分子对接** → 单分子精确对接 + 批量虚拟筛选 | 掌握计算对接与筛选方法论 |
| 8 | ⚛️ **分子动力学** → MD 模拟 + MM-GBSA 结合自由能 | 从静态到动态，定量评估亲和力 |
| 9 | 🧬 **激酶相似性** → 比较 EGFR 与 ErbB2 等家族成员 | 理解激酶选择性 |
| 10 | 🧬 **分子生成** → AI 生成新颖候选分子 | 体验生成式 AI 药物设计 |
| 11 | ⚙️ **自动化流程** → 运行一键全流程管线 | 串联各模块，形成完整认知 |
| 12 | 📊 **模型与系统** → 查看性能指标与系统架构 | 总结反思，理解全局 |

### 示例 SMILES

| 药物 | SMILES |
|------|--------|
| 吉非替尼 (Gefitinib) | `COC1=C(C=C2C(=C1)N=CN=C2C3=CC(=C(C=C3)F)Cl)OCCCN4CCOCC4` |
| 埃罗替尼 (Erlotinib) | `CCOCCOC1=C(C=C2C(=C1)C(=NC=N2)NC3=CC=CC(=C3)C#C)OC` |
| 奥希替尼 (Osimertinib) | `CN1CCN(CCOC2=C(C=C3C(=C2)N=CN=C3NC4=CC(=C(C=C4)F)Cl)OC)C1` |

---

## 📊 模型性能

| 模型 | AUC (5-fold CV) | 准确率 | 特征 | 可解释性 |
|------|:---:|:---:|------|:---:|
| 随机森林 | **0.868 ± 0.005** | **0.785 ± 0.007** | 12 个 RDKit 描述符 | ⭐⭐⭐ 高 (SHAP + 不确定性) |
| GNN (GCN) | **0.852 ± 0.006** | **0.772 ± 0.006** | 13 维原子特征 | ⭐⭐ 中 |

> **指标口径与复现**：上表为 **median split 协议**（ChEMBL CHEMBL203 IC50，13,286 条，pIC50 ≥ 中位数 7.0，类别 1.03:1 平衡）下 5 折分层交叉验证的**复现实测值**，两模型同数据同 split，可逐折比较。一条命令重跑：
>
> ```bash
> python scripts/train_rf_legacy_protocol.py                                    # RF → artifacts/rf_legacy_protocol_metrics.json
> python scripts/train_gnn.py --dataset legacy --tag legacy --epochs 25         # GNN → artifacts/gnn_metrics_legacy.json
> ```
>
> 初始训练声称值（RF 0.867/0.782，GNN 0.845/0.767，来源文件 `data/raw/gcn_cv_results.csv`）与复现值差异均 < 0.007；逐指标出处、Balanced Accuracy / MCC 与已知限制见 [docs/MODEL_CARD.md](docs/MODEL_CARD.md)，数据细节见 [docs/DATA_CARD.md](docs/DATA_CARD.md)。
>
> **泛化能力（10 随机种子骨架外推验证）**：把 train/test 划分为**零共享骨架**（Bemis-Murcko 分组）后，RF 的 AUC 为 **0.822 ± 0.029**（10 seeds，`scripts/scaffold_split_multiseed.py` → `artifacts/scaffold_multiseed_metrics.json`）。即：模型对**全新分子骨架**的排序能力约为 AUC 0.82，随机划分口径（0.868）对跨骨架泛化偏乐观约 5 个点——引用时请按用途选择口径，勿混用。
>
> **适用域（P1-02）**：模型仅对结构邻近分子可信——输入分子与训练集最近邻 Tanimoto 相似度 < 0.4 时 AUC 崩至随机水平（0.50），≥ 0.4 时 0.871（`scripts/applicability_domain.py` → `artifacts/applicability_domain_metrics.json`）。校准、基线对比、消融与失败案例见 `docs/MODEL_CARD.md` 与 `docs/FAILURE_CASES.md`。

> **训练数据**：ChEMBL EGFR 靶点（CHEMBL203），IC50 (nM) 筛选去重后 **13,286** 个唯一化合物（50.8% 活性）。内置模型只覆盖 EGFR；**其他靶点请到 🎓 教学实验室 现场下载并训练小模型**（同样的四步流程，数据换成你的靶点）。

### 模型选择建议

| 场景 | 推荐 | 理由 |
|------|:--:|------|
| 需要可解释的特征重要性 | RF | 特征工程透明 + SHAP 瀑布图 |
| 探索新型骨架分子 | GNN | 端到端学习，不依赖预设描述符 |
| 高可靠性要求 | 双模型 | 结论一致时可信度高 |
| 快速批量筛选 | RF | 推理速度快 |
| 需要量化预测可信度 | RF | 内置不确定性估计 |

---

## 🛠️ 技术栈

| 类别 | 技术 | 用途 |
|------|------|------|
| Web 框架 | Streamlit ≥ 1.60 | 交互式界面 |
| 传统 ML | scikit-learn | 随机森林模型 |
| 深度学习 | PyTorch + PyTorch Geometric | GNN 图神经网络 + LSTM 分子生成 |
| 模型解释 | SHAP | 特征贡献分析 |
| 化学信息学 | RDKit | 分子解析、描述符、指纹 |
| 3D 可视化 | py3Dmol / nglview | 蛋白-配体结构渲染 |
| 分子对接 | Smina (AutoDock Vina) | 计算结合姿态与亲和力 |
| 分子动力学 | OpenMM | 全原子 MD 模拟 |
| 自由能计算 | MDTraj + OpenMM | MM-GBSA 结合自由能 |
| 蛋白-配体作用 | PLIP | 非共价相互作用检测 |
| 降维可视化 | UMAP-learn | 化学空间 2D 投影 |
| 数据处理 | pandas / numpy | 数据清洗与统计 |
| 数据获取 | chembl_webresource_client | ChEMBL API 访问 |
| 激酶分析 | KLIFS REST API | 激酶结合模式相似性 |
| 工作流导出 | KNIME 兼容格式 | 外部工作流对接 |

---

## 📝 依赖说明

### 核心依赖（`requirements.txt`，Streamlit Cloud 可用）

| 包 | 最低版本 | 说明 |
|----|:---:|------|
| `streamlit` | 1.60.0 | Web 框架 |
| `rdkit-pypi` | 2022.9.5 | 化学信息学核心 |
| `scikit-learn` | 1.4.0 | 随机森林 |
| `torch` | 2.5.1+cpu | PyTorch 后端 |
| `torch-geometric` | 2.4.0 | 图神经网络 |
| `pandas` / `numpy` | 2.0.0 / 1.24 | 数据处理（numpy<2） |
| `shap` | 0.46.0 | 模型可解释性（Python 3.11 兼容） |
| `umap-learn` | 0.5.5 | 化学空间降维 |
| `plotly` | 5.18.0 | 交互式图表 |

### 可选依赖（需 conda 本地安装，Streamlit Cloud 不可用）

| 包 | 对应页面 | 说明 |
|----|----------|------|
| `openmm` / `pdbfixer` / `openff-toolkit` | 分子动力学 | MD 模拟引擎 |
| `mdtraj` | MM-GBSA | 轨迹分析与自由能计算 |
| `smina` / `openbabel` | 分子对接 / 批量对接 | 对接引擎与分子格式转换 |
| `plip` | 蛋白-配体作用 | 相互作用自动检测 |

以上包因需要 SWIG / C++ 编译环境，建议通过 conda 安装：
```bash
conda install -c conda-forge openmm openmmforcefields openff-toolkit pdbfixer mdtraj openbabel plip smina
```

### 开发/测试依赖（`dev-requirements.txt`，仅本地）

| 包 | 最低版本 | 说明 |
|----|:---:|------|
| `pytest` | 7 | 运行 `tests/` 下的单测（用例完全离线，不访问网络） |

`environment_md.yml` 的 `pip:` 段同样包含 `pytest`，因此 `conda env create -f environment_md.yml` 建出来的环境可直接跑测试。运行时清单（`requirements.txt`）刻意不含 pytest，避免 Streamlit Cloud / Docker 镜像里混入测试工具。

---

## 🙏 致谢与资源

- **数据来源**：[ChEMBL](https://www.ebi.ac.uk/chembl/)（EMBL-EBI）、[PubChem](https://pubchem.ncbi.nlm.nih.gov/)（NCBI）、[KLIFS](https://klifs.net/)（激酶结构数据库）
- **教程参考**：[TeachOpenCADD](https://github.com/volkamerlab/TeachOpenCADD)（T001, T007, T015, T018, T019, T034）
- **开源工具**：RDKit、PyTorch Geometric、Streamlit、scikit-learn、OpenMM、SHAP
- **项目仓库**：[GitHub](https://github.com/d7ftjy8n4j-cell/aidd-platform)

---

## 🤝 贡献

欢迎提交 Issue 和 Pull Request！本项目遵循开源精神，所有代码可供教学与科研复用。

## 📄 许可证

[MIT License](LICENSE)

---

## ❓ 常见问题

<details>
<summary><b>Streamlit Cloud 部署后某些页面报错？</b></summary>

部分页面依赖需 C++ 编译的包（OpenMM、OpenBabel、PLIP），无法在 Streamlit Cloud 构建。这些页面在云端会自动降级显示安装指引。**完整功能需本地 conda 环境**：
```bash
conda env create -f environment_md.yml
conda activate egfr
streamlit run app.py
```
</details>

<details>
<summary><b>分子动力学模拟需要多久？</b></summary>

教学演示（5,000 步 ≈ 10 ps）：CPU 约 2-5 分钟，GPU 约 30 秒。研究级模拟（500,000 步 ≈ 1 ns）：GPU 约 30-60 分钟。**推荐在有 NVIDIA GPU 的本地机器上运行**。
</details>

<details>
<summary><b>如何导入自己的分子数据？</b></summary>

在「📦 数据获取」页面支持 CSV/Excel 上传，只需包含 SMILES 列即可。也可通过 ChEMBL 靶点名或 PubChem 相似性搜索在线获取。获取后可直接送入分子聚类或自动化流程。
</details>

<details>
<summary><b>预测结果可靠吗？如何解读？</b></summary>

- **双模型一致** → 高可信度
- **双模型不一致** → 该分子可能具有特殊结构（RF 依赖预设描述符，GNN 学习图拓扑），建议参考 SHAP 解释和不确定性估计
- **不确定性低 + 概率远离 0.5** → 预测可信
- **不确定性高或概率接近 0.5** → 建议结合分子对接、MD 模拟进一步验证
</details>

<details>
<summary><b>页面间如何传递数据？</b></summary>

```
🎓 教学实验室（含数据获取）──→ 🧩 分子聚类 ──→ ⚙️ 自动化流程
        │  （训练好的小模型可被聚类/生成页复用）        ▲
        └────────────────────────────────────────────┘
🧪 分子预测 ────────────────────────────────────────┘
⚛️ 分子动力学 ──→ 💊 蛋白-配体作用（自动衔接）
```
所有中间结果通过 `st.session_state` 跨页面共享，无需手动导出/导入。
</details>

<details>
<summary><b>平台只能做 EGFR 吗？想分析别的靶点怎么办？</b></summary>

平台**不限定靶点**：🎓 教学实验室（含原「数据获取」功能）接受任意靶点名（HER2、BTK、CDK2…），可检索 ChEMBL 中该靶点的真实活性数据并走完清洗 / 建模流程。

需要注意：**内置的 RF / GNN 预训练模型是在 EGFR 上训练的**，直接拿去预测其他靶点的分子不具备科学意义——这正是 🎓 教学实验室 存在的理由：用你自己的靶点数据，现场训练一个小模型再看结果。
</details>

<details>
<summary><b>教学实验室下载数据很慢或超时？</b></summary>

ChEMBL 服务器在高峰期单次请求可能耗时数十秒，下载耗时基本与**请求次数**成正比（平台已把客户端单页上限从默认的 20 提到 1000，300 个分子通常只需几次请求）。

建议：
- 先按默认 300 个分子跑通流程，再考虑加大到 2000
- 客户端默认缓存 24 小时，重复下载同一个靶点会秒回
- 若长时间无响应，多半是 EBI 侧限流，等几分钟重试；也可以换活性类型（IC50 → Ki）再试
</details>

<details>
<summary><b>为什么「分子对接与虚拟筛选 (Smina)」提示未检测到 Smina 命令行工具？</b></summary>

**不是 Python 依赖冲突，而是"原生二进制根本装不上"：**

- Smina 是用 C++ 编译的可执行文件（AutoDock Vina 的分支），**PyPI 上不存在 `smina` 包**
  （`pip install smina` 返回 404），所以它无法出现在 `requirements.txt` 里；
- Streamlit Community Cloud 的构建只做两件事：`apt` 安装 `packages.txt` 里的系统包、
  `pip` 安装 `requirements.txt` 里的 Python 包。Debian 仓库里没有 smina，pip 里也没有，
  于是部署出来的容器天然缺这个二进制 → 页面必然提示未检测到。

**怎么让它能跑：**

| 路线 | 做法 |
|------|------|
| 本地（推荐） | `conda env create -f environment_md.yml`（含 smina），双击 `启动药尘光.bat` 启动 |
| Docker 部署 | 用仓库 `Dockerfile` 构建：镜像里会自动下载官方静态包到 `/usr/local/bin/smina` |
| 已有 conda 环境 | `conda install -c conda-forge smina`，**必须用激活了该环境的终端启动应用** |

> 💡 常见误判：smina 其实**已经装好**（Windows 下在 `...\envs\egfr-md\Library\bin\smina.exe`），
> 但若在 VS Code / PyCharm 里直接点运行、没有经过 `conda activate egfr-md`，
> 子进程的 `PATH` 就不包含 `Library\bin`，也会报"未检测到"。
> 当前版本已改为**先解析绝对路径**（`docking_utils.find_smina_executable()`：PATH → 当前环境 →
> 同机其它 conda 环境 → 常见系统路径），这类误判不会再出现。
</details>

---

<div align="center">

**双核驱动，理形相生**  
*从微观尘埃中寻找治愈之光*

</div>
