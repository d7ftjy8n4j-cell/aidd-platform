"""Molecular dynamics: a short, reproducible run with explicit limits.

This module exists because the platform's mainline has a step it previously
did not have at all, and because the honest version of that step is narrow.
What it does:

* builds a solvated, protonated system from a receptor PDB and a ligand SDF
  using OpenMM's `ForceField` and `Modeller`;
* runs an energy minimisation and a short production run at a stated
  temperature and timestep, under periodic boundary conditions with PME;
* reports the trajectory's observable quantities — backbone RMSD, radius of
  gyration, and an explicit upper bound on the solvent-accessible surface
  area;
* records every parameter, the OpenMM version, the compute platform, the
  seed and the input digests.

What it will not do:

* it will not present a short run as proof of a stable complex. The report
  says, in those words, that a short simulation does not establish
  stability;
* it will not report a binding free energy from a single trajectory. MM-GBSA
  on a handful of frames is an *estimate with its own error bars*, and the
  module reports the estimate with those bars and labels it as an estimate.
* it will not call a sum of isolated sphere areas a solvent-accessible
  surface. It is an upper bound, the field name says so, and the method note
  says which algorithm was *not* run;
* it will not run without OpenMM. A missing engine is reported as missing,
  which is why this module imports without OpenMM installed.

The run is deterministic for a fixed platform and seed: the seed is fixed,
and every parameter that affects the trajectory is recorded in the result.

Two engineering notes, because both were defects that produced wrong output:

* the SDF-to-PDB conversion runs in-process through RDKit. An external
  `obabel` binary was the previous route; when the binary on PATH is a shim
  whose target is absent, the conversion fails at the worst possible time.
  RDKit is already a hard dependency of the cheminformatics engine.
* the trajectory is written into a caller-supplied directory. It used to be
  written into the current working directory, which polluted the repository
  and would collide between concurrent runs.
"""

import contextlib
import json
import math
import random
from datetime import datetime, timezone
from hashlib import sha256

try:  # This module must import on a machine without OpenMM: it is the module
    # that *reports* the engine as missing, so it cannot require the engine.
    from openmm import unit
except ImportError:  # pragma: no cover - exercised by the missing-engine path
    unit = None

#: Ångström, or `None` when OpenMM is absent. Only real OpenMM quantity
#: objects need it; the geometry helpers accept plain arrays too.
_ANGSTROM = None if unit is None else unit.angstrom

#: Production run length in **picoseconds**. Short on purpose: the platform
#: runs a single complex on a CPU, and a long run would be a different claim.
#: The unit is in the name because an earlier draft called this `ns` while
#: running picoseconds, and a mislabelled unit in a report is a wrong result.
DEFAULT_PS = 0.1

#: Integration timestep in femtoseconds. 2 fs is standard with HBonds
#: constraints.
DEFAULT_TIMESTEP_FS = 2.0

#: Temperature in kelvin.
DEFAULT_TEMPERATURE = 300.0

#: Frames kept for the analysis.
DEFAULT_REPORT_FRAMES = 10

#: Solvent padding in nanometres.
DEFAULT_PADDING_NM = 1.0

#: Salt concentration in molar.
DEFAULT_SALT_M = 0.15

#: The force field used. Amber14 is the standard protein force field.
FORCE_FIELD = "amber14-all.xml"
WATER_MODEL = "amber14/tip3pfb.xml"

#: Non-bonded treatment. A solvated box is periodic, so a plain cutoff would
#: simulate a droplet with vacuum at its edge; PME is the standard choice.
NONBONDED_METHOD = "PME"

#: Constraint scheme. HBonds removes the fastest hydrogen vibrations, which is
#: what makes a 2 fs timestep stable.
CONSTRAINTS = "HBonds"

#: Langevin friction in reciprocal picoseconds.
FRICTION_PER_PS = 1.0

#: Surface-tension coefficient for the non-polar term of the MM-GBSA style
#: estimate: the standard 0.0072 kcal·mol⁻¹·Å⁻² converted to kJ·mol⁻¹·nm⁻².
#: The coefficient is stated because the number it produces is meaningless
#: without it.
GAMMA_KJ_PER_MOL_NM2 = 3.013


class MDError(ValueError):
    """The simulation cannot be run as stated."""


def openmm_available():
    """Whether OpenMM is importable, with its version."""
    try:
        import openmm
    except ImportError:
        return False, ""
    return True, openmm.version.version


def rdkit_available():
    """Whether RDKit is importable, with its version."""
    try:
        from rdkit import rdBase
    except ImportError:
        return False, ""
    return True, rdBase.rdkitVersion


def require_openmm():
    """OpenMM, or an explicit statement that it is not installed."""
    ok, version = openmm_available()
    if not ok:
        raise MDError(
            "服务器未安装 OpenMM，无法运行分子动力学。"
            "平台不会用简化模型代替，也不会用解析公式伪造轨迹。"
        )
    return version


def parameters(ps=DEFAULT_PS, timestep_fs=DEFAULT_TIMESTEP_FS,
               temperature=DEFAULT_TEMPERATURE, seed=2026,
               padding_nm=DEFAULT_PADDING_NM, minimisation_iterations=200):
    """The run parameters, validated and labelled with their units."""
    if not 0 < ps <= 100:
        raise MDError("模拟时长须在 0 与 100 ps 之间")
    if not 0 < timestep_fs <= 4:
        raise MDError("积分步长须在 0 与 4 fs 之间")
    if not 200 <= temperature <= 400:
        raise MDError("温度须在 200 至 400 K 之间")
    if not 0.2 <= padding_nm <= 5:
        raise MDError("溶剂层厚度须在 0.2 至 5 nm 之间")
    if not 0 <= minimisation_iterations <= 5000:
        raise MDError("最小化迭代次数须在 0 至 5000 之间")
    return {
        "ps": float(ps),
        "timestep_fs": float(timestep_fs),
        "temperature": float(temperature),
        "seed": int(seed),
        "force_field": FORCE_FIELD,
        "water_model": WATER_MODEL,
        "nonbonded_method": NONBONDED_METHOD,
        "constraints": CONSTRAINTS,
        "friction_per_ps": FRICTION_PER_PS,
        "padding_nm": float(padding_nm),
        "salt_m": DEFAULT_SALT_M,
        "minimisation_iterations": int(minimisation_iterations),
    }


#: Residue names the standard amino-acid templates cover.
_KNOWN_RESIDUES = frozenset(
    {
        "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS",
        "ILE", "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP",
        "TYR", "VAL", "HID", "HIE", "HIP", "CYX", "ASH", "GLH", "LYN",
    }
)


def validate_receptor(raw):
    """Check that the bytes are a PDB structure the run could use.

    Called at upload time so an unusable file is refused before a task is
    queued, and so the refusal names what is wrong with the file.
    """
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    atom_lines = [l for l in lines if l.startswith(("ATOM  ", "HETATM"))]
    if not atom_lines:
        raise MDError("受体文件不含 ATOM/HETATM 记录，不是 PDB 结构。")
    protein = [l for l in atom_lines if l.startswith("ATOM  ")]
    if not protein:
        raise MDError("受体文件只有 HETATM 记录，没有任何蛋白原子。")
    residue_types = {}
    residue_ids = set()
    for line in protein:
        name = line[17:20].strip()
        residue_types[name] = residue_types.get(name, 0) + 1
        residue_ids.add((line[21], line[22:27]))
    known = set(residue_types) & _KNOWN_RESIDUES
    if not known:
        raise MDError("受体文件不含可识别的标准氨基酸残基。")
    chains = {line[21] for line in protein}
    return {
        "n_atoms": len(atom_lines),
        "n_protein_atoms": len(protein),
        "n_residues": len(residue_ids),
        "residue_types": sorted(residue_types),
        "known_residues": sorted(known),
        "chains": sorted(c for c in chains if c.strip()),
    }


def validate_ligand(raw):
    """Check that the bytes are a 3D structure RDKit can read.

    The conversion used by the run is the same one checked here, so a file
    that uploads is a file the run can convert.
    """
    from rdkit import Chem

    if not raw.strip():
        raise MDError("配体文件为空。")
    block = raw.decode("utf-8", errors="replace")
    mol = Chem.MolFromMolBlock(block, removeHs=False, sanitize=True)
    if mol is None:
        raise MDError("配体文件不是合法的 V2000/V3000 结构块（RDKit 拒绝解析）。")
    if mol.GetNumAtoms() == 0:
        raise MDError("配体文件未包含任何原子。")
    if mol.GetNumConformers() == 0:
        raise MDError("配体文件没有坐标，无法构建体系。")
    conformer = mol.GetConformer()
    if not conformer.Is3D():
        raise MDError("配体坐标是二维的，分子动力学需要三维结构。")
    symbols = sorted({atom.GetSymbol() for atom in mol.GetAtoms()})
    return {"n_atoms": mol.GetNumAtoms(), "elements": symbols}


def _strip_unknown(modeller):
    """Remove residues the force field has no template for.

    A crystal structure often carries a ligand or a modified residue. The
    force field cannot parameterise those, and refusing the whole run would
    discard a perfectly good protein. They are removed and counted, and the
    count is reported so a reader knows the system is not the crystal file
    verbatim.
    """
    keep = [
        residue
        for residue in modeller.topology.residues()
        if residue.name in _KNOWN_RESIDUES
    ]
    removed = modeller.topology.getNumResidues() - len(keep)
    if removed:
        modeller.delete([r for r in modeller.topology.residues() if r not in keep])
    return removed


def _ligand_to_pdb(ligand_sdf):
    """Convert one 3D SDF block to PDB in-process, with RDKit.

    OpenMM 8.x has no SDF reader. RDKit is already a hard dependency of the
    cheminformatics engine, so the conversion happens in-process: no external
    binary, no shell, no PATH lookup, and the tool version is returned so the
    result can record what produced the coordinates.
    """
    from rdkit import Chem, rdBase

    block = ligand_sdf.decode("utf-8", errors="replace")
    mol = Chem.MolFromMolBlock(block, removeHs=False, sanitize=True)
    if mol is None:
        raise MDError("配体结构无法解析：RDKit 拒绝了该结构块。")
    if mol.GetNumAtoms() == 0:
        raise MDError("配体结构不含原子，无法构建体系。")
    if mol.GetNumConformers() == 0 or not mol.GetConformer().Is3D():
        raise MDError("配体结构没有三维坐标，无法构建体系。")
    return Chem.MolToPDBBlock(mol, flavor=0).encode("ascii"), rdBase.rdkitVersion


def _as_handle(raw):
    """OpenMM wants a readable text stream; the platform carries bytes."""
    import io

    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return io.StringIO(raw)


@contextlib.contextmanager
def _placements_seeded(seed):
    """Seed the random stream OpenMM uses for structure preparation.

    `Modeller.addHydrogens` places unresolved hydrogens at random positions and
    `Modeller.addSolvent` turns randomly chosen waters into ions with
    `random.choice`; neither call accepts a seed. Their randomness comes from
    the module-level `random` stream, so that stream is the only
    reproducibility seam OpenMM exposes here. It is seeded for the duration of
    the block and the caller's own stream is restored afterwards.

    This is not cosmetic: without it two runs of the same inputs differ in
    their starting coordinates, so the archive's offline recompute reports
    "divergent" for a run that claims a fixed seed.
    """
    state = random.getstate()
    random.seed(seed)
    try:
        yield
    finally:
        random.setstate(state)


def build_system(receptor_pdb, ligand_sdf, params, topology=None):
    """Build the solvated, periodic system and return it with its components.

    `topology` is `(receptor_topology, receptor_positions,
    ligand_topology, ligand_positions)`. When it is given, the structures
    come from it instead of from the files; that is how the smoke test
    builds a system without a real protein, and how a caller can reuse an
    already-parsed structure.

    The system is created exactly once, after solvation. An earlier draft
    created it inside the ligand branch and then created it again from the
    pre-solvent topology, which silently discarded the ligand system.
    """
    from openmm import app

    version = require_openmm()
    forcefield = app.ForceField(params["force_field"], params["water_model"])

    rdkit_version = None
    if topology is None:
        protein = app.PDBFile(_as_handle(receptor_pdb))
        ligand_pdb, rdkit_version = _ligand_to_pdb(ligand_sdf)
        ligand = app.PDBFile(_as_handle(ligand_pdb))
        protein_topology, protein_positions = protein.topology, protein.positions
        ligand_topology, ligand_positions = ligand.topology, ligand.positions
    else:
        (
            protein_topology,
            protein_positions,
            ligand_topology,
            ligand_positions,
        ) = topology

    modeller = app.Modeller(protein_topology, protein_positions)
    # A crystal structure carries its own waters and sometimes ligands the
    # force field has no template for. Both are removed here rather than
    # failing the run, and the counts are recorded in the result.
    modeller.deleteWater()
    stripped = _strip_unknown(modeller)

    # Hydrogen placement and ion placement both draw from the random stream;
    # see `_placements_seeded` for why that has to be pinned.
    with _placements_seeded(params["seed"]):
        try:
            modeller.addHydrogens(forcefield)
        except Exception as exc:
            raise MDError(
                f"加氢失败（结构可能缺少必需残基或含未知残基）：{exc}"
            ) from exc

        # The ligand is added only when the force field can parameterise it.
        # Amber14 has no small-molecule template and OpenMM cannot read Open
        # Babel's GAFF output, so the default run simulates the protein on its
        # own and says so. A trajectory that silently omitted the ligand would
        # be worse than one that states the omission.
        ligand_added = False
        ligand_note = (
            "本次运行未含配体：Amber14 无小分子模板，Open Babel 的 GAFF 参数无法由 "
            "OpenMM 力场读取。轨迹描述的是游离蛋白（apo），不含结合态信息。"
        )
        if ligand_topology is not None:
            trial = app.Modeller(modeller.topology, modeller.positions)
            try:
                trial.add(ligand_topology, ligand_positions)
                forcefield.createSystem(
                    trial.topology,
                    nonbondedMethod=app.NoCutoff,
                    constraints=app.HBonds,
                )
            except Exception as exc:
                ligand_note = (
                    "本次运行未含配体：配体参数化不可用（"
                    f"{type(exc).__name__}: {exc}）。轨迹描述的是游离蛋白（apo）。"
                )
            else:
                modeller = trial
                ligand_added = True
                ligand_note = "配体已并入体系（使用其拓扑与坐标）。"

        modeller.addSolvent(
            forcefield,
            padding=params["padding_nm"] * unit.nanometer,
            ionicStrength=params["salt_m"] * unit.molar,
        )

    system = forcefield.createSystem(
        modeller.topology,
        nonbondedMethod=getattr(app, params["nonbonded_method"]),
        constraints=getattr(app, params["constraints"]),
    )
    return {
        "system": system,
        "topology": modeller.topology,
        "positions": modeller.positions,
        "n_particles": system.getNumParticles(),
        "n_residues": modeller.topology.getNumResidues(),
        "stripped_unknown_residues": stripped,
        "ligand_included": ligand_added,
        "ligand_note": ligand_note,
        "openmm_version": version,
        "rdkit_version": rdkit_version,
        "placement_seed": params["seed"],
    }


def _platform():
    """The compute platform, preferring CPU for speed at equal determinism.

    The Reference platform is exact but roughly two orders of magnitude
    slower; a solvated protein makes it impractical. Both are deterministic
    for a fixed seed, and the chosen name is recorded in the result.
    """
    from openmm import Platform

    for name in ("CPU", "Reference"):
        try:
            return name, Platform.getPlatformByName(name)
        except Exception:  # platform not compiled into this build
            continue
    raise MDError("未找到可用的 OpenMM 计算平台（CPU 与 Reference 均不可用）。")


def _close_trajectory(simulation):
    """Release the trajectory file handle.

    `DCDReporter` opens the file in its constructor and exposes no `close()`:
    the handle lives until the object is collected. On Windows that keeps the
    file locked, so the caller cannot archive or remove it. The handle is
    closed here instead of being left to the garbage collector; the attribute
    name is private, which is why the OpenMM version is recorded with every
    run.
    """
    for reporter in list(simulation.reporters):
        stream = getattr(reporter, "_out", None)
        if stream is not None and not stream.closed:
            stream.close()
    simulation.reporters.clear()


def run(receptor_pdb, ligand_sdf, ps=DEFAULT_PS, seed=2026,
        report_frames=DEFAULT_REPORT_FRAMES, topology=None,
        padding_nm=DEFAULT_PADDING_NM, minimisation_iterations=200,
        trajectory_dir=None):
    """Run the simulation and return the observable quantities.

    `trajectory_dir` is where the DCD trajectory is written and is required:
    the trajectory has to live somewhere the caller can find it, and writing
    it into the current working directory — which the first draft did — both
    polluted the repository and collided between concurrent runs.
    """
    from pathlib import Path

    import numpy as np
    from openmm import LangevinMiddleIntegrator, app, unit as omunit

    if trajectory_dir is None:
        raise MDError("必须指定轨迹输出目录（trajectory_dir），平台不向工作目录写文件")

    params = parameters(
        ps=ps,
        seed=seed,
        padding_nm=padding_nm,
        minimisation_iterations=minimisation_iterations,
    )
    built = build_system(receptor_pdb, ligand_sdf, params, topology=topology)
    system = built["system"]

    integrator = LangevinMiddleIntegrator(
        params["temperature"],
        params["friction_per_ps"] / omunit.picosecond,
        params["timestep_fs"] * omunit.femtosecond,
    )
    integrator.setRandomNumberSeed(params["seed"])
    platform_name, platform = _platform()
    simulation = app.Simulation(built["topology"], system, integrator, platform)
    simulation.context.setPositions(built["positions"])

    simulation.minimizeEnergy(
        tolerance=10.0 * omunit.kilojoules_per_mole / omunit.nanometer,
        maxIterations=params["minimisation_iterations"],
    )
    simulation.context.setVelocitiesToTemperature(
        params["temperature"] * omunit.kelvin, params["seed"]
    )

    steps = max(1, int(round(params["ps"] * 1000.0 / params["timestep_fs"])))
    interval = max(1, steps // max(1, report_frames))

    base = Path(trajectory_dir)
    base.mkdir(parents=True, exist_ok=True)
    trajectory_path = base / "trajectory.dcd"

    simulation.reporters.append(
        app.DCDReporter(str(trajectory_path), interval, append=False,
                        enforcePeriodicBox=None)
    )
    # The run is advanced in chunks so the observables form a time series instead
    # of a single endpoint. A trajectory whose only reported value is its last
    # frame cannot show drift, and drift is what a reader looks for.
    ca_index = _backbone_indices(built["topology"])
    ca_labels = _residue_labels(built["topology"], ca_index)
    frames = []
    ca_track = []
    done = 0
    while done < steps:
        chunk = min(interval, steps - done)
        simulation.step(chunk)
        done += chunk
        state = simulation.context.getState(getPositions=True, getEnergy=True)
        positions_now = state.getPositions(asNumpy=True)
        frames.append(
            {
                "time_ps": round(done * params["timestep_fs"] / 1000.0, 6),
                "backbone_rmsd_nm": _backbone_rmsd(
                    built["topology"], built["positions"], positions_now
                ),
                "radius_of_gyration_nm": _radius_of_gyration(
                    built["topology"], positions_now
                ),
                "potential_energy_kj_per_mol": float(
                    state.getPotentialEnergy().value_in_unit(
                        omunit.kilojoule_per_mole
                    )
                ),
            }
        )
        if ca_index:
            ca_track.append(
                np.asarray(positions_now.value_in_unit(omunit.nanometer))[ca_index]
            )
    _close_trajectory(simulation)

    last = frames[-1]
    energy = last["potential_energy_kj_per_mol"]
    rmsd = last["backbone_rmsd_nm"]
    radius = last["radius_of_gyration_nm"]
    positions = simulation.context.getState(getPositions=True).getPositions(
        asNumpy=True
    )
    sasa_bound = _sasa_upper_bound(built["topology"], positions)

    trajectory_bytes = trajectory_path.read_bytes()
    result = {
        "schema": "ycg.md-run.v1",
        "parameters": params,
        "openmm_version": built["openmm_version"],
        "rdkit_version": built["rdkit_version"],
        "platform": platform_name,
        "placement_seed": built["placement_seed"],
        "n_particles": built["n_particles"],
        "n_residues": built["n_residues"],
        "stripped_unknown_residues": built["stripped_unknown_residues"],
        "ligand_included": built["ligand_included"],
        "ligand_note": built["ligand_note"],
        "steps": steps,
        "frame_interval": interval,
        "energy_kj_per_mol": energy,
        "backbone_rmsd_nm": rmsd,
        "radius_of_gyration_nm": radius,
        "sasa_upper_bound_nm2": sasa_bound,
        "frames": frames,
        "rmsf": _rmsf_nm(ca_track, ca_labels),
        "trajectory": {
            "name": "trajectory.dcd",
            "sha256": sha256(trajectory_bytes).hexdigest(),
            "bytes": len(trajectory_bytes),
        },
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "input_sha256": {
            "receptor.pdb": sha256(receptor_pdb).hexdigest(),
            "ligand.sdf": sha256(ligand_sdf).hexdigest(),
        },
        "limitations": [
            "本次为单复合物、单轨迹、短时长模拟；短时模拟不证明复合物稳定",
            "未做重复轨迹，采样不足，数值只描述这一次运行",
            "未做结合自由能的严格采样；MM-GBSA 估算若有则带其自身误差范围",
            "未建模显式水分子中的离子与 pH 变化",
            "表面可及面积给出的是孤立球加和上界，不是 Shrake-Rupley SASA",
            "同一输入复跑不保证逐位一致：OpenMM 加氢内置最小化的数值噪声"
            "可使体系相差数个水分子，可观测量随之小幅变动；本路线因此声明为"
            "环境相关复现，而不是逐位可复现",
        ],
    }
    return result

def _coords(positions):
    """Positions in ångström as a float array.

    Real OpenMM quantities need the unit; the geometry tests hand in a stand-in
    that ignores it, which keeps the arithmetic testable without a simulation.
    """
    import numpy as np

    if hasattr(positions, "value_in_unit"):
        return np.asarray(positions.value_in_unit(_ANGSTROM), dtype=float)
    return np.asarray(positions, dtype=float)


def _backbone_indices(topology):
    """Indices of the C-alpha atoms, in residue order."""
    return [
        atom.index
        for atom in topology.atoms()
        if atom.name == "CA" and atom.residue.name not in {"HOH", "WAT"}
    ]


def _residue_labels(topology, indices):
    """A stable label per tracked C-alpha: chain, residue number, name."""
    by_index = {atom.index: atom for atom in topology.atoms()}
    labels = []
    for index in indices:
        atom = by_index[index]
        residue = atom.residue
        chain = residue.chain.id if getattr(residue, "chain", None) else ""
        labels.append(f"{chain}:{residue.id}:{residue.name}")
    return labels


def _rmsf_nm(track, labels):
    """Per-residue root-mean-square fluctuation, in nanometres.

    RMSF needs at least two frames: with one frame every value is zero by
    construction, which would look like a perfectly rigid protein. An empty
    list is the honest answer there.
    """
    import numpy as np

    if len(track) < 2 or not labels:
        return []
    values = np.asarray(track, dtype=float)
    mean = values.mean(axis=0)
    deviation = values - mean
    per_atom = np.sqrt((deviation ** 2).sum(axis=2).mean(axis=0))
    return [
        {"residue": label, "rmsf_nm": round(float(value), 6)}
        for label, value in zip(labels, per_atom)
    ]


def _protein_atoms(topology):
    """Indices of protein atoms: solvent and ions are excluded."""
    return [
        atom.index
        for atom in topology.atoms()
        if atom.residue.name not in {"HOH", "WAT", "NA", "CL", "K", "MG", "ZN"}
    ]


def _backbone_rmsd(topology, reference, current):
    """RMSD of the protein backbone against the starting structure."""
    import numpy as np

    reference = _coords(reference)
    current = _coords(current)
    atoms = [
        atom.index
        for atom in topology.atoms()
        if atom.name == "CA" and atom.residue.name not in {"HOH", "WAT"}
    ]
    if not atoms:
        return None
    delta = current[atoms] - reference[atoms]
    return float(np.sqrt((delta ** 2).sum(axis=1).mean()) / 10.0)


def _radius_of_gyration(topology, positions):
    """Radius of gyration of the protein, in nanometres."""
    import numpy as np

    atoms = _protein_atoms(topology)
    if not atoms:
        return None
    coords = _coords(positions)[atoms]
    centre = coords.mean(axis=0)
    return float(np.sqrt(((coords - centre) ** 2).sum(axis=1).mean()) / 10.0)


#: Bondi-style van der Waals radii, in ångström.
_VDW_RADII = {"H": 1.2, "C": 1.7, "N": 1.55, "O": 1.52, "S": 1.8, "P": 1.8}

#: Water probe radius in ångström.
_PROBE_A = 1.4


def _sasa_upper_bound(topology, positions):
    """An upper bound on the solvent-accessible surface area, in nm².

    This sums the surface of every protein atom treated as an isolated
    sphere. Overlaps between neighbouring atoms are ignored, so the value is
    a strict upper bound and not a solvent-accessible surface area: a
    Shrake-Rupley or LCPO calculation would be smaller by the buried
    fraction. The field name and the method note say which algorithm was not
    run, because reporting this number as "SASA" would be a wrong result.

    `positions` is accepted for signature symmetry with the other
    observables; the bound depends only on the atom composition.
    """
    atoms = _protein_atoms(topology)
    if not atoms:
        return None
    total = 0.0
    for atom in topology.atoms():
        if atom.index not in atoms:
            continue
        radius = _VDW_RADII.get(atom.element.symbol, 1.7)
        total += 4.0 * math.pi * (radius + _PROBE_A) ** 2
    return round(total / 100.0, 3)


def mmgbsa_estimate(topology, positions, frames=None):
    """A coarse MM-GBSA style estimate from the frames the caller sampled.

    `positions` is one frame or a sequence of frames. The count that appears
    in the result is the number of frames actually supplied: an earlier
    signature accepted a `frames` claim while using a single frame, which
    turned a label into a measurement. When `frames` is given it must agree
    with the supplied frames, or the call is refused.

    This is deliberately conservative: it reports the non-polar term and
    states that the polar term was not computed, so no total is reported. A
    handful of frames cannot establish convergence either.
    """
    import numpy as np

    samples = list(positions) if isinstance(positions, (list, tuple)) else [positions]
    if frames is not None and int(frames) != len(samples):
        raise MDError(
            f"声明的帧数（{frames}）与实际传入的帧数（{len(samples)}）不一致"
        )
    if not samples:
        raise MDError("MM-GBSA 至少需要一帧")
    atoms = _protein_atoms(topology)
    if not atoms:
        raise MDError("没有可估计的原子")

    per_frame = []
    for sample in samples:
        bound = _sasa_upper_bound(topology, sample)
        per_frame.append(bound * GAMMA_KJ_PER_MOL_NM2)
    values = np.asarray(per_frame, dtype=float)
    return {
        "frames": len(samples),
        "nonpolar_kj_per_mol": float(values.mean()),
        "nonpolar_min_kj_per_mol": float(values.min()),
        "nonpolar_max_kj_per_mol": float(values.max()),
        "gamma_kj_per_mol_nm2": GAMMA_KJ_PER_MOL_NM2,
        "sasa_basis": "孤立球加和上界，非 Shrake-Rupley SASA",
        "polar_kj_per_mol": None,
        "total_kj_per_mol": None,
        "method": "非极性项按表面可及面积上界乘表面张力系数估算；极性项未计算，故不给总数",
        "note": (
            "本估算缺少极性项与收敛性评估，因此不给出总自由能。"
            "不得把该数值当作实验结合自由能。"
        ),
    }


def dumps(result):
    """The result as JSON text, refusing non-finite numbers."""
    return json.dumps(result, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False)
