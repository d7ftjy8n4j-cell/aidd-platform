"""Content-addressed local evidence and bounded, offline, byte-exact replay."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from v3 import replay_compare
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
        # A missing or malformed member is caller error, not a server fault:
        # surface it as ValueError so an API layer can map it to 4xx instead of
        # letting KeyError/JSONDecodeError become an unhandled 500.
        # Order matters: integrity of the declared members is checked before
        # completeness, so a tampered archive reports tampering rather than a
        # missing sidecar.

        def member_json(name):
            try:
                return json.loads(z.read(name))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{name} 不是有效 JSON: {exc}") from exc

        if "manifest.json" not in names:
            raise ValueError("实验包缺少必需成员 manifest.json")
        manifest = member_json("manifest.json")
        declared_files = manifest.get("files", {})
        if manifest.get("schema") != FORMAT or set(declared_files) != names - {
            "manifest.json"
        }:
            raise ValueError("实验包成员不符")
        for name, h in declared_files.items():
            if digest(z.read(name)) != h:
                raise ValueError(f"文件摘要不符 {name}")
        for required in ("review.json", "source-index.json"):
            if required not in names:
                raise ValueError(f"实验包缺少必需成员 {required}")
        record = member_json("review.json")
        index = member_json("source-index.json")
        sources = {}
        for name, meta in index.items():
            if "sources/" + name not in names:
                raise ValueError(f"实验包缺少原始来源 {name}")
            raw = z.read("sources/" + name)
            if digest(raw) != meta.get("sha256"):
                raise ValueError("原始来源摘要不符")
            sources[name] = (raw, meta)
        outputs = run(
            record["approved_plan"]["route"],
            sources,
            offline=True,
            options=record.get("options"),
            progress=lambda _: None,
        )
        # Replay must reproduce every member the archive declares. A member the
        # current code emits but the archive never declared is a version
        # difference, not a corruption: report it instead of failing, otherwise
        # every archive silently expires whenever a route starts emitting a new
        # artifact (e.g. handoff.json). A *missing* declared member still fails.
        declared = set(manifest["outputs"])
        produced = set(outputs)
        absent = declared - produced
        if absent:
            raise ValueError(f"离线复算缺少归档声明的成员: {sorted(absent)}")
        added = sorted(produced - declared)
        comparisons = {
            name: replay_compare.compare(name, z.read(name), outputs[name])
            for name in sorted(declared)
        }
        failed = {
            name: c.as_dict()
            for name, c in comparisons.items()
            if not c.ok
        }
        if failed:
            raise ValueError(
                "离线复算结果与实验包不一致: "
                + json.dumps(failed, ensure_ascii=False)
            )
        byte_identical = [n for n, c in comparisons.items() if c.verdict == replay_compare.BYTE_IDENTICAL]
        numeric_only = {
            n: round(c.max_relative_deviation, 18)
            for n, c in comparisons.items()
            if c.verdict == replay_compare.NUMERIC_EQUIVALENT
        }
        verdict = (
            replay_compare.BYTE_IDENTICAL if not numeric_only else replay_compare.NUMERIC_EQUIVALENT
        )
        return {
            "project": record["project_id"],
            "task": record["task_id"],
            "matched_outputs": sorted(declared),
            "added_members_not_in_archive": added,
            "sources": len(sources),
            "verdict": verdict,
            "byte_identical": byte_identical,
            "numeric_only": numeric_only,
            "max_relative_deviation": max(numeric_only.values(), default=0.0),
            "same_environment": manifest["versions"] == versions(),
            "recorded_python": manifest["versions"].get("python"),
            "replay_python": versions().get("python"),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(verify(parser.parse_args().archive), ensure_ascii=False, indent=2))
