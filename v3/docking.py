"""A unified interface over the docking engines, and batch virtual screening.

Two engines are supported: **AutoDock Vina** and **Smina**. They take the
same inputs and produce the same kind of output, but they are not the same
program: Smina adds its own scoring terms and accepts extra options. The
platform therefore keeps them apart on purpose — it records which engine
produced a pose, with which version, and never compares scores across engines
as if they were the same scale.

What this module adds over the vendored single-molecule worker:

* one interface for both engines, with the engine's own binary checked up
  front and its version recorded;
* **batch virtual screening** over a set of ligands against one receptor, with
  a concurrency cap, per-ligand failure isolation and a per-ligand log;
* **PLIP interaction analysis** when the tool is installed, and an explicit
  statement that it is not when it is not.

The rules that do not bend:

* a missing engine is reported as missing, never silently substituted;
* one ligand failing does not abort the batch — it is recorded as failed and
  the others continue;
* the pocket must contain receptor atoms before a search is run;
* a docking score describes this search and this pose. It is not an affinity,
  and the module never presents it as one.
"""

import json
import math
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

#: The engines this platform can drive, with the binary each one needs.
ENGINES = {
    "vina": {
        "binary": "vina",
        "score_flag": "--score_only",
        "notes": "AutoDock Vina；经典打分函数",
    },
    "smina": {
        "binary": "smina",
        "score_flag": "--score_only",
        "notes": "Smina；含自定义打分项，数值与 Vina 不同尺度",
    },
}

#: How many ligands may be searched at once. One CPU each, so this is a
#: politeness bound as much as a resource bound.
MAX_BATCH_CONCURRENCY = 2

#: A batch larger than this is refused rather than queued for hours.
MAX_BATCH = 64

#: Per-ligand search timeout, in seconds.
LIGAND_TIMEOUT = 600

MAX_BYTES = 8 * 1024 * 1024


class DockingError(ValueError):
    """The docking request cannot be carried out as stated."""


def available_engines():
    """Which engines are actually installed, with their versions."""
    found = {}
    for name, spec in ENGINES.items():
        path = shutil.which(spec["binary"])
        if not path:
            continue
        try:
            version = subprocess.run(
                [path, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                timeout=30,
                check=False,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            version = ""
        found[name] = {"binary": path, "version": version, "notes": spec["notes"]}
    return found


def ensure_obabel():
    """Make the platform's own Open Babel win over a broken PATH shim.

    Windows conda installs the real binary at ``<prefix>/Library/bin/obabel.exe``
    while ``obabel`` on PATH may be an Anaconda shim whose target is missing. The
    engines call the bare name, so the resolved directory is put first on PATH for
    this process and the resolved path is returned for the record.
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
            os.environ["PATH"] = (
                str(candidate.parent) + os.pathsep + os.environ.get("PATH", "")
            )
            return str(candidate)
    raise DockingError(
        "服务器缺少结构转换程序 obabel（Open Babel）。请安装 Open Babel 或在其环境内运行；"
        "平台不会用其他工具冒充该转换步骤。"
    )


def require_engine(name):
    """The engine, or an explicit statement that it is not installed."""
    if name not in ENGINES:
        raise DockingError(f"未支持的对接引擎：{name!r}")
    found = available_engines()
    if name not in found:
        wanted = ENGINES[name]["binary"]
        raise DockingError(
            f"服务器未安装 {wanted}；请在 PATH 中提供该可执行文件。"
            "平台不会用另一个引擎替代，也不会用模拟分数代替。"
        )
    return found[name]


# ----------------------------------------------------------------- parsing


def coordinates(text):
    """ATOM/HETATM rows as (x, y, z, name)."""
    rows = []
    for line in text.splitlines():
        if line.startswith(("ATOM  ", "HETATM")):
            try:
                xyz = tuple(float(line[a:b]) for a, b in ((30, 38), (38, 46), (46, 54)))
            except ValueError:
                continue
            if not all(math.isfinite(n) for n in xyz):
                continue
            rows.append((*xyz, line[12:16].strip()))
    return rows


def _pose_rmsd(atoms_a, atoms_b):
    """Per-atom RMSD between two poses of the same ligand, in one frame.

    Atom order must agree. Vina and Smina both write the ligand in input order, so
    it usually does — but "usually" is not a reason to line up atoms by index when
    the names disagree, because that silently reports a number for two different
    atoms. When the sequences differ the comparison is refused instead.
    """
    if len(atoms_a) != len(atoms_b):
        raise DockingError(
            f"两个姿势的重原子数不同（{len(atoms_a)} vs {len(atoms_b)}），无法逐个比较"
        )
    names_a = [atom[3] for atom in atoms_a]
    names_b = [atom[3] for atom in atoms_b]
    if names_a != names_b:
        first = next(
            (i for i, (x, y) in enumerate(zip(names_a, names_b)) if x != y), 0
        )
        raise DockingError(
            "两个姿势的原子顺序不一致（第 "
            f"{first + 1} 个原子：{names_a[first]} vs {names_b[first]}），"
            "按顺序比较会给出错误的 RMSD"
        )
    total = 0.0
    for a, b in zip(atoms_a, atoms_b):
        total += (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
    return math.sqrt(total / len(atoms_a))


def parity(receptor, ligand, settings, *, engines=None,
           receptor_format="pdb", ligand_format="sdf"):
    """Run two engines on the same receptor and ligand, and compare the poses.

    The question this answers is **not** "which score is lower" — the scoring
    functions are different, so their numbers are not on one scale and the module
    says so in the report. The question is whether two scoring functions land on
    the same binding mode: the top pose of each run is compared by heavy-atom RMSD
    in the receptor frame.

    Refuses unless two engines are actually installed. Running one engine twice
    would produce a table of zeros that looks like agreement.
    """
    from itertools import combinations

    installed = available_engines()
    wanted = list(engines or ENGINES)
    present = [name for name in wanted if name in installed]
    if len(present) < 2:
        raise DockingError(
            "引擎一致性对照需要两个已安装引擎；当前已安装："
            f"{', '.join(sorted(installed)) or '无'}。"
            "平台不会用同一个引擎跑两遍冒充两套评分函数。"
        )

    runs = {}
    for name in present:
        result = dock(
            receptor, ligand, settings, engine=name,
            receptor_format=receptor_format, ligand_format=ligand_format,
        )
        with ZipFile(BytesIO(result["archive"])) as z:
            raw = z.read("docking/poses.pdbqt")
        models = read_poses(raw)
        runs[name] = {
            "n_poses": len(models),
            "best_score_kcal_mol": models[0]["score_kcal_mol"],
            "top_atoms": models[0]["atoms"],
            "engine_version": (
                result["info"].get("vina_version")
                if name == "vina"
                else (result.get("record") or {}).get("engine_version", "")
            ),
        }

    comparisons = []
    for left, right in combinations(present, 2):
        comparisons.append(
            {
                "a": left,
                "b": right,
                "top_pose_rmsd_A": round(
                    _pose_rmsd(runs[left]["top_atoms"], runs[right]["top_atoms"]), 4
                ),
                "score_delta_kcal_mol": round(
                    runs[right]["best_score_kcal_mol"]
                    - runs[left]["best_score_kcal_mol"],
                    4,
                ),
            }
        )

    return {
        "schema": "ycg.engine-parity.v1",
        "engines": present,
        "runs": {
            name: {
                "n_poses": item["n_poses"],
                "best_score_kcal_mol": item["best_score_kcal_mol"],
                "engine_version": item["engine_version"],
            }
            for name, item in runs.items()
        },
        "comparisons": comparisons,
        "note": (
            "不同引擎的评分函数不同，分数不可互相比较；本表只回答"
            "「两套评分函数是否找到同一结合模式」（顶层姿势重原子 RMSD，同一受体坐标系）。"
            "单个受体/配体案例的结果不能推广到其他体系。"
        ),
    }


def read_poses(raw):
    """Parse the engine's pose output.

    Both engines write the same `REMARK VINA RESULT:` line per pose; Smina
    copies Vina's output format, so one parser serves both. A pose whose
    score or coordinates are unreadable is refused rather than skipped.
    """
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    models = []
    for chunk in raw.split("ENDMDL"):
        line = next(
            (s for s in chunk.splitlines() if s.startswith("REMARK VINA RESULT:")),
            None,
        )
        if not line:
            continue
        parts = line.split()
        try:
            score, low, high = map(float, parts[3:6])
        except (IndexError, ValueError):
            raise DockingError("对接引擎输出的姿势分数无法解析。")
        atoms = coordinates(chunk)
        if not atoms or not all(math.isfinite(n) for n in (score, low, high)):
            raise DockingError("对接引擎输出的构象或分数无效。")
        models.append(
            {
                "score_kcal_mol": score,
                "score_low": low,
                "score_high": high,
                "atoms": atoms,
                "block": chunk,
            }
        )
    if not models:
        raise DockingError("对接引擎未返回可读取的候选构象。")
    return models


# -------------------------------------------------------------- single run


def _prepare(root, receptor, ligand, receptor_format, ligand_format, settings, logs):
    """Prepare receptor and ligand PDBQT files; returns their coordinates."""
    rec_input = "input_receptor." + receptor_format
    lig_input = "input_ligand." + ligand_format
    (root / rec_input).write_bytes(receptor)
    (root / lig_input).write_bytes(ligand)

    if receptor_format == "pdb" or ligand_format == "sdf":
        if not shutil.which("obabel"):
            raise DockingError("服务器缺少结构转换程序 obabel。")
        logs.append("$ obabel -V\n" + subprocess.run(
            ["obabel", "-V"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=30, check=False,
        ).stdout.strip())
    if receptor_format == "pdb":
        chain = settings["chain"].strip()
        if len(chain) > 1:
            raise DockingError("PDB 链标识至多一位。")
        lines = receptor.decode("ascii").splitlines()
        if sum(line.startswith("MODEL ") for line in lines) > 1:
            raise DockingError("受体含多个模型，请上传单模型结构。")
        atoms = [
            s for s in lines
            if s.startswith("ATOM  ")
            and s[21:22].strip() == chain
            and s[16:17] in (" ", "A")
        ]
        if not atoms:
            raise DockingError("所选链没有 ATOM 记录。")
        (root / "chain.pdb").write_text("\n".join(atoms) + "\nEND\n")
        _run([ "obabel", "-ipdb", "chain.pdb", "-opdbqt", "-O", "receptor.pdbqt",
               "-xr", "-p", "7.4", "--partialcharge", "gasteiger"], root, logs, 90)
    else:
        (root / "receptor.pdbqt").write_bytes(receptor)
    if ligand_format == "sdf":
        records = [v for v in ligand.decode("utf-8-sig").split("$$$$") if v.strip()]
        if len(records) != 1:
            raise DockingError("请提供单分子的三维 SDF。")
        header = records[0].splitlines()
        if len(header) < 4 or "3D" not in header[1]:
            raise DockingError("SDF 文件头必须标明 3D，请上传已确认立体化学的三维构象。")
        _run(["obabel", "-isdf", lig_input, "-opdbqt", "-O", "ligand.pdbqt",
              "-p", "7.4", "--partialcharge", "gasteiger"], root, logs, 90)
    else:
        (root / "ligand.pdbqt").write_bytes(ligand)
    return coordinates((root / "receptor.pdbqt").read_text())


def _run(command, root, logs, timeout):
    try:
        proc = subprocess.run(
            command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DockingError(f"{command[0]} 超过 {timeout} 秒，进程已结束。") from exc
    logs.append("$ " + " ".join(command) + "\n" + proc.stdout)
    if proc.returncode:
        raise DockingError(f"{command[0]} 退出码 {proc.returncode}\n{proc.stdout[-5000:]}")
    return proc.stdout


def _validate_pocket(rec_coords, center, size):
    if len(center) != 3 or len(size) != 3 or not all(math.isfinite(v) for v in center):
        raise DockingError("结合口袋坐标无效。")
    if not all(0 < v <= 40 for v in size):
        raise DockingError("每轴搜索范围需在 0 到 40 Å 之间。")
    if not any(
        all(abs(atom[i] - center[i]) <= size[i] / 2 for i in range(3)) for atom in rec_coords
    ):
        raise DockingError("搜索盒内没有受体原子，请核对结构、坐标系与口袋。")


def dock(receptor, ligand, settings, engine="vina",
         receptor_format="pdb", ligand_format="sdf"):
    """Dock one ligand and return the poses, the log and the run record."""
    if receptor_format not in {"pdbqt", "pdb"} or ligand_format not in {"pdbqt", "sdf"}:
        raise DockingError("不支持的结构格式。")
    if not all(0 < len(x) <= MAX_BYTES for x in (receptor, ligand)):
        raise DockingError("结构文件必须为非空文件且各不超过 8 MiB。")
    info = require_engine(engine)
    logs = []
    with TemporaryDirectory(prefix="ycg-dock-") as tmp:
        root = Path(tmp)
        rec_coords = _prepare(
            root, receptor, ligand, receptor_format, ligand_format, settings, logs
        )
        _validate_pocket(rec_coords, settings["center"], settings["size"])
        cmd = [
            info["binary"], "--receptor", "receptor.pdbqt",
            "--ligand", "ligand.pdbqt", "--cpu", "1",
            "--seed", str(settings["seed"]), "--exhaustiveness", "8",
            "--num_modes", "9", "--out", "poses.pdbqt",
        ]
        for label, values in (("center", settings["center"]), ("size", settings["size"])):
            for axis, value in zip("xyz", values):
                cmd.extend([f"--{label}_{axis}", str(value)])
        _run(cmd, root, logs, LIGAND_TIMEOUT)
        poses = read_poses((root / "poses.pdbqt").read_text())
        record = {
            **settings,
            "engine": engine,
            "engine_version": info["version"],
            "engine_binary": info["binary"],
            "engine_notes": ENGINES[engine]["notes"],
            "completed_utc": datetime.now(timezone.utc).isoformat(),
            "cpu": 1,
            "exhaustiveness": 8,
            "num_modes": 9,
            "sha256": {
                p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(root.iterdir())
            },
        }
        (root / "run.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (root / "run.log").write_text("\n".join(logs), encoding="utf-8")
        buf = BytesIO()
        with ZipFile(buf, "w", ZIP_DEFLATED) as z:
            for file in sorted(root.iterdir()):
                z.write(file, file.name)
        return {
            "poses": poses,
            "log": "\n".join(logs),
            "archive": buf.getvalue(),
            "record": record,
        }


# ------------------------------------------------------------ batch screen


def batch_screen(receptor, ligands, settings, engine="vina",
                 receptor_format="pdb", ligand_format="sdf"):
    """Dock several ligands against one receptor.

    `ligands` is a list of ``{"name": str, "sdf": bytes}`` records. One
    ligand failing does not stop the others: its failure is recorded with the
    reason, and the batch continues. The result states how many succeeded and
    how many failed, so a partial batch can never be mistaken for a complete
    one.
    """
    if not ligands:
        raise DockingError("批量筛选至少需要一个配体")
    if len(ligands) > MAX_BATCH:
        raise DockingError(f"批量筛选上限为 {MAX_BATCH} 个配体")
    require_engine(engine)

    results = []
    lock_free = []
    with ThreadPoolExecutor(
        max_workers=MAX_BATCH_CONCURRENCY, thread_name_prefix="ycg-dock"
    ) as pool:
        futures = {
            pool.submit(
                dock, receptor, item["sdf"], settings, engine,
                receptor_format, ligand_format,
            ): item["name"]
            for item in ligands
        }
        for future, name in futures.items():
            try:
                outcome = future.result()
            except Exception as exc:  # a single ligand must not abort the batch
                results.append(
                    {
                        "name": name,
                        "status": "failed",
                        "reason": f"{type(exc).__name__}: {exc}",
                    }
                )
            else:
                best = outcome["poses"][0]
                results.append(
                    {
                        "name": name,
                        "status": "complete",
                        "best_score_kcal_mol": best["score_kcal_mol"],
                        "n_poses": len(outcome["poses"]),
                        "log": outcome["log"],
                        "record": outcome["record"],
                        "archive": outcome["archive"],
                    }
                )
    lock_free = [r for r in results if r["status"] == "complete"]
    lock_free.sort(key=lambda r: r["best_score_kcal_mol"])
    summary = {
        "engine": engine,
        "n_ligands": len(ligands),
        "n_complete": len(lock_free),
        "n_failed": len(ligands) - len(lock_free),
        "concurrency": MAX_BATCH_CONCURRENCY,
        "ranking": [
            {"rank": i + 1, "name": r["name"], "score_kcal_mol": r["best_score_kcal_mol"]}
            for i, r in enumerate(lock_free)
        ],
        "failures": [
            {"name": r["name"], "reason": r["reason"]}
            for r in results if r["status"] == "failed"
        ],
        "note": (
            "分数只描述本次搜索与本次构象，不同引擎的分数不可互相比较；"
            f"本次成功 {len(lock_free)} 个、失败 {len(ligands) - len(lock_free)} 个，"
            "失败配体已列出，未被静默丢弃。"
        ),
    }
    return summary, results


# ------------------------------------------------------------------- PLIP


#: PLIP report sections, mapped to the key used in the structured output. PLIP
#: prints a fixed-width table per interaction class; the section title is the
#: only reliable anchor, so an unknown title is kept verbatim rather than dropped.
PLIP_SECTIONS = {
    "hydrophobic interactions": "hydrophobic",
    "hydrogen bonds": "hbond",
    "water bridges": "water_bridge",
    "salt bridges": "salt_bridge",
    "pi-stacking": "pi_stacking",
    "pi-cation interactions": "pi_cation",
    "halogen bonds": "halogen_bond",
    "metal complexes": "metal_complex",
}


def resolve_plip():
    """Locate the PLIP executable, or return None when it is not installed.

    On Windows the console script lands in ``<prefix>/Scripts`` and the Open
    Babel plugins the tool needs live in ``<prefix>/Library/bin``; without that
    directory first on PATH the Python bindings load a different
    ``openbabel-3.dll`` that registers no PDB reader, and PLIP dies with
    "pdb is not a recognised Open Babel format". The directory order is therefore
    part of the resolution, not an afterthought.
    """
    candidates = []
    if os.name == "nt":
        candidates.append(Path(sys.prefix) / "Scripts" / "plip.exe")
        candidates.append(Path(sys.prefix) / "Library" / "bin" / "plip.exe")
    candidates.append(Path(sys.prefix) / "bin" / "plip")
    found = shutil.which("plip")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _plip_env():
    """PATH with the interpreter's own DLL and script directories first."""
    parts = []
    if os.name == "nt":
        parts.append(str(Path(sys.prefix) / "Library" / "bin"))
        parts.append(str(Path(sys.prefix) / "Scripts"))
    else:
        parts.append(str(Path(sys.prefix) / "bin"))
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(parts + [env.get("PATH", "")])
    return env


def _pdb_record(line):
    return line[:6].strip().upper()


def _protein_only(pdb_text):
    """Keep the protein records, drop everything that could act as a ligand.

    The receptor a re-docking run starts from still carries its co-crystal ligand
    (that is where the reference pose comes from). Leaving it in would put two
    ligands in one pocket and make "which ligand is this interaction about"
    ambiguous, so the HETATM records are removed and the number dropped is
    reported. Waters go too: PLIP bridges through them only if asked.
    """
    kept, dropped = [], 0
    for line in pdb_text.splitlines():
        record = _pdb_record(line)
        if record in ("ATOM", "TER"):
            kept.append(line)
        elif record == "HETATM":
            dropped += 1
    return kept, dropped


def _ligand_as_hetatm(ligand_text):
    """Rewrite a ligand block so PLIP sees one clearly-labelled ligand.

    Chain ``Z``, residue name ``LIG``, residue number 1: no collision with the
    receptor numbering, and the report says ``LIG:Z:1`` instead of borrowing a
    crystallographic residue identity the docked pose does not have.

    The rewrite happens on fixed column slices rather than by concatenation: PDB
    coordinates start at column 31, so adding or dropping one character anywhere
    before them shifts every x/y/z and the ligand silently lands somewhere else.
    """
    lines = []
    for index, line in enumerate(ligand_text.splitlines(), start=1):
        record = _pdb_record(line)
        if record not in ("ATOM", "HETATM"):
            continue
        chars = list(line.ljust(80)[:80])
        chars[0:6] = list("HETATM")
        chars[6:11] = list(f"{index:5d}")
        chars[17:20] = list("LIG")
        chars[21:22] = list("Z")
        chars[22:26] = list(f"{1:4d}")
        lines.append("".join(chars))
    return lines


def _parse_plip_report(text):
    """Turn PLIP's fixed-width report into rows.

    Returns ``(rows, unknown_sections)``. A section whose title is not in
    :data:`PLIP_SECTIONS` keeps its own name; a table that carries a header but no
    rows simply contributes nothing.
    """
    rows = []
    unknown = []
    kind = None
    header = None
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("**") and stripped.endswith("**"):
            title = stripped.strip("*").strip().lower()
            kind = PLIP_SECTIONS.get(title)
            if kind is None:
                unknown.append(title)
                kind = title
            header = None
            continue
        if not stripped.startswith("|"):
            # A blank line or a '+' rule ends the current table's header state
            # only when a new header follows; keep the header otherwise.
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if header is None:
            header = [cell.lower() for cell in cells]
            continue
        if len(cells) != len(header):
            continue
        row = dict(zip(header, cells))
        row["type"] = kind
        rows.append(row)
    return rows, unknown


def plip_interactions(receptor_pdb, ligand_pdb, output_directory):
    """Run PLIP over receptor + ligand and return its interaction table.

    ``ligand_pdb`` is a PDB block (the caller converts from SDF/PDBQT). When PLIP
    is not installed the result says so explicitly and names the fallback: no
    interaction analysis, and the pose remains usable. A silent degradation — a
    figure that looks like it has interactions when it does not — is exactly what
    the platform must not do.
    """
    exe = resolve_plip()
    if exe is None:
        return {
            "available": False,
            "reason": "服务器未安装 PLIP，未做相互作用分析",
            "fallback": "姿势与分数仍然可用；相互作用表缺失且不伪造",
            "interactions": [],
        }
    out = Path(output_directory)
    out.mkdir(parents=True, exist_ok=True)

    receptor_text = receptor_pdb.decode("utf-8", errors="replace") if isinstance(
        receptor_pdb, (bytes, bytearray)
    ) else str(receptor_pdb)
    ligand_text = ligand_pdb.decode("utf-8", errors="replace") if isinstance(
        ligand_pdb, (bytes, bytearray)
    ) else str(ligand_pdb)

    protein, dropped = _protein_only(receptor_text)
    ligand_lines = _ligand_as_hetatm(ligand_text)
    if not protein:
        return {
            "available": False,
            "reason": "受体文件中没有 ATOM 记录，PLIP 无从分析",
            "fallback": "姿势与分数仍然可用；相互作用表缺失且不伪造",
            "interactions": [],
        }
    if not ligand_lines:
        return {
            "available": False,
            "reason": "配体文件中没有原子记录，PLIP 无从分析",
            "fallback": "姿势与分数仍然可用；相互作用表缺失且不伪造",
            "interactions": [],
        }
    complex_path = out / "complex.pdb"
    complex_path.write_text(
        "\n".join(protein + ligand_lines + ["END", ""]), encoding="ascii", errors="replace"
    )

    try:
        proc = subprocess.run(
            [
                exe, "-f", "complex.pdb", "-o", "plip", "-t",
                "--nopdbcanmap", "--maxthreads", "1", "-q",
            ],
            cwd=out, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=600, check=False,
            env=_plip_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "available": False,
            "reason": f"PLIP 执行失败：{type(exc).__name__}: {exc}",
            "fallback": "姿势与分数仍然可用；相互作用表缺失且不伪造",
            "interactions": [],
        }
    report = out / "plip" / "complex_report.txt"
    if proc.returncode or not report.is_file():
        return {
            "available": False,
            "reason": (
                f"PLIP 退出码 {proc.returncode}，未生成报告"
                if proc.returncode
                else "PLIP 未生成报告文件"
            ),
            "fallback": "姿势与分数仍然可用；相互作用表缺失且不伪造",
            "interactions": [],
            "log": (proc.stdout or "")[-4000:],
        }

    text = report.read_text(encoding="utf-8", errors="replace")
    rows, unknown = _parse_plip_report(text)
    counts = {}
    for row in rows:
        counts[row["type"]] = counts.get(row["type"], 0) + 1
    version = ""
    for line in text.splitlines()[:8]:
        if "PLIP v" in line:
            version = line.split("PLIP v", 1)[1].strip()
            break
    return {
        "available": True,
        "engine": "PLIP",
        "version": version or "unknown",
        "n_interactions": len(rows),
        "counts": counts,
        "interactions": rows,
        "unknown_sections": unknown,
        "receptor_hetatm_dropped": dropped,
        "ligand_label": "LIG:Z:1",
        "report": text,
        "note": (
            "相互作用由 PLIP 依据几何判据识别，是对该静态结构的描述，"
            "不是结合强度，也不代表溶液中的构象集合。"
        ),
    }
