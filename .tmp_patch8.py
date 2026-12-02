from pathlib import Path


def patch_crlf(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    o = old.replace("\n", "\r\n").encode("utf-8")
    n = new.replace("\n", "\r\n").encode("utf-8")
    assert raw.count(o) == 1, f"{path}: count={raw.count(o)}"
    p.write_bytes(raw.replace(o, n, 1))
    print("patched", path)


# 1) science.ROUTES gains the literature route.
patch_crlf(
    "v3/science.py",
    '    "target": [\n'
    '        "核实人类 EGFR 身份",\n'
    '        "核查 CHEMBL50 的 IC50 记录及 PubChem 结构标识",\n'
    '        "计算 12 项分子描述符",\n'
    '    ],\n'
    '}\n',
    '    "target": [\n'
    '        "核实人类 EGFR 身份",\n'
    '        "核查 CHEMBL50 的 IC50 记录及 PubChem 结构标识",\n'
    '        "计算 12 项分子描述符",\n'
    '    ],\n'
    '    "literature": [\n'
    '        "按问题检索 Europe PMC 题录",\n'
    '        "逐条核对 PMID / DOI 是否来自本次响应",\n'
    '        "按声明类型与证据等级标注引用",\n'
    '    ],\n'
    '}\n',
)

# 2) planner.Plan accepts the new route.
patch_crlf(
    "v3/planner.py",
    '    route: Literal[\n'
    '        "herb_disease", "target", "egfr_rf", "screen", "egfr_external",\n'
    '        "network", "redock", "unsupported",\n'
    '    ]\n',
    '    route: Literal[\n'
    '        "herb_disease", "target", "egfr_rf", "screen", "egfr_external",\n'
    '        "network", "redock", "literature", "unsupported",\n'
    '    ]\n',
)

# 3) handoff.ROUTES accepts the new route.
patch_crlf(
    "v3/handoff.py",
    'ROUTES = frozenset(\n'
    '    {"network", "target", "herb_disease", "egfr_rf", "egfr_external", "redock", "screen"}\n'
    ')\n',
    'ROUTES = frozenset(\n'
    '    {\n'
    '        "network", "target", "herb_disease", "egfr_rf", "egfr_external",\n'
    '        "redock", "screen", "literature",\n'
    '    }\n'
    ')\n',
)
