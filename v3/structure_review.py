"""Freeze the exact downloaded bytes for explicit review before a redocking task."""

import json
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from v3 import store
from v3.science import fetch_source
from v3.redocking import FILES, preview


def prepare(project):
    store.project(project)
    sources = {name: fetch_source(url) for name, url in FILES.items()}
    info = preview(sources)
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for name, (raw, meta) in sources.items():
            z.writestr(name, raw)
        z.writestr("sources.json", json.dumps({k: v[1] for k, v in sources.items()}))
    with store.db() as c:
        c.execute(
            "INSERT OR IGNORE INTO structures VALUES(?,?,?)",
            (project, info["snapshot"], buf.getvalue()),
        )
    return info


def load(project, snapshot):
    with store.db() as c:
        row = c.execute(
            "SELECT payload FROM structures WHERE project=? AND snapshot=?",
            (project, snapshot),
        ).fetchone()
    if row is None:
        raise ValueError("当前项目缺少已审核结构快照")
    with ZipFile(BytesIO(row["payload"])) as z:
        meta = json.loads(z.read("sources.json"))
        return {k: (z.read(k), meta[k]) for k in FILES}
