"""Audited reference redocking of quercetin in the human DAPK1 crystal frame."""

from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile
import numpy as np
from rdkit import Chem

FILES = {
    "receptor.pdb": "https://files.rcsb.org/download/5AUW.pdb",
    "ligand.sdf": "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/5280343/SDF?record_type=3d",
    "reference.sdf": "https://models.rcsb.org/v1/5auw/ligand?auth_asym_id=A&auth_seq_id=400&encoding=sdf",
    "entity.json": "https://data.rcsb.org/rest/v1/core/polymer_entity/5AUW/1",
}
KEY = "REFJWTPEDVJJIY-UHFFFAOYSA-N"

#: Per-file ceiling for the structures this route accepts. It matches the
#: docking engine limit; keeping it local means `preview` does not depend on
#: the vendored worker being importable at that moment.
MAX_STRUCTURE_BYTES = 8 * 1024 * 1024


def molecules(sources):
    result = []
    for name in ("ligand.sdf", "reference.sdf"):
        raw = sources[name][0].decode("utf-8-sig")
        if raw.count("$$$$") != 1:
            raise ValueError("需要单一构象记录")
        mol = Chem.MolFromMolBlock(raw.split("$$$$")[0])
        if (
            mol is None
            or not mol.GetConformer().Is3D()
            or Chem.MolToInchiKey(mol) != KEY
        ):
            raise ValueError("槲皮素立体结构标识或三维构象不一致")
        result.append(mol)
    return result


def preview(sources):
    for name, url in FILES.items():
        raw, meta = sources[name]
        if (
            len(raw) > MAX_STRUCTURE_BYTES
            or meta["url"] != url
            or sha256(raw).hexdigest() != meta["sha256"]
        ):
            raise ValueError("结构来源、容量或摘要不符")
    entity = json.loads(sources["entity.json"][0])
    ident = entity["rcsb_polymer_entity_container_identifiers"]
    ids = {
        (r["database_name"], r["database_accession"])
        for r in ident["reference_sequence_identifiers"]
    }
    if (
        ident["entry_id"] != "5AUW"
        or "A" not in ident["auth_asym_ids"]
        or ("UniProt", "P53355") not in ids
        or not any(
            str(i["ncbi_taxonomy_id"]) == "9606"
            for i in entity["rcsb_entity_source_organism"]
        )
    ):
        raise ValueError("受体实体、物种或链不匹配")
    lines = sources["receptor.pdb"][0].decode("ascii").splitlines()
    if not any(l.startswith("DBREF  5AUW A") and "P53355" in l for l in lines):
        raise ValueError("PDB 坐标与实体登记不一致")

    def coords(prefix, ref=False):
        return np.array(
            [
                [float(l[a : a + 8]) for a in (30, 38, 46)]
                for l in lines
                if l.startswith(prefix)
                and l[21:22] == "A"
                and l[16:17] in (" ", "A")
                and l[76:78].strip() not in ("H", "D")
                and (not ref or (l[17:20] == "QUE" and l[22:27].strip() == "400"))
            ]
        )

    _, reference = molecules(sources)
    crystal = reference.GetConformer().GetPositions()
    pdb_coords = coords("HETATM", True)
    receptor = coords("ATOM  ")
    if (
        pdb_coords.shape != crystal.shape
        or not len(receptor)
        or np.max(np.min(np.linalg.norm(crystal[:, None] - pdb_coords, axis=2), axis=1))
        > 0.01
        or np.min(np.linalg.norm(crystal[:, None] - receptor, axis=2)) > 5
    ):
        raise ValueError("共晶参考坐标与指定链口袋不一致")
    if sources["ligand.sdf"][0].splitlines()[0].strip() != b"5280343":
        raise ValueError("SDF 的 PubChem CID 不符")
    hashes = {k: sources[k][1]["sha256"] for k in sorted(FILES)}
    return {
        "snapshot": sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
        "hashes": hashes,
        "pdb": "5AUW",
        "chain": "A",
        "uniprot": "P53355",
        "gene": "DAPK1",
        "cid": 5280343,
        "reference": "QUE A 400",
        "inchikey": KEY,
        "heavy_atoms": len(crystal),
        "center": crystal.mean(axis=0).round(3).tolist(),
        "size": [20.0, 20.0, 20.0],
        "seed": 2026,
    }


def heavy_atoms(pdbqt):
    atoms = {}
    for l in pdbqt.splitlines():
        if not l.startswith(("ATOM  ", "HETATM")):
            continue
        typ = l.split()[-1]
        if typ in {"H", "HD", "HS"}:
            continue
        element = {"A": "C", "C": "C", "OA": "O", "O": "O"}.get(typ)
        serial = int(l[6:11])
        if element is None or serial in atoms:
            raise ValueError("参考物 PDBQT 原子类型或序号不符")
        atoms[serial] = (element, np.array([float(l[a : a + 8]) for a in (30, 38, 46)]))
    return atoms


def pose_rows(sources, prepared, poses):
    ligand, reference = molecules(sources)
    input_xyz = ligand.GetConformer().GetPositions()
    target_xyz = reference.GetConformer().GetPositions()
    atoms = heavy_atoms(prepared)
    # Assign serials through the original, unmoved 3D ligand before docking.
    order = {}
    for i, (atom, coord) in enumerate(zip(ligand.GetAtoms(), input_xyz)):
        hits = [
            s
            for s, (e, x) in atoms.items()
            if e == atom.GetSymbol() and np.linalg.norm(x - coord) < 0.01
        ]
        if len(hits) != 1:
            raise ValueError("配体制备后无法唯一映射重原子")
        order[i] = hits[0]
    if set(order.values()) != set(atoms) or len(atoms) != len(input_xyz):
        raise ValueError("制备前后重原子集合不同")
    matches = reference.GetSubstructMatches(
        ligand, uniquify=False, useChirality=True, maxMatches=1001
    )
    if not 0 < len(matches) <= 1000 or ligand.GetNumAtoms() != reference.GetNumAtoms():
        raise ValueError("无法建立完整同构映射")
    rows = []
    for block in poses.split("ENDMDL"):
        if not block.strip():
            continue
        from lab import vina_worker

        score = vina_worker.read_poses(block)[0][0]
        xyz = heavy_atoms(block)
        if xyz.keys() != atoms.keys() or any(
            xyz[s][0] != a[0] for s, a in atoms.items()
        ):
            raise ValueError("姿势原子映射与制备文件不一致")
        x = np.array([xyz[order[i]][1] for i in range(len(order))])
        rmsd = min(
            float(np.sqrt(np.square(x - target_xyz[list(m)]).sum(axis=1).mean()))
            for m in matches
        )
        rows.append(
            {
                "mode": len(rows) + 1,
                "vina_kcal_mol": score,
                "crystal_rmsd_A": round(rmsd, 4),
            }
        )
    if not rows:
        raise ValueError("没有可比较的姿势")
    return rows


def calculate(sources, options, progress, encoded, captures=None):
    """Reference redocking with a chosen engine and an optional PLIP check.

    `options` is the approved option mapping. A bare snapshot string is still
    accepted so an existing caller (and an older archive's replay record) keeps
    working; it selects the default engine.
    """
    from tempfile import TemporaryDirectory

    from v3 import docking

    if isinstance(options, str):
        options = {"structure_snapshot": options}
    options = dict(options or {})
    engine = options.get("engine") or "vina"
    if engine not in docking.ENGINES:
        raise ValueError(f"未支持的对接引擎：{engine!r}")
    installed = docking.available_engines()
    if engine not in installed:
        raise ValueError(
            f"服务器未安装对接引擎 {engine}（已安装：{', '.join(sorted(installed)) or '无'}）。"
            "平台不会换用其他引擎冒充该引擎的结果。"
        )

    params = preview(sources)
    if params["snapshot"] != options.get("structure_snapshot"):
        raise ValueError("对接输入与审核快照不一致")
    # Resolve Open Babel before either engine runs: on Windows the name on PATH
    # can be an Anaconda shim whose target is missing, and the resulting failure
    # ("obabel 退出码 1") says nothing about the cause.
    obabel = docking.ensure_obabel()
    progress(f"运行 Open Babel 制备与单 CPU 对接（{engine}）")
    if engine == "vina":
        from lab import vina_worker

        result = vina_worker.run(
            sources["receptor.pdb"][0], sources["ligand.sdf"][0], "pdb", "sdf", params
        )
    else:
        result = docking.dock(
            sources["receptor.pdb"][0],
            sources["ligand.sdf"][0],
            {
                "center": list(params["center"]),
                "size": list(params["size"]),
                "seed": int(params["seed"]),
            },
            engine=engine,
            receptor_format="pdb",
            ligand_format="sdf",
        )
    with ZipFile(BytesIO(result["archive"])) as z:
        out = {
            "docking/" + n: z.read(n)
            for n in ("receptor.pdbqt", "ligand.pdbqt", "poses.pdbqt")
        }
        if captures is not None:
            captures["native/run.log"] = z.read("run.log")
            captures["native/run.json"] = z.read("run.json")
    progress("在受体坐标系比较共晶配体与对接姿势")
    rows = pose_rows(
        sources,
        out["docking/ligand.pdbqt"].decode(),
        out["docking/poses.pdbqt"].decode(),
    )
    summary = {
        **params,
        "route": "redock",
        "poses": rows,
        "engine": engine,
        "engine_version": (
            result["info"]["vina_version"]
            if engine == "vina"
            else result["record"].get("engine_version", "")
        ),
        "engines_installed": sorted(installed),
        "vina": (
            result["info"]["vina_version"] if engine == "vina" else None
        ),
        "openbabel": (
            result["info"]["openbabel_version"] if engine == "vina" else None
        ),
        "obabel_binary": obabel,
        "exhaustiveness": 8,
        "cpu": 1,
        "rmsd_method": "same receptor frame; heavy atoms; minimum over full graph isomorphisms; no superposition",
    }
    # PLIP is offered as a control: the co-crystal ligand's own interactions are
    # the reference a docked pose is judged against. When PLIP is absent the
    # result says so and names the fallback rather than inventing a contact map.
    if options.get("plip"):
        progress("用 PLIP 分析共晶配体与受体的相互作用（对照）")
        reference_mol = molecules(sources)[1]
        ligand_pdb = Chem.MolToPDBBlock(reference_mol).encode()
        with TemporaryDirectory(prefix="ycg-plip-") as folder:
            summary["interactions"] = docking.plip_interactions(
                sources["receptor.pdb"][0], ligand_pdb, folder
            )
        block = summary["interactions"]
        if block["available"]:
            _archive_plip(block, out, captures)
    out["summary.json"] = encoded(summary)
    engine_note = "、".join(sorted(installed)) or "无"
    plip_note = ""
    if options.get("plip"):
        block = summary["interactions"]
        if block["available"]:
            plip_note = (
                f"\n\nPLIP 对照：共晶配体获得 "
                f"{len(block['interactions'])} 条相互作用记录。"
            )
        else:
            plip_note = (
                f"\n\nPLIP 对照：未获得（{block['reason']}）；{block['fallback']}"
            )
    out["report.md"] = (
        f"# 人类 DAPK1 · 槲皮素参考重对接\n\n"
        f"5AUW 链 A 的 QUE A 400 定义口袋。共返回 {len(rows)} 个姿势。"
        f"评分最优姿势与晶体构象的重原子 RMSD 为 {rows[0]['crystal_rmsd_A']:.4f} Å；"
        f"所有姿势中最低为 {min(r['crystal_rmsd_A'] for r in rows):.4f} Å。\n\n"
        "在受体坐标系中计算，全分子图等价映射取最小值。Vina 分数仅描述本次搜索。"
        "Open Babel 按 pH 7.4 及 Gasteiger 电荷简化制备，"
        "受体仅保留链 A 的蛋白 ATOM 坐标。单个共晶案例不能验证其他受体或配体上的准确性。"
        f"\n\n本次引擎：{engine}（已安装：{engine_note}）。"
        + plip_note
    ).encode()
    from v3 import handoff as ho

    doc = redock_handoff(out, summary, rows)
    ho.attach_levels(out, doc)
    out["handoff.json"] = encoded(doc)
    return out


PLIP_COLUMNS = ("type", "restype", "resnr", "reschain")


def _archive_plip(block, out, captures):
    """Put the PLIP table, its raw report and its figure into the archive.

    The report text is evidence, not a summary field: it leaves the summary (so
    ``summary.json`` stays small) and lands in ``plip/report.txt`` so the table can
    be checked against what PLIP actually printed.
    """
    out["plip/report.txt"] = block.pop("report", "").encode()
    out["tables/plip_interactions.csv"] = _plip_csv(block["interactions"]).encode()
    if captures is not None and block["interactions"]:
        from v3 import figures_plip

        captures.update(figures_plip.interaction_map(block["interactions"]))


def _plip_csv(rows):
    """Serialise the PLIP table with a stable column order.

    PLIP's columns differ per interaction class (a hydrogen bond has donor and
    acceptor metadata, a hydrophobic contact does not). The union is written with
    the class and residue first, so a spreadsheet sorts sensibly and the extra
    columns simply stay empty where a class does not define them.
    """
    import csv
    import io

    extra = sorted({key for row in rows for key in row} - set(PLIP_COLUMNS))
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=list(PLIP_COLUMNS) + extra, extrasaction="ignore",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in writer.fieldnames})
    return buffer.getvalue()


def redock_handoff(outputs, summary, rows):
    """Hand off a redocking result: a pose is a hypothesis, not a measurement."""
    from v3 import handoff as ho

    best = rows[0]["crystal_rmsd_A"]
    lowest = min(r["crystal_rmsd_A"] for r in rows)
    score = rows[0].get("score") or rows[0].get("vina_score")
    return ho.build(
        "redock",
        outputs,
        [
            ho.proposition(
                "H1",
                f"本次评分最优姿势（与晶体构象重原子 RMSD {best:.2f} Å）对应实验可观测的结合模式。",
                "若独立结构或交联实验显示配体采用不同结合模式，则本命题被否定。",
                "summary.json",
                levels=["structure"],
            ),
            ho.proposition(
                "H2",
                f"在全部 {len(rows)} 个返回姿势中，最低重原子 RMSD 为 {lowest:.2f} Å，"
                "说明搜索能接近已知构象；该接近性可外推到同源靶点。",
                "若更换受体后重对接无法再接近其共晶构象，则外推不成立，本命题被否定。",
                "summary.json",
                levels=["structure"],
            ),
            ho.proposition(
                "H3",
                "以 QUE A 400 定义的搜索盒代表该蛋白的真实可结合口袋。",
                "若实验显示配体结合于盒外位点，则口袋定义不成立，本命题被否定。",
                "summary.json",
                levels=["structure"],
            ),
        ],
        [
            ho.assay_with_design(
                "亲和力测定（SPR / ITC / MST）",
                "检验对接评分与实际亲和力的关系",
                "平衡解离常数与拟合模型",
            ),
            ho.assay_with_design(
                "共晶或冷冻电镜结构解析",
                "检验 H1：预测姿势能否被直接观测",
                "电子密度中的配体构象",
            ),
            ho.assay_with_design(
                "位点定向突变",
                "检验 H3：口袋残基是否为结合所必需",
                "突变前后的亲和力变化",
            ),
        ],
        [
            "核对受体结构的分辨率、缺失残基与链选择是否适合本次口袋",
            "确认质子化状态与电荷方案（pH 7.4）符合目标体系",
            "确认搜索盒中心与尺寸覆盖真实口袋而非晶体堆积界面",
            "将 Vina 评分视为排序依据而非实验结合自由能",
            "登记失败姿势与对照体系；单次短时搜索不足以确证稳定性",
        ],
        "对接分数与晶体坐标系 RMSD 只描述本次搜索与本次结构。"
        "单个共晶案例不能验证其他受体或配体；本文件不提供实验条件与样本量。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "对接评分不是实验结合亲和力，RMSD 接近也不证明体内有效性",
            "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
        ],
        context={
            "poses": len(rows),
            "best_crystal_rmsd_A": best,
            "lowest_crystal_rmsd_A": lowest,
            "top_score": score,
            "exhaustiveness": summary.get("exhaustiveness"),
            "vina": summary.get("vina"),
        },
    )
