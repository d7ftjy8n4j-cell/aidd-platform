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
    # Word and Excel are views of the same numbers, like the figures: they are
    # assembled here from the archived outputs, kept as captures so replay does
    # not depend on a document renderer, and they report a missing library
    # instead of quietly producing nothing.
    from v3 import exports, handoff, knime

    views = dict(captures or {})
    # KNIME needs the column types; inferring them from the archived values is a
    # view of the same bytes, so it rides along as a capture rather than a result.
    views.update(knime.attach(outputs))
    try:
        views.update(exports.attach(outputs, record.get("approved_plan", {})))
    except Exception as exc:  # an export must never fail a study
        views["export-unavailable.txt"] = (
            "导出未生成：" + type(exc).__name__ + ": " + str(exc) + '\n'
        ).encode("utf-8")
    payload = {**views, **outputs, "review.json": encoded(record)}
    payload.update({"sources/" + name: raw for name, (raw, _) in sources.items()})
    payload["source-index.json"] = encoded(
        {name: meta for name, (_, meta) in sources.items()}
    )
    manifest = {
        "schema": FORMAT,
        "versions": versions(),
        # Which renderer wrote the Markdown members. Replay applies the version
        # recorded here instead of assuming the current one, so an archive stays
        # reproducible when the report format evolves.
        "render": {"report": handoff.REPORT_RENDER},
        "files": {n: digest(b) for n, b in payload.items()},
        "outputs": sorted(outputs),
        "replay": "python -m v3.archive <zip>",
    }
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        z.writestr("manifest.json", encoded(manifest))
        for name, raw in sorted(payload.items()):
            z.writestr(name, raw)


def _renderer_plan(manifest: dict, declared: set) -> dict:
    """Which members must be compared under an older renderer.

    Returns {member: archived_render_version} for members whose archived
    renderer differs from the one this code implements. A manifest without the
    field predates renderer versioning, so it was written by renderer "1".
    """
    from v3 import handoff

    recorded = str((manifest.get("render") or {}).get("report", "1"))
    if recorded == handoff.REPORT_RENDER or "report.md" not in declared:
        return {}
    return {"report.md": recorded}


def _compare_member(name, archived, recomputed, *, rel_tol, abs_tol, archive_render):
    """Compare one member, applying the archive's renderer when it differs.

    An older renderer is reproduced on *both* sides before the strict
    comparison runs, so a tampered report still diverges: only the paragraph the
    newer renderer adds is removed, never the route's own text.
    """
    from v3 import handoff

    if archive_render and name.endswith(".md"):
        left = handoff.strip_level_line(archived)
        right = handoff.strip_level_line(recomputed)
        if left == right:
            return replay_compare.Comparison(
                replay_compare.RENDERER_EQUIVALENT,
                f"按归档渲染器 {archive_render} 复现（当前为 {handoff.REPORT_RENDER}）",
            )
        return replay_compare.compare(name, left, right, rel_tol=rel_tol, abs_tol=abs_tol)
    return replay_compare.compare(
        name, archived, recomputed, rel_tol=rel_tol, abs_tol=abs_tol
    )


def recompute_policy(route: str) -> dict:
    """The reproducibility class a route declares for offline replay.

    A route that cannot be bit-reproduced says so here instead of failing the
    replay with a divergence it cannot avoid, and names the one member whose
    numbers can legitimately be compared.
    """
    if route == "md":
        from v3.md_route import RECOMPUTE

        return RECOMPUTE
    if route == "redock":
        # The preparation step protonates the receptor with Open Babel, and its
        # added hydrogens land in slightly different places between runs: two
        # preparations of the same 5AUW input differed in 1166 diff lines, all
        # of them hydrogen coordinates. The search itself is stable — the ligand
        # preparation, the poses and the scores were byte-identical — so the
        # preparation file is excluded from the byte comparison and the results
        # are not demoted to "environment-dependent".
        return {
            "class": replay_compare.BYTE_IDENTICAL,
            "rel_tol": replay_compare.DEFAULT_REL_TOL,
            "abs_tol": replay_compare.DEFAULT_ABS_TOL,
            "exclude_members": ["docking/receptor.pdbqt"],
            "reason": (
                "Open Babel 质子化加氢的坐标不逐位复现（同输入两次制备的 SHA-256 不同，"
                "差异全在氢原子坐标）；配体制备、姿势与分数逐位一致，"
                "因此仅该受体制备文件不参与逐位比较"
            ),
        }
    return {
        "class": replay_compare.BYTE_IDENTICAL,
        "rel_tol": replay_compare.DEFAULT_REL_TOL,
        "abs_tol": replay_compare.DEFAULT_ABS_TOL,
        "exclude_members": [],
        "reason": "",
    }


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
        policy = recompute_policy(record["approved_plan"]["route"])
        excluded = set(policy.get("exclude_members") or ())
        renderer = _renderer_plan(manifest, declared)
        comparisons = {
            name: _compare_member(
                name,
                z.read(name),
                outputs[name],
                rel_tol=policy["rel_tol"],
                abs_tol=policy["abs_tol"],
                archive_render=renderer.get(name),
            )
            for name in sorted(declared)
            if name not in excluded
        }
        not_recompared = {
            name: policy.get("reason") or "路线声明的复现类别不要求逐位复算"
            for name in sorted(declared)
            if name in excluded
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
        # Members that only matched once the archive's own renderer was applied.
        # Reported separately so a format change is never read as byte equality.
        rendered_only = {
            n: c.reason
            for n, c in comparisons.items()
            if c.verdict == replay_compare.RENDERER_EQUIVALENT
        }
        if rendered_only:
            verdict = replay_compare.RENDERER_EQUIVALENT
        elif numeric_only:
            verdict = replay_compare.NUMERIC_EQUIVALENT
        else:
            verdict = replay_compare.BYTE_IDENTICAL
        if policy["class"] != replay_compare.BYTE_IDENTICAL:
            # The route declared a weaker class up front; the deviation is
            # still reported below, so nothing is hidden by the label.
            verdict = policy["class"]
        return {
            "project": record["project_id"],
            "task": record["task_id"],
            "matched_outputs": sorted(declared),
            "added_members_not_in_archive": added,
            "sources": len(sources),
            "verdict": verdict,
            "byte_identical": byte_identical,
            "numeric_only": numeric_only,
            "renderer_applied": rendered_only,
            "max_relative_deviation": max(numeric_only.values(), default=0.0),
            "recompute_class": policy["class"],
            "recompute_reason": policy.get("reason", ""),
            "not_recompared": not_recompared,
            "same_environment": manifest["versions"] == versions(),
            "recorded_python": manifest["versions"].get("python"),
            "replay_python": versions().get("python"),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(verify(parser.parse_args().archive), ensure_ascii=False, indent=2))
