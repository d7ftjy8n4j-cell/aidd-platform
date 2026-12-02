from pathlib import Path

p = Path("v3/science.py")
raw = p.read_bytes()

OLD_SIG = (
    b'    options: dict | None = None,\r\n'
    b'    captures: dict | None = None,\r\n'
    b') -> dict[str, bytes]:\r\n'
)
NEW_SIG = (
    b'    options: dict | None = None,\r\n'
    b'    captures: dict | None = None,\r\n'
    b'    question: str = "",\r\n'
    b') -> dict[str, bytes]:\r\n'
)
assert raw.count(OLD_SIG) == 1, raw.count(OLD_SIG)
raw = raw.replace(OLD_SIG, NEW_SIG, 1)

OLD_STATE = (
    b'    state = {\r\n'
    b'        "case": CASE.copy(),\r\n'
    b'        "sources": sources,\r\n'
    b'        "offline": offline,\r\n'
    b'        "fetcher": fetch_source,\r\n'
    b'    }\r\n'
)
NEW_STATE = (
    b'    state = {\r\n'
    b'        "case": CASE.copy(),\r\n'
    b'        "sources": sources,\r\n'
    b'        "offline": offline,\r\n'
    b'        "fetcher": fetch_source,\r\n'
    b'        "question": question,\r\n'
    b'    }\r\n'
)
assert raw.count(OLD_STATE) == 1, raw.count(OLD_STATE)
raw = raw.replace(OLD_STATE, NEW_STATE, 1)

OLD_CALL = (
    b'        state["case"]["question"] = state.get("question") or ""\r\n'
    b'        return analyze(state, options, progress, encoded)\r\n'
)
NEW_CALL = b'        return analyze(state, options, progress, encoded)\r\n'
assert raw.count(OLD_CALL) == 1, raw.count(OLD_CALL)
raw = raw.replace(OLD_CALL, NEW_CALL, 1)

p.write_bytes(raw)
print("patched science.py")

# The worker must pass the research question so the literature route can use it.
w = Path("v3/worker.py")
wraw = w.read_bytes()
OLD_WORKER = (
    b'            options=options,\r\n'
    b'            captures=captures,\r\n'
    b'        )\r\n'
)
NEW_WORKER = (
    b'            options=options,\r\n'
    b'            captures=captures,\r\n'
    b'            question=record["question"],\r\n'
    b'        )\r\n'
)
assert wraw.count(OLD_WORKER) == 1, wraw.count(OLD_WORKER)
w.write_bytes(wraw.replace(OLD_WORKER, NEW_WORKER, 1))
print("patched worker.py")
