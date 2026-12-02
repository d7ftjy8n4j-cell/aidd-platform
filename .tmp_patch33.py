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


patch_bytes(
    "v3/planner.py",
    b'        "network", "redock", "literature", "unsupported",\n',
    b'        "network", "redock", "literature", "omics", "unsupported",\n',
)

patch_bytes(
    "v3/handoff.py",
    b'        "redock", "screen", "literature",\r\n',
    b'        "redock", "screen", "literature", "omics",\r\n',
)
