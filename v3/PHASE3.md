# 第三阶段首批交付 · 配对实验数据回流

从第二阶段 GitHub 提交 13142e5 开发。已完成任务的结果页可以导入配对 CSV、核对样本量与效应、保存审核意见并下载复算记录。本机单用户模式沿用研究者自报审核名。原始文件以字节保存于本地 SQLite；相同数据、元数据与父证据的重复导入会返回同一个快照。

## 在工作台上使用

打开已完成的计算任务，选择“查看结果”，再进入“配对实验回流”。“载入公开配对参考案例”可直接运行历史数据。自有实验请选择“导入实验 CSV”，填写数据来源、终点、单位、参照条件和比较条件，上传 UTF-8 文件。表头为：

```csv
sample_id,condition,replicate_id,value,unit
```

一个 sample_id 代表一个独立实验单位（比如一名受试者或一份独立生物样本）。每个样本都要经历两个条件，各条件下技术重复分别编号。审核人需要根据实验记录核对独立性、条件顺序、测量单位、来源和用途。若样本来自两个独立组，请勿复用编号强行匹配。上传结果会显示待核对的预览。确认审核意见后可下载 JSON 记录。

每个样本在每个条件下先对技术重复取算术平均。效应为各样本“比较条件减参照条件”的差值均值，双侧 95% 区间采用配对差值的 Student t 分布，自由度为独立配对数减一。该区间依赖独立实验单位、差值近似正态的假设。零差值方差时仅报告效应。所有行纳入计算；缺失、不完整配对、重复标识、混合单位及非有限值触发拒收。当前实现覆盖一个连续终点和两个配对条件。

## 方法核验

R datasets 的 sleep 数据记录了 10 名患者在两个药物条件下相对对照的睡眠时数增量，共 20 条观测。原始研究为 Cushny 与 Peebles（1905），DOI 10.1113/jphysiol.1905.sp001097。R 文档将两个条件作为重复测量处理。随附 CSV 取自 Rdatasets 的转录，SHA-256 为 5563ff4da6cf477df91551d9455f905dd0090cd82948fca985eda8a5440e548f。文件仅含公开历史数值与编号；来源见 [R 数据说明](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/sleep.html) 和 [CSV 转录](https://vincentarelbundock.github.io/Rdatasets/csv/datasets/sleep.csv)。

以条件 2 减条件 1，平均差为 1.58 h，95% 区间约为 0.7001 至 2.4599 h。公开案例在工作台固定标为“独立方法核验”。绑定的父科研包用于追溯软件流程；该结果不支持对甘草、EGFR 或 DAPK1 作生物学推断。

## 离线复算

从项目根目录、在已安装 v3/requirements.txt 的环境中运行：

```sh
python -m v3.feedback v3/evidence/phase3/sleep-reference.json
python -m v3.feedback v3/evidence/phase3/sleep-reference.json --parent /path/to/network.zip
python -m pytest -q v3/tests
```

第一条复核原始 CSV、父任务引用、元数据和统计结果；第二条同时核对父科研包的完整字节。研究者的解释随审核记录保留。本轮尚待接入项目自有实验，正式假设修订需要与计算假设匹配的授权数据及研究者判断。
