"""Audited reference redocking of quercetin in the human DAPK1 crystal frame."""

from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile
import numpy as np
from rdkit import Chem
from lab import vina_worker

FILES = {
    "receptor.pdb": "https://files.rcsb.org/download/5AUW.pdb",
    "ligand.sdf": "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/5280343/SDF?record_type=3d",
    "reference.sdf": "https://models.rcsb.org/v1/5auw/ligand?auth_asym_id=A&auth_seq_id=400&encoding=sdf",
    "entity.json": "https://data.rcsb.org/rest/v1/core/polymer_entity/5AUW/1",
}
KEY = "REFJWTPEDVJJIY-UHFFFAOYSA-N"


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
            len(raw) > vina_worker.MAX_BYTES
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


def calculate(sources, snapshot, progress, encoded, captures=None):
    params = preview(sources)
    if params["snapshot"] != snapshot:
        raise ValueError("对接输入与审核快照不一致")
    progress("运行 Open Babel 制备与单 CPU AutoDock Vina")
    result = vina_worker.run(
        sources["receptor.pdb"][0], sources["ligand.sdf"][0], "pdb", "sdf", params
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
        "vina": result["info"]["vina_version"],
        "openbabel": result["info"]["openbabel_version"],
        "exhaustiveness": 8,
        "cpu": 1,
        "rmsd_method": "same receptor frame; heavy atoms; minimum over full graph isomorphisms; no superposition",
    }
    out["summary.json"] = encoded(summary)
    out["report.md"] = (
        f"# 人类 DAPK1 · 槲皮素参考重对接\n\n5AUW 链 A 的 QUE A 400 定义口袋。共返回 {len(rows)} 个姿势。"
        f"评分最优姿势与晶体构象的重原子 RMSD 为 {rows[0]['crystal_rmsd_A']:.4f} Å；所有姿势中最低为 {min(r['crystal_rmsd_A'] for r in rows):.4f} Å。"
        "\n\n在受体坐标系中计算，全分子图等价映射取最小值。Vina 分数仅描述本次搜索。Open Babel 按 pH 7.4 及 Gasteiger 电荷简化制备，"
        "受体仅保留链 A 的蛋白 ATOM 坐标。单个共晶案例不能验证其他受体或配体上的准确性。"
    ).encode()
    return out
