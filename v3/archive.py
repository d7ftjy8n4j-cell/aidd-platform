"""Content-addressed local evidence and bounded, offline, byte-exact replay."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from v3.science import digest, encoded, run, versions

FORMAT = "ycg-research/1"


def write(
    path: Path, record: dict, sources: dict, outputs: dict, captures: dict | None = None
) -> None:
    payload = {**(captures or {}), **outputs, "review.json": encoded(record)}
    payload.update({"sources/" + name: raw for name, (raw, _) in sources.items()})
    payload["source-index.json"] = encoded(
        {name: meta for name, (_, meta) in sources.items()}
    )
    manifest = {
        "schema": FORMAT,
        "versions": versions(),
        "files": {n: digest(b) for n, b in payload.items()},
        "outputs": sorted(outputs),
        "replay": "python -m v3.archive <zip>",
    }
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        z.writestr("manifest.json", encoded(manifest))
        for name, raw in sorted(payload.items()):
            z.writestr(name, raw)


def verify(path: Path) -> dict:
    with ZipFile(path) as z:
        infos = z.infolist()
        names = set(z.namelist())
        if (
            len(infos) > 50
            or len(names) != len(infos)
            or sum(i.file_size for i in infos) > 100_000_000
            or any(i.file_size > 35_000_000 for i in infos)
        ):
            raise ValueError("实验包超出允许容量或包含重复成员")
        manifest = json.loads(z.read("manifest.json"))
        if manifest["schema"] != FORMAT or set(manifest["files"]) != names - {
            "manifest.json"
        }:
            raise ValueError("实验包成员不符")
        for name, h in manifest["files"].items():
            if digest(z.read(name)) != h:
                raise ValueError(f"文件摘要不符 {name}")
        record = json.loads(z.read("review.json"))
        index = json.loads(z.read("source-index.json"))
        sources = {}
        for name, meta in index.items():
            raw = z.read("sources/" + name)
            if digest(raw) != meta["sha256"]:
                raise ValueError("原始来源摘要不符")
            sources[name] = (raw, meta)
        outputs = run(
            record["approved_plan"]["route"],
            sources,
            offline=True,
            options=record.get("options"),
            progress=lambda _: None,
        )
        if set(outputs) != set(manifest["outputs"]) or any(
            z.read(n) != raw for n, raw in outputs.items()
        ):
            raise ValueError("离线复算结果与实验包不一致")
        return {
            "project": record["project_id"],
            "task": record["task_id"],
            "matched_outputs": sorted(outputs),
            "sources": len(sources),
            "same_environment": manifest["versions"] == versions(),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(verify(parser.parse_args().archive), ensure_ascii=False, indent=2))
