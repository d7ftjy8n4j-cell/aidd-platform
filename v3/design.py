"""Design elements for the suggested assays.

Every route needs the same five things spelled out for each assay it
suggests, and spelling them out once keeps the routes honest and the
handoff uniform. The platform still writes no protocol: no dose, no
concentration, no duration, no absolute sample size. It states the *shape* of
the design and the things a reviewer must clear.

The elements:

* **controls** — the positive and negative controls the assay needs;
* **statistics** — primary and secondary readouts plus the planned test;
* **sample_size_basis** — the effect and power to derive the size from, with
  the power calculation named, not a number;
* **reagents** — reagents and equipment the category implies;
* **ethics** — safety and ethics items that must be cleared before the assay
  runs.

The assay categories below are the ones the platform can meaningfully talk
about. They are categories, not protocols: "细胞活力测定" says what is being
measured, not how much compound to add.
"""

#: Design elements per assay category. Each entry feeds `ho.assay(...)`.
DESIGN = {
    "细胞活性（viability / proliferation）": {
        "controls": [
            "阳性对照：已知有效化合物，确认检测体系能读出效应",
            "阴性对照：载体对照与空白孔，排除溶剂与孔板效应",
            "细胞系对照：未处理细胞的基线读数",
        ],
        "statistics": [
            "主要读出：处理组与对照组的相对活性差",
            "次要读出：剂量-响应的 EC50（4PL）与 Hill 斜率",
            "计划检验：多组比较用 BH 校正后的 Welch t；剂量序列用 4PL 拟合",
            "效应量：Hedges' g 与 95% 置信区间",
        ],
        "sample_size_basis": [
            "样本量由预期效应量与检验效能共同决定",
            "效能计算以独立生物学重复为单位，技术重复不计入样本量",
            "先做效能分析再确定重复数；平台不代填具体 n",
        ],
        "reagents": [
            "细胞培养基与所需血清",
            "细胞活力检测试剂与读板器",
            "候选化合物与同批次载体",
        ],
        "ethics": [
            "细胞来源与伦理审批编号须在实验记录中留档",
            "若涉及人源细胞，需确认知情同意与使用范围",
        ],
    },
    "体外酶活性 / 激酶活性测定": {
        "controls": [
            "阳性对照：已知底物或已知抑制剂",
            "阴性对照：不含酶或含灭活酶的底物反应",
            "底物对照：无化合物的底物自发反应",
        ],
        "statistics": [
            "主要读出：抑制率与 IC50（4PL 拟合）",
            "次要读出：选择性与 Ki（若有底物浓度梯度）",
            "计划检验：独立重复的 IC50 报告几何均值与置信区间",
        ],
        "sample_size_basis": [
            "样本量由 IC50 的预期精度与重复次数决定（以效应量与检验效能共同确定）",
            "功效分析以独立酶批次或独立实验日为单位",
            "平台不代填具体 n",
        ],
        "reagents": [
            "纯化重组蛋白或细胞级酶提取物",
            "底物与缓冲液体系",
            "检测试剂与读板设备",
        ],
        "ethics": [
            "蛋白来源与批次记录须留档",
            "确认所用底物与化合物的生物安全等级",
        ],
    },
    "靶点表达定量（qPCR / Western blot）": {
        "controls": [
            "阳性对照：已知高表达条件的样本",
            "阴性对照：管家基因或无模板对照，排除背景与污染",
            "上样对照：总蛋白或总 RNA 归一化基准",
        ],
        "statistics": [
            "主要读出：相对表达量（ΔΔCt 或归一化灰度）",
            "次要读出：技术重复间的一致性",
            "计划检验：处理组与对照组表达差异，报告效应量与 95% 置信区间",
        ],
        "sample_size_basis": [
            "样本量由预期表达差异的效应量与效能决定",
            "生物学重复是最小分析单位，技术重复用于控制测量误差",
            "平台不代填具体 n",
        ],
        "reagents": [
            "RNA 提取与逆转录试剂",
            "引物与扩增/显色体系",
            "转膜与抗体（若做 Western blot）",
        ],
        "ethics": [
            "动物或人源样本的伦理审批编号须与实验记录绑定",
            "样本采集时间、处理与保存条件须记录",
        ],
    },
    "蛋白定量（ELISA）": {
        "controls": [
            "阳性对照：标准曲线点与质控品",
            "阴性对照：空白孔与无样品孔",
            "基质对照：加标回收样品，评估基质效应",
        ],
        "statistics": [
            "主要读出：由标准曲线换算的浓度",
            "次要读出：稀释线性与加标回收率",
            "计划检验：组间浓度差异，报告效应量与区间",
        ],
        "sample_size_basis": [
            "样本量由预期浓度差异的效应量与检验效能决定",
            "稀释倍数按标准曲线的可测范围确定",
            "平台不代填具体 n",
        ],
        "reagents": [
            "ELISA 试剂盒与标准品",
            "稀释液与洗板缓冲液",
            "酶标仪",
        ],
        "ethics": [
            "样本来源与伦理审批须留档",
            "若为临床样本，确认去标识化处理",
        ],
    },
    "亲和力测定（SPR / ITC / MST）": {
        "controls": [
            "阳性对照：已知结合物确认表面与流动相正常",
            "阴性对照：无结合物或参比通道，扣除非特异结合",
            "空白通道：仅缓冲液，评估基线漂移",
        ],
        "statistics": [
            "主要读出：结合常数 kd 与结合分数",
            "次要读出：动力学常数（结合/解离速率）",
            "计划检验：独立重复的 kd 报告几何均值与区间",
        ],
        "sample_size_basis": [
            "样本量由 kd 的预期变异的效应量与检验效能决定",
            "独立实验日或独立蛋白批次作为重复单位",
            "平台不代填具体 n",
        ],
        "reagents": [
            "配体与受体蛋白",
            "固定化试剂或结合基质",
            "SPR 芯片或滴定仪",
        ],
        "ethics": [
            "蛋白来源与批次须留档",
            "确认化合物与蛋白的生物安全等级",
        ],
    },
    "研究者人工阅读与甄别（题录 → 全文）": {
        "controls": [
            "双人或双人独立筛选，用于记录纳入/排除分歧",
            "对照检索式复核：由第二人重跑检索式核对命中数",
        ],
        "statistics": [
            "主要读出：纳入文献数与排除理由分布",
            "次要读出：检索式命中率与漏检风险自评",
            "计划检验：无统计假设；报告计数与一致性",
        ],
        "sample_size_basis": [
            "样本量为检索命中总数，不做抽样",
            "全量筛选，不按比例抽样",
        ],
        "reagents": [
            "文献管理工具",
            "纳入排除标准表",
        ],
        "ethics": [
            "遵守数据源的访问与引用条款",
            "全文获取须符合出版方许可",
        ],
    },
}


#: Fallback for a category with no template. The platform still refuses to
#: hand over an assay without controls, a statistical plan and a
#: sample-size basis; these say who must supply them.
GENERIC = {
    "controls": ["阳性对照与阴性对照由研究者按测定类别确定并记录"],
    "statistics": ["主要与次要读出由研究者确定，报告效应量与区间"],
    "sample_size_basis": [
        "样本量由预期效应量与检验效能决定",
        "效能分析先行，平台不代填具体 n",
    ],
}


def design_for(category, extra=None):
    """The design elements for one assay category.

    `extra` overrides individual elements for a route that knows something
    more specific than the shared template.
    """
    template = DESIGN.get(category) or GENERIC
    design = {k: list(v) for k, v in template.items()}
    if extra:
        for key, value in extra.items():
            design[key] = list(value) if isinstance(value, (list, tuple)) else [value]
    return design
