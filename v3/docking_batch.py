"""Batch docking: dock a small, real ligand library into one reviewed pocket.

What this route refuses to do:

* **Guess the pocket.** ``center`` and ``size`` come from the researcher. The
  platform does not invent a binding site, and every ligand's search box is
  checked against the receptor's own coordinates before it runs.
* **Hide a failure.** A ligand that cannot be prepared or docked is listed with
  its reason and counted separately, so a partial batch can never read as a
  complete one.
* **Turn a score into an affinity.** Vina/Smina scores rank hypotheses inside one
  search box. They are not measured binding free energies and are not comparable
  across engines.
* **Re-label chemistry.** SMILES input is embedded in 3D with a declared method
  and seed; SDF input is used as given and refused when it carries no usable
  third dimension, because docking a flat conformer produces a meaningless pose.
"""

import math
import os
import shutil
import sys
from pathlib import Path

import pandas as pd
from rdkit import Chem
from rdkit.Chem import AllChem

from v3 import docking

DEFAULT_LIMIT = 8
MAX_SEED = 2**31 - 1
EMBED_METHOD = "RDKit ETKDGv3 + MMFF94（200 步），每个配体种子 = seed + 序号"
MAX_NAME = 80


class BatchDockingError(ValueError):
    """Raised when the inputs cannot support a real batch docking run."""


# ------------------------------------------------------------------ parsing


def validate_receptor(raw):
    """Count what the file really contains, and refuse anything that is not a structure."""
    text = raw.decode("ascii", errors="replace")
    atoms = [
        line for line in text.splitlines()
        if line.startswith(("ATOM  ", "HETATM"))
    ]
    if not atoms:
        raise BatchDockingError("受体文件中没有 ATOM/HETATM 记录，无法对接")
    chains = sorted({
        line[21] for line in atoms if len(line) > 21 and line[21].strip()
    })
    residues = {
        (line[21], line[22:27].strip()) for line in atoms if len(line) >= 27
    }
    return {
        "atoms": len(atoms),
        "chains": chains or ["<unnamed>"],
        "residues": len(residues),
    }


def ensure_obabel():
    """Make the platform's own Open Babel win over a broken PATH shim.

    Windows conda installs the real binary at ``<prefix>/Library/bin/obabel.exe``
    while ``obabel`` on PATH may be an Anaconda shim whose target is missing. The
    docking engine calls the bare name, so the resolved directory is put first on
    PATH for this process and the version string is reported by the caller.
    """
    candidates = []
    if os.name == "nt":
        candidates.append(Path(sys.prefix) / "Library" / "bin" / "obabel.exe")
    candidates.append(Path(sys.prefix) / "bin" / "obabel")
    found = shutil.which("obabel")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            os.environ["PATH"] = str(candidate.parent) + os.pathsep + os.environ.get("PATH", "")
            return str(candidate)
    raise BatchDockingError(
        "服务器缺少结构转换程序 obabel（Open Babel）。请安装 Open Babel 或在其环境内运行；"
        "平台不会用其他工具冒充该转换步骤。"
    )


def _has_3d(mol):
    if mol is None or mol.GetNumConformers() == 0:
        return False
    conf = mol.GetConformer()
    zs = [conf.GetAtomPosition(i).z for i in range(mol.GetNumAtoms())]
    return (max(zs) - min(zs)) > 1e-3


def _clean_name(text, fallback):
    name = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    name = "".join(ch for ch in name if ch.isprintable())[:MAX_NAME]
    return name or fallback


def _sdf_records(raw):
    """Split a multi-record SDF into blocks.

    Only the trailing newline is trimmed. A leading blank line cannot be stripped
    unconditionally: it may be a separator after ``$$$$`` (harmless to drop) or an
    empty title line (dropping it shifts every MolBlock header by one line). The
    parser retries a leading-blank variant only when the first attempt fails.
    """
    text = raw.decode("utf-8", errors="replace")
    records = []
    for block in text.split("$$$$"):
        block = block.rstrip("\r\n")
        if block.strip():
            records.append(block)
    return records


def _mol_from_block(block):
    mol = Chem.MolFromMolBlock(block, sanitize=True, removeHs=False)
    if mol is not None:
        return mol
    # A separator blank line in front of the record shifts the header; retry once.
    return Chem.MolFromMolBlock(block.lstrip("\r\n"), sanitize=True, removeHs=False)


def _record_name(mol, block, index):
    """Prefer the molecule's own name, then the title line, then the position.

    The title line cannot be trusted on its own: a separator newline after
    ``$$$$`` can leave the block starting with an empty line, and reading line 0
    then returns '' for a molecule that is perfectly named inside the record.
    """
    if mol is not None:
        try:
            name = mol.GetProp("_Name")
        except KeyError:
            name = ""
        if name.strip():
            return _clean_name(name, f"ligand-{index:03d}")
    for line in block.splitlines():
        if line.strip():
            return _clean_name(line, f"ligand-{index:03d}")
    return f"ligand-{index:03d}"


def _from_sdf(raw):
    records, failures = [], []
    for index, block in enumerate(_sdf_records(raw), start=1):
        mol = _mol_from_block(block)
        name = _record_name(mol, block, index)
        if mol is None or mol.GetNumAtoms() == 0:
            failures.append({"ligand": name, "reason": "SDF 记录无法解析为分子"})
            continue
        if not _has_3d(mol):
            failures.append({
                "ligand": name,
                "reason": "SDF 记录没有可用的三维坐标（z 值全同）；二维构象不能对接",
            })
            continue
        records.append({"name": name, "sdf": Chem.MolToMolBlock(mol).encode()})
    return records, failures


def _from_smiles(raw, seed):
    records, failures = [], []
    text = raw.decode("utf-8-sig", errors="replace")
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split(",")] if "," in line else [line]
        pairs.append((parts[0], parts[1] if len(parts) > 1 else ""))
    for index, (smiles, label) in enumerate(pairs, start=1):
        name = _clean_name(label, f"ligand-{index:03d}")
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            failures.append({"ligand": name, "reason": "SMILES 无法解析"})
            continue
        mol = Chem.AddHs(mol)
        params = AllChem.ETKDGv3()
        params.randomSeed = int(seed) + index
        if AllChem.EmbedMolecule(mol, params) != 0:
            failures.append({"ligand": name, "reason": "三维构象生成失败（ETKDGv3）"})
            continue
        AllChem.MMFFOptimizeMolecule(mol, maxIters=200)
        mol.SetProp("_Name", name)
        records.append({"name": name, "sdf": Chem.MolToMolBlock(mol).encode()})
    return records, failures


def parse_ligands(raw, fmt, seed):
    """Parse the library once; both upload validation and the run use this."""
    if fmt not in ("sdf", "smiles"):
        raise BatchDockingError(f"不支持的配体库格式：{fmt!r}（只接受 sdf 或 smiles）")
    if fmt == "sdf":
        return _from_sdf(raw)
    return _from_smiles(raw, seed)


def validate_ligands(raw, fmt, seed=42):
    records, failures = parse_ligands(raw, fmt, seed)
    if not records:
        raise BatchDockingError(
            "配体库没有可用分子"
            + (f"（{len(failures)} 条被拒绝，首条原因：{failures[0]['reason']}）" if failures else "")
        )
    return {
        "molecules": len(records),
        "rejected": len(failures),
        "format": fmt,
        "names": [r["name"] for r in records[:20]],
    }


# ----------------------------------------------------------------- options


def _triple(value, field, low, high):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise BatchDockingError(f"{field} 必须是 3 个数值")
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise BatchDockingError(f"{field} 必须是数值")
        number = float(item)
        if not math.isfinite(number):
            raise BatchDockingError(f"{field} 必须有限")
        if not low <= number <= high:
            raise BatchDockingError(f"{field} 的每个分量需在 {low} 到 {high} 之间")
        out.append(number)
    return out


def options_from(raw):
    """Validate the approved option mapping; everything here changes the result."""
    raw = dict(raw or {})
    allowed = {"center", "size", "engine", "seed", "max_ligands", "chain"}
    unknown = set(raw) - allowed
    if unknown:
        raise BatchDockingError(f"批量对接不接受参数：{', '.join(sorted(unknown))}")
    if "center" not in raw or "size" not in raw:
        raise BatchDockingError("批量对接必须给出搜索盒 center 与 size（平台不猜口袋）")
    center = _triple(raw["center"], "center", -1000, 1000)
    size = _triple(raw["size"], "size", 1, 40)
    engine = raw.get("engine", "vina")
    if engine not in docking.ENGINES:
        raise BatchDockingError(f"未支持的对接引擎：{engine!r}")
    seed = raw.get("seed", 42)
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise BatchDockingError(f"seed 必须是 0 至 {MAX_SEED} 的整数")
    limit = raw.get("max_ligands", DEFAULT_LIMIT)
    if type(limit) is not int or not 1 <= limit <= docking.MAX_BATCH:
        raise BatchDockingError(f"max_ligands 必须是 1 至 {docking.MAX_BATCH} 的整数")
    chain = raw.get("chain")
    if chain is not None:
        if not isinstance(chain, str) or len(chain.strip()) != 1:
            raise BatchDockingError("chain 必须是单个链标识字符")
        chain = chain.strip()
    return center, size, engine, seed, limit, chain


# ------------------------------------------------------------------- route


def load_uploads(project_id):
    """Load the uploaded receptor and library, content-addressed."""
    from v3 import store

    sources = {}
    for name, kind in (("receptor.pdb", "dock-receptor"), ("ligands", "dock-ligands")):
        raw, meta, sha = store.upload(project_id, kind)
        if name == "ligands":
            name = "ligands.sdf" if meta.get("format") == "sdf" else "ligands.smiles"
        sources[name] = (
            raw,
            {
                "url": f"upload:{meta.get('source', 'unknown')}",
                "method": "upload",
                "params": {"format": meta.get("format")},
                "retrieved_utc": meta.get("created"),
                "sha256": sha,
            },
        )
    return sources


def _ligand_source(sources):
    for name in ("ligands.sdf", "ligands.smiles"):
        if name in sources:
            raw, meta = sources[name]
            fmt = (meta.get("params") or {}).get("format") or (
                "sdf" if name.endswith(".sdf") else "smiles"
            )
            return raw, fmt, name
    raise BatchDockingError("批量对接需要上传配体库（SDF 或 SMILES）")


def _best_poses(result, captures):
    from io import BytesIO
    from zipfile import ZipFile

    with ZipFile(BytesIO(result["archive"])) as z:
        poses = z.read("poses.pdbqt")
        if captures is not None:
            captures["native/best-run.json"] = z.read("run.json")
            captures["native/best-run.log"] = z.read("run.log")
    return poses


def analyze(state, options, progress, encoded, captures=None):
    center, size, engine, seed, limit, requested_chain = options_from(options)

    # Inputs are checked before the engine: a missing library is a more useful
    # error than "no engine installed", and it is the caller's own upload.
    receptor_raw, receptor_meta = state["sources"]["receptor.pdb"]
    receptor = validate_receptor(receptor_raw)
    ligand_raw, fmt, member = _ligand_source(state["sources"])
    records, prep_failures = parse_ligands(ligand_raw, fmt, seed)
    if not records:
        raise BatchDockingError(
            "配体库没有可用分子"
            + (f"（首条原因：{prep_failures[0]['reason']}）" if prep_failures else "")
        )
    selected = records[:limit]
    truncated = len(records) - len(selected)

    chains = receptor["chains"]
    chain = requested_chain or (chains[0] if len(chains) == 1 else None)
    if chain is None:
        raise BatchDockingError(
            f"受体含多个链（{', '.join(chains)}），请用 chain 指定要对接的链；平台不猜链"
        )
    if chain not in chains:
        raise BatchDockingError(f"受体中没有链 {chain!r}（现有：{', '.join(chains)}）")
    obabel = ensure_obabel()

    installed = docking.available_engines()
    if engine not in installed:
        raise BatchDockingError(
            f"服务器未安装对接引擎 {engine}（已安装：{', '.join(sorted(installed)) or '无'}）。"
            "平台不会换用其他引擎冒充该引擎的结果。"
        )

    progress(
        f"在给定搜索盒中批量对接 {len(selected)} 个配体（{engine}，并发 {docking.MAX_BATCH_CONCURRENCY}）"
    )
    settings = {"center": center, "size": size, "seed": seed, "chain": chain}
    batch, results = docking.batch_screen(
        receptor_raw, selected, settings, engine=engine,
        receptor_format="pdb", ligand_format="sdf",
    )
    complete = [r for r in results if r["status"] == "complete"]
    engine_version = complete[0]["record"].get("engine_version", "") if complete else ""

    rows = [
        {
            "rank": rank + 1,
            "ligand": item["name"],
            "status": "complete",
            "score_kcal_mol": item["score_kcal_mol"],
        }
        for rank, item in enumerate(batch["ranking"])
    ] + [
        {
            "rank": None,
            "ligand": item["name"],
            "status": "failed",
            "score_kcal_mol": None,
            "reason": item["reason"],
        }
        for item in batch["failures"]
    ] + [
        {
            "rank": None,
            "ligand": item["ligand"],
            "status": "rejected_at_preparation",
            "score_kcal_mol": None,
            "reason": item["reason"],
        }
        for item in prep_failures
    ]
    frame = pd.DataFrame(rows, columns=[
        "rank", "ligand", "status", "score_kcal_mol", "reason"])

    summary = {
        "route": "docking_batch",
        "engine": engine,
        "engine_version": engine_version,
        "obabel": obabel,
        "chain": chain,
        "engines_installed": sorted(installed),
        "concurrency": batch["concurrency"],
        "exhaustiveness": 8,
        "cpu_per_ligand": 1,
        "seed": seed,
        "center": center,
        "size": size,
        "receptor": {
            **receptor,
            "sha256": receptor_meta["sha256"],
            "source": receptor_meta.get("url"),
        },
        "ligand_library": {
            "member": member,
            "format": fmt,
            "sha256": state["sources"][member][1]["sha256"],
            "embedding": EMBED_METHOD if fmt == "smiles" else "使用 SDF 自带三维坐标",
        },
        "ligands_total": len(records),
        "ligands_docked": len(selected),
        "not_docked_due_to_cap": truncated,
        "preparation_rejected": len(prep_failures),
        "preparation_failures": prep_failures,
        "n_complete": batch["n_complete"],
        "n_failed": batch["n_failed"],
        "ranking": batch["ranking"],
        "failures": batch["failures"],
        "score_semantics": (
            "分数只在本受体、本搜索盒、本引擎内部用于排序；不同引擎的分数不可比较，"
            "分数也不是实验结合自由能。"
        ),
        "limitations": (
            "单次搜索、单一构象、单一受体；失败与截断都列出，未被静默丢弃。"
            "没有对照配体时，分数高低不能单独作为可信度证据。"
        ),
    }

    outputs = {"tables/docking_batch.csv": frame.to_csv(index=False, lineterminator="\n").encode()}
    if complete:
        outputs["docking/best-poses.pdbqt"] = _best_poses(complete[0], captures)
    outputs["summary.json"] = encoded(summary)
    best_note = (
        f"评分最优配体为 {batch['ranking'][0]['name']}（{batch['ranking'][0]['score_kcal_mol']:.2f} kcal/mol），"
        if batch["ranking"] else "本次没有任何配体成功对接，"
    )
    outputs["report.md"] = (
        f"# 批量对接 · {len(selected)} 个配体 · {engine}\n\n"
        f"受体 {receptor['atoms']} 个原子、链 {', '.join(receptor['chains'])}；"
        f"搜索盒中心 {center}、尺寸 {size}。{best_note}"
        f"成功 {batch['n_complete']} 个、失败 {batch['n_failed']} 个、"
        f"制备阶段拒绝 {len(prep_failures)} 个、超出上限未对接 {truncated} 个。\n\n"
        f"{summary['score_semantics']}\n\n"
        f"{summary['limitations']}\n\n"
        f"配体制备：{summary['ligand_library']['embedding']}；"
        f"对接参数：exhaustiveness 8、每配体 1 CPU、seed {seed}。"
        "逐配体分数与失败原因见 tables/docking_batch.csv，运行时记录见 captures。"
    ).encode()

    doc = handoff(outputs, summary, batch)
    outputs["handoff.json"] = encoded(doc)
    return outputs


def handoff(outputs, summary, batch):
    """A docking ranking is a ranked hypothesis list, never a measured affinity."""
    from v3 import handoff as ho

    top = batch["ranking"][0] if batch["ranking"] else None
    propositions = []
    if top is not None:
        propositions.append(ho.proposition(
            "H1",
            f"{top['name']} 在给定搜索盒内的对接姿势对应可被实验观测的结合模式。",
            "若定点突变或结构解析显示该配体不结合该口袋，或结合于盒外位点，则本命题被否定。",
            "summary.json",
            levels=["structure"],
        ))
        propositions.append(ho.proposition(
            "H2",
            f"本次成功对接的 {summary['n_complete']} 个配体中，评分顺序与实验亲和力顺序一致。",
            "若同一批配体的实测亲和力排序与本次评分排序显著不一致（例如秩相关不显著），则本命题被否定。",
            "tables/docking_batch.csv",
            levels=["structure"],
        ))
    if summary["n_failed"] or summary["preparation_rejected"]:
        propositions.append(ho.proposition(
            "H3",
            f"失败与拒绝的 {summary['n_failed'] + summary['preparation_rejected']} 个条目源于输入结构问题，"
            "而不是该口袋不可结合。",
            "若修正结构后同一配体仍无法对接或结果仍失败，则本命题被否定。",
            "tables/docking_batch.csv",
            levels=["structure"],
        ))
    if not propositions:
        raise BatchDockingError("没有任何成功对接，无法交接可证伪命题")
    return ho.build(
        "docking_batch",
        outputs,
        propositions,
        [
            ho.assay_with_design(
                "亲和力测定（SPR / ITC / MST）",
                "检验 H1 与 H2：姿势与排序是否对应真实亲和力",
                "平衡解离常数与拟合模型",
            ),
            ho.assay_with_design(
                "共晶或冷冻电镜结构解析",
                "检验 H1：预测姿势能否被直接观测",
                "电子密度中的配体构象",
            ),
            ho.assay_with_design(
                "位点定向突变",
                "检验 H1：口袋残基是否为结合所必需",
                "突变前后的亲和力变化",
            ),
        ],
        [
            "核对受体结构的分辨率、缺失残基、链选择与质子化方案",
            "确认搜索盒中心与尺寸确实覆盖目标口袋，而不是晶体堆积界面",
            "确认配体库的三维构象来源（SDF 自带或 ETKDG 生成）与本研究问题相符",
            "把评分当作同一引擎、同一盒子内的排序依据，不作跨引擎或跨受体比较",
            "登记失败与超出上限未对接的配体，避免把部分批次当作全库结果",
        ],
        "批量对接只描述本次受体、本次搜索盒与本次构象下的评分排序。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "对接评分不是实验结合亲和力，排序靠前不证明体内有效",
            "本交接不是实验方案，剂量、样本量与对照需由研究者设计",
        ],
        context={
            "engine": summary["engine"],
            "n_complete": summary["n_complete"],
            "n_failed": summary["n_failed"],
            "preparation_rejected": summary["preparation_rejected"],
            "top_score": None if top is None else top["score_kcal_mol"],
            "center": summary["center"],
            "size": summary["size"],
        },
    )
