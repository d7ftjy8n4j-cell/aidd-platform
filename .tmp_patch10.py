from pathlib import Path


def patch_bytes(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    assert raw.count(old) == 1, f"{path}: count={raw.count(old)}"
    p.write_bytes(raw.replace(old, new, 1))
    print("patched", path)


# science.run dispatches the literature route. It needs the fetcher, the
# question and the options, so it sits with the other routes that call a
# helper module.
LITERATURE_DISPATCH = (
    b'    if route == "network":\n'
    b'        from v3.network import analyze\n'
    b'\n'
    b'        return analyze(state, options, progress, encoded, captures)\n'
)

LITERATURE_NEW = (
    b'    if route == "literature":\n'
    b'        from v3.literature import analyze\n'
    b'\n'
    b'        state["case"]["question"] = state.get("question") or ""\n'
    b'        return analyze(state, options, progress, encoded)\n'
    b'    if route == "network":\n'
    b'        from v3.network import analyze\n'
    b'\n'
    b'        return analyze(state, options, progress, encoded, captures)\n'
)

patch_bytes("v3/science.py", LITERATURE_DISPATCH, LITERATURE_NEW)
