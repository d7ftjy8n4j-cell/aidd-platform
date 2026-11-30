# 双仓库基线

| 历史工作树 | 默认分支 | 固定提交 | 跟踪文件 / Python 文件 | 已获取的历史提交（所有分支） |
|---|---|---|---:|---:|
| d7ftjy8n4j-cell/aidd-platform | master | 6ca5af35ab3ad45343455cffde02f8dffe637e75 | 115 / 68 | 78 |
| d7ftjy8n4j-cell/pharm-lab | main | 47e5e87ccc0d30322e8b94cc088722a959ebbbac | 38 / 28 | 10 |

基线通过 GitHub 仓库元数据、git ls-remote --symref、完整克隆和本地 rev-parse 交叉核实。两个历史工作树均保留。独立工作树分别使用 research/prometheus-p0 和 research/prometheus-core。源仓库外的未跟踪实验、个人电脑文件及部署端运行状态无法从 Git 核实。

evidence/ 下的 *.sha256 逐个记录检出字节，*.history.txt 保存提交关系，*.inventory.json 保存代码符号及行号、UI 耦合位置、表头、行数与文档索引。aidd-environment.txt、pharm-environment.txt 和 v3-environment.txt 记录各自的环境。requirements、Dockerfile、Conda 环境、CI、两套模型权重、数据卡、模型卡、失败案例和原始实验脚本全部包含在对应历史提交内。Pharm-Lab 基线没有 Dockerfile、Conda 环境或模型权重。

| 文件 | SHA-256 |
|---|---|
| rf_egfr_model_final.pkl | d238f603d7f4ae95257ed41e3a9fa9df0056bfdd026fd3e42e9aa2d45281ce1c |
| gcn_egfr_best_model.pth | 1578d3cb252ed3c89d8ce8ed24413e5a36f0a2a7ae9b18c9427c7d2db872edb7 |

在任一历史检出根目录可用 sha256sum -c 对应清单复查，Windows .bat 文件需保留 Git 指定的 CRLF。Git bundle verify 已核对两个基线的完整历史。本轮应用只读取基线的活性表，不覆盖模型、数据或旧实验。
