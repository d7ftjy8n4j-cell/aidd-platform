"""The MD route: a short, reproducible simulation with its limits on record.

This route exists because the research mainline has a molecular-dynamics step
and the platform previously had none. What it produces is deliberately
narrow, and the report says so:

* one short trajectory over one complex (or, when the ligand cannot be
  parameterised, over the apo protein — stated, not hidden);
* the observable quantities: backbone RMSD, radius of gyration, an explicit
  upper bound on the solvent-accessible surface area, and the potential
  energy;
* every parameter, the OpenMM version, the compute platform, the RDKit
  version used for the ligand conversion, the seed and the input digests;
* the trajectory itself, in the archive, with its digest.

What the route refuses to say:

* that the complex is stable. A short run does not establish that;
* that the numbers are a binding free energy. They are not;
* that a ligand was simulated when it was not;
* that a sum of isolated sphere areas is a solvent-accessible surface.

The third point is the important one. Amber14 has no small-molecule template
and OpenMM's force field cannot read GAFF output, so the route records
`ligand_included: false` and says the trajectory describes the apo protein.
Silently simulating the protein alone and calling it a complex would be the
worst outcome this platform could produce.
"""

import tempfile

from v3 import handoff as ho
from v3 import md
from v3 import replay_compare as rc

#: The reproducibility class this route declares for offline replay.
#:
#: The run is seeded and every input is pinned, but OpenMM's built-in
#: hydrogen-placement minimisation is not bit-reproducible on the build this
#: platform targets: a re-run moves coordinates by about 3e-4 Å, which is
#: enough to change how many waters are culled near the van der Waals
#: threshold. The archive therefore compares the numeric observables within a
#: declared tolerance, reports the observed deviation verbatim, and does not
#: pretend that a second run reproduces the same trajectory.
RECOMPUTE = {
    "class": rc.ENVIRONMENT_DEPENDENT,
    #: Short trajectories are dominated by the minimisation path, not by
    #: sampling: measured re-run deviations on this build were about 5 % in
    #: backbone RMSD, 0.5 % in potential energy and 0.1 % in particle count at
    #: a 10 ps run. The bound is set loose enough to tolerate that path noise
    #: while still catching what it is there to catch — a wrong force field, a
    #: wrong solvent count, or a route that stopped recording an observable.
    #: The deviation actually measured is always written to the result, so the
    #: reader sees the number and not only the tolerance.
    "rel_tol": 2.5e-1,
    "abs_tol": 1e-9,
    "exclude_members": [
        "summary.json",
        "report.md",
        "handoff.json",
        "trajectory.dcd",
        # The per-frame and per-residue series are descriptive: their values sit
        # on top of the same setup noise, and for a small fluctuation the
        # relative deviation can exceed any useful tolerance (measured 31 % in
        # RMSF at a 10 ps run). The terminal observables table remains the
        # compared claim.
        "tables/frames.csv",
        "tables/rmsf.csv",
    ],
    "reason": (
        "OpenMM 加氢内置最小化不逐位复现（同参数复跑坐标差异约 3e-4 Å，"
        "可能改变溶剂剔除数量）；本路线只对观测量表做容差比较并逐次上报实测偏差，"
        "不声称能复现同一条轨迹"
    ),
}


def analyze(state, options, progress, encoded, captures=None):
    """Run the simulation over the project's receptor and ligand."""
    sources = state.setdefault("sources", {})
    if "receptor.pdb" not in sources:
        raise ValueError("分子动力学路线需要上传 receptor.pdb")
    if "ligand.sdf" not in sources:
        raise ValueError("分子动力学路线需要上传 ligand.sdf")

    receptor = sources["receptor.pdb"][0]
    ligand = sources["ligand.sdf"][0]
    options = options or {}
    params = md.parameters(
        ps=options.get("ps", md.DEFAULT_PS),
        seed=options.get("seed", 2026),
    )

    progress(f"用 OpenMM 跑 {params['ps']} ps 的分子动力学（单复合物，PME，短时长）")
    with tempfile.TemporaryDirectory(prefix="ycg-md-run-") as workdir:
        result = md.run(
            receptor,
            ligand,
            ps=params["ps"],
            seed=params["seed"],
            report_frames=md.DEFAULT_REPORT_FRAMES,
            trajectory_dir=workdir,
        )
        from pathlib import Path

        trajectory = Path(workdir, "trajectory.dcd").read_bytes()

    summary = {
        "route": "md",
        "openmm_version": result["openmm_version"],
        "rdkit_version": result["rdkit_version"],
        "platform": result["platform"],
        "n_particles": result["n_particles"],
        "n_residues": result["n_residues"],
        "parameters": result["parameters"],
        # The composition belongs to the record, not to the reproducible table:
        # a re-run can differ by a few waters because the hydrogen-placement
        # minimisation is not bit-reproducible, and an integer count compared
        # under a tolerance would hide that. It is kept here, in full.
        "system": {
            "n_particles": result["n_particles"],
            "n_residues": result["n_residues"],
            "composition_is_environment_dependent": True,
        },
        "steps": result["steps"],
        "n_frames": len(result.get("frames") or []),
        "rmsf_residues": len(result.get("rmsf") or []),
        "frame_interval": result["frame_interval"],
        "energy_kj_per_mol": result["energy_kj_per_mol"],
        "backbone_rmsd_nm": result["backbone_rmsd_nm"],
        "radius_of_gyration_nm": result["radius_of_gyration_nm"],
        "sasa_upper_bound_nm2": result["sasa_upper_bound_nm2"],
        "ligand_included": result["ligand_included"],
        "ligand_note": result["ligand_note"],
        "stripped_unknown_residues": result["stripped_unknown_residues"],
        "input_sha256": result["input_sha256"],
        "trajectory": result["trajectory"],
        "evidence_level": "structure",
        "reproducibility": {
            "class": RECOMPUTE["class"],
            "compared_member": "tables/observables.csv",
            "relative_tolerance": RECOMPUTE["rel_tol"],
            "note": RECOMPUTE["reason"],
        },
        "limitations": result["limitations"],
    }

    outputs = {
        "summary.json": encoded(summary),
        "tables/observables.csv": _csv(result),
        "tables/frames.csv": _frames_csv(result),
        "tables/rmsf.csv": _rmsf_csv(result),
        "report.md": _report(summary).encode("utf-8"),
        "trajectory.dcd": trajectory,
    }
    outputs["handoff.json"] = encoded(_handoff(outputs, summary))
    if captures is not None:
        from v3 import figures_md

        captures.update(figures_md.render_md(outputs))
    return outputs


def _csv(result):
    """The observables table, written by the csv module.

    An earlier version joined the fields with commas by hand and put a comma
    inside the unit of the surface-area row, which produced a table no CSV
    reader — including the platform's own replay comparison — could parse.
    """
    import csv
    import io

    rows = [
        ("quantity", "value", "unit"),
        ("potential_energy", f"{result['energy_kj_per_mol']:.6f}", "kJ/mol"),
        ("backbone_rmsd", f"{result['backbone_rmsd_nm']:.6f}", "nm"),
        ("radius_of_gyration", f"{result['radius_of_gyration_nm']:.6f}", "nm"),
        (
            "surface_area_upper_bound",
            f"{result['sasa_upper_bound_nm2']:.3f}",
            "nm^2",
        ),
        ("steps", str(result["steps"]), "count"),
        ("ligand_included", str(result["ligand_included"]), "bool"),
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _frames_csv(result):
    """The per-frame observables, written by the csv module."""
    import csv
    import io

    columns = [
        "time_ps",
        "backbone_rmsd_nm",
        "radius_of_gyration_nm",
        "potential_energy_kj_per_mol",
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator=chr(10))
    writer.writerow(columns)
    for frame in result.get("frames") or []:
        writer.writerow([frame.get(column, "") for column in columns])
    return buffer.getvalue().encode("utf-8")


def _rmsf_csv(result):
    """Per-residue fluctuation; empty (header only) when there is only one frame."""
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator=chr(10))
    writer.writerow(["residue", "rmsf_nm"])
    for row in result.get("rmsf") or []:
        writer.writerow([row["residue"], row["rmsf_nm"]])
    return buffer.getvalue().encode("utf-8")


def _report(summary):
    params = summary["parameters"]
    lines = [
        "# 分子动力学 · 待作者审核",
        "",
        f"引擎 OpenMM {summary['openmm_version']}（平台 {summary['platform']}），"
        f"配体转换 RDKit {summary['rdkit_version']}；"
        f"体系 {summary['n_particles']} 粒子、{summary['n_residues']} 残基；"
        f"{params['ps']} ps、步长 {params['timestep_fs']} fs、{params['temperature']} K、"
        f"种子 {params['seed']}、非键处理 {params['nonbonded_method']}、"
        f"约束 {params['constraints']}、共 {summary['steps']} 步。",
        f"势能 {summary['energy_kj_per_mol']:.1f} kJ/mol；"
        f"骨架 RMSD {summary['backbone_rmsd_nm']:.4f} nm；"
        f"回转半径 {summary['radius_of_gyration_nm']:.4f} nm；"
        f"表面可及面积上界 {summary['sasa_upper_bound_nm2']:.1f} nm²"
        "（孤立球加和，非 Shrake-Rupley 计算，未扣除埋藏部分）。",
        "",
        "**配体状态**：" + summary["ligand_note"],
        "",
        "**轨迹**：`trajectory.dcd`，SHA-256 "
        f"`{summary['trajectory']['sha256']}`，{summary['trajectory']['bytes']} 字节。",
        "",
        f"**复现类别**：{summary['reproducibility']['class']}。"
        f"{summary['reproducibility']['note']}。"
        "离线复算只对观测量表做容差比较，偏差照实上报。",
        "",
        "**限制**：" + "；".join(summary["limitations"]) + "。",
        "",
        "这些数值描述本次运行这一次。RMSD 小不代表复合物稳定；本平台不由此给出"
        "结合自由能，也不把短时轨迹当作稳定性证据。",
    ]
    return "\n".join(lines)


def _handoff(outputs, summary):
    ps = summary["parameters"]["ps"]
    rmsd = summary["backbone_rmsd_nm"]
    return ho.build(
        "md",
        {k: v for k, v in outputs.items() if k.endswith((".json", ".csv"))},
        [
            ho.proposition(
                "H1",
                (
                    f"本次 {ps} ps 轨迹中，蛋白骨架保持稳定（RMSD {rmsd:.4f} nm）"
                    if summary["ligand_included"]
                    else (
                        f"本次 {ps} ps 轨迹描述的是游离蛋白，"
                        f"骨架 RMSD {rmsd:.4f} nm；"
                        "该结果不构成任何关于结合态的证据"
                    )
                ),
                "若更长或独立的轨迹显示骨架显著漂移或解折叠，则本命题被否定。",
                "tables/observables.csv",
                levels=["structure"],
            ),
            ho.proposition(
                "H2",
                (
                    "结合态轨迹中的口袋残基与配体保持稳定接触"
                    if summary["ligand_included"]
                    else "本次运行未含配体，无法检验口袋与配体的接触"
                ),
                "若接触距离在轨迹中持续增大或接触数下降，则本命题被否定。",
                "tables/observables.csv",
                levels=["structure"],
            ),
        ],
        [
            ho.assay_with_design(
                "亲和力测定（SPR / ITC / MST）",
                "检验 H1/H2：计算轨迹所述的结合模式是否与实测亲和力一致",
                "平衡解离常数与拟合模型",
            ),
        ],
        [
            "核对受体结构来源、版本与是否含水/辅因子",
            "核对配体立体化学与参数化方法（当前 Amber14 不支持小分子）",
            "确认本次时长与重复次数不足以判断稳定性",
            "若要讨论结合自由能，须另做充分采样的自由能计算",
        ],
        (
            "本次为单复合物、单轨迹、短时长模拟；短时模拟不证明复合物稳定，"
            "也不给出结合自由能。"
        ),
        does_not_establish=[
            "平台未执行任何湿实验测量",
            "短时轨迹不证明复合物稳定",
            "本次数值不是结合自由能",
            "表面可及面积上界不是 Shrake-Rupley SASA",
        ],
        context={
            "openmm_version": summary["openmm_version"],
            "platform": summary["platform"],
            "n_particles": summary["n_particles"],
            "ligand_included": summary["ligand_included"],
            "backbone_rmsd_nm": rmsd,
        },
    )


def load_uploads(project_id):
    """Load the uploaded receptor and ligand for the MD route.

    Both files are stored content-addressed, so the archive pins the exact
    bytes that were simulated.
    """
    from v3 import store

    sources = {}
    for name, kind in (("receptor.pdb", "md-receptor"), ("ligand.sdf", "md-ligand")):
        raw, meta, sha = store.upload(project_id, kind)
        sources[name] = (
            raw,
            {
                "url": f"upload:{meta.get('source', 'unknown')}",
                "method": "upload",
                "params": {},
                "retrieved_utc": meta.get("created"),
                "sha256": sha,
            },
        )
    return sources
