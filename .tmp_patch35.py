from pathlib import Path


def patch_bytes(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    o = old.replace("\n", "\r\n").encode("utf-8")
    n = new.replace("\n", "\r\n").encode("utf-8")
    if raw.count(o) == 0:
        o, n = old.encode("utf-8"), new.encode("utf-8")
    assert raw.count(o) == 1, f"{path}: count={raw.count(o)}"
    p.write_bytes(raw.replace(o, n, 1))
    print("patched", path)


# store.submit: the omics route takes no calculation options; the uploads
# come from the project store, not from the options.
patch_bytes(
    "v3/store.py",
    '        elif plan["route"] == "literature":\n',
    '        elif plan["route"] == "omics":\n'
    '            if options:\n'
    '                raise ValueError("组学路线不接受附加计算参数；表达矩阵由上传入口提供")\n'
    '        elif plan["route"] == "literature":\n',
)

# worker: load the two uploaded files for the omics route.
patch_bytes(
    "v3/worker.py",
    '        elif record["approved_plan"]["route"] == "screen" and options.get("candidates_sha"):\n',
    '        elif record["approved_plan"]["route"] == "omics":\n'
    '            from v3.omics_route import load_uploads\n'
    '\n'
    '            sources = load_uploads(record["project_id"])\n'
    '        elif record["approved_plan"]["route"] == "screen" and options.get("candidates_sha"):\n',
)
