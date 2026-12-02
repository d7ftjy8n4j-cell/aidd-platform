from pathlib import Path


def patch_text(path, old, new):
    p = Path(path)
    raw = p.read_bytes()
    o = old.replace("\n", "\r\n").encode("utf-8")
    n = new.replace("\n", "\r\n").encode("utf-8")
    assert raw.count(o) == 1, f"{path}: count={raw.count(o)}"
    p.write_bytes(raw.replace(o, n, 1))
    print("patched", path)


patch_text(
    "v3/api.py",
    '    ranking: Literal["score", "scaffold"] | None = None\n',
    '    ranking: Literal["score", "scaffold"] | None = None\n'
    '    search_term: str | None = Field(default=None, min_length=2, max_length=500)\n'
    '    page_size: int | None = Field(default=None, strict=True, ge=1, le=50)\n',
)

patch_text(
    "v3/store.py",
    '        elif plan["route"] == "screen":\n',
    '        elif plan["route"] == "literature":\n'
    '            allowed = {"search_term", "page_size"}\n'
    '            if set(options) - allowed:\n'
    '                raise ValueError("文献路线只接受 search_term、page_size")\n'
    '            if "page_size" in options and not 1 <= options["page_size"] <= 50:\n'
    '                raise ValueError("page_size 必须是 1-50 的整数")\n'
    '            if "search_term" in options:\n'
    '                term = options["search_term"].strip()\n'
    '                if not 2 <= len(term) <= 500:\n'
    '                    raise ValueError("search_term 长度须在 2-500 字符之间")\n'
    '        elif plan["route"] == "screen":\n',
)
