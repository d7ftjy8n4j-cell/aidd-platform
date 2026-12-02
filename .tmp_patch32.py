from pathlib import Path


def patch_bytes(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    o = old.replace("\n", "\r\n").encode("utf-8")
    n = new.replace("\n", "\r\n").encode("utf-8")
    if raw.count(o) == 0:
        o = old.encode("utf-8")
        n = new.encode("utf-8")
    assert raw.count(o) == 1, f"{path}: count={raw.count(o)}"
    p.write_bytes(raw.replace(o, n, 1))
    print("patched", path)


# science.ROUTES gains the omics route.
patch_bytes(
    "v3/science.py",
    '    "literature": [\r\n'
    '        "按问题检索 Europe PMC 题录",\r\n'
    '        "逐条核对 PMID / DOI 是否来自本次响应",\r\n'
    '        "按声明类型与证据等级标注引用",\r\n'
    '    ],\r\n',
    '    "literature": [\r\n'
    '        "按问题检索 Europe PMC 题录",\r\n'
    '        "逐条核对 PMID / DOI 是否来自本次响应",\r\n'
    '        "按声明类型与证据等级标注引用",\r\n'
    '    ],\r\n'
    '    "omics": [\r\n'
    '        "读取表达矩阵与样本分组并做质量检查",\r\n'
    '        "按数据类型选择归一化与检验方法",\r\n'
    '        "主成分分析、差异表达与靶点交叉",\r\n'
    '    ],\r\n',
)

# science.run dispatches it.
patch_bytes(
    "v3/science.py",
    '    if route == "literature":\r\n'
    '        from v3.literature import analyze\r\n'
    '\r\n'
    '        return analyze(state, options, progress, encoded)\r\n',
    '    if route == "literature":\r\n'
    '        from v3.literature import analyze\r\n'
    '\r\n'
    '        return analyze(state, options, progress, encoded)\r\n'
    '    if route == "omics":\r\n'
    '        from v3.omics_route import analyze\r\n'
    '\r\n'
    '        return analyze(state, options, progress, encoded, captures)\r\n',
)

# planner.Plan accepts the route.
patch_bytes(
    "v3/planner.py",
    b'        "network", "redock", "literature", "unsupported",\n',
    b'        "network", "redock", "literature", "omics", "unsupported",\n',
)

# handoff.ROUTES accepts the route.
patch_bytes(
    "v3/handoff.py",
    b'        "redock", "screen", "literature",\r\n',
    b'        "redock", "screen", "literature", "omics",\r\n',
)
