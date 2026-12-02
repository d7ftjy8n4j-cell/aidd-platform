from pathlib import Path


def patch_bytes(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    assert raw.count(old) == 1, f"{path}: count={raw.count(old)}"
    p.write_bytes(raw.replace(old, new, 1))
    print("patched", path)


# 1) api.Options accepts the literature route's own options.
patch_bytes(
    "v3/api.py",
    b'    ranking: Literal["score", "scaffold"] | None = None\n',
    b'    ranking: Literal["score", "scaffold"] | None = None\n'
    b'    search_term: str | None = Field(default=None, min_length=2, max_length=500)\n'
    b'    page_size: int | None = Field(default=None, strict=True, ge=1, le=50)\n',
)

# 2) store.submit validates the literature route's options.
patch_bytes(
    "v3/store.py",
    b'        elif plan["route"] == "screen":\n',
    b'        elif plan["route"] == "literature":\n'
    b'            allowed = {"search_term", "page_size"}\n'
    b'            if set(options) - allowed:\n'
    b'                raise ValueError("文献路线只接受 search_term、page_size")\n'
    b'            if "page_size" in options and not 1 <= options["page_size"] <= 50:\n'
    b'                raise ValueError("page_size 必须是 1-50 的整数")\n'
    b'            if "search_term" in options and not 2 <= len(options["search_term"].strip()) <= 500:\n'
    b'                raise ValueError("search_term 长度须在 2-500 字符之间")\n'
    b'        elif plan["route"] == "screen":\n',
)
