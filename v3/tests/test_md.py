"""Molecular dynamics: the limits are as important as the numbers.

The module's job is a *narrow* honest claim: one short, reproducible run with
its observable quantities and its parameters on record. These tests check
that it keeps that scope — no stability claim, no binding free energy, no
simulation without OpenMM, and no mislabelled unit or algorithm.

One earlier test in this file asserted nothing: it raised its own `MDError`
inside `pytest.raises`, so it passed whether or not the module could refuse an
atomless topology. It is replaced by a test that hands the module an empty
topology and lets the module do the refusing.
"""

import json
from pathlib import Path

import pytest

from v3 import md


def test_openmm_availability_is_reported():
    ok, version = md.openmm_available()
    assert isinstance(ok, bool)
    if ok:
        assert version
    else:
        assert version == ""


def test_missing_openmm_is_reported_as_missing():
    if md.openmm_available()[0]:
        pytest.skip("OpenMM is installed on this machine")
    with pytest.raises(md.MDError) as exc:
        md.require_openmm()
    message = str(exc.value)
    assert "未安装 OpenMM" in message
    assert "不会用解析公式伪造轨迹" in message


def test_the_module_imports_without_openmm():
    """The module that reports a missing engine must not require that engine.

    A module-level `from openmm import unit` made the import itself fail, so
    `openmm_available()` could never run on a machine without OpenMM and the
    promised graceful report was unreachable. This blocks the import in a
    subprocess and asks the module to report itself.
    """
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    script = (
        "import sys\n"
        "sys.modules['openmm'] = None\n"
        "from v3 import md\n"
        "ok, version = md.openmm_available()\n"
        "print(f'{ok}|{version}')\n"
        "try:\n"
        "    md.require_openmm()\n"
        "except md.MDError as exc:\n"
        "    print('refused:' + str('未安装 OpenMM' in str(exc)))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(root), capture_output=True, text=True, timeout=120, check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    lines = done.stdout.strip().splitlines()
    assert lines[0] == "False|"
    assert lines[1] == "refused:True"


def test_rdkit_availability_is_reported():
    ok, version = md.rdkit_available()
    assert isinstance(ok, bool)
    if ok:
        assert version


# -------------------------------------------------------------- parameters


def test_default_parameters_are_the_documented_ones():
    params = md.parameters()
    assert params["ps"] == md.DEFAULT_PS
    assert params["timestep_fs"] == md.DEFAULT_TIMESTEP_FS
    assert params["temperature"] == md.DEFAULT_TEMPERATURE
    assert params["seed"] == 2026
    assert params["force_field"] == md.FORCE_FIELD
    assert params["nonbonded_method"] == md.NONBONDED_METHOD


def test_the_length_parameter_is_named_in_its_unit():
    """A parameter called `ns` that runs picoseconds mislabels every report."""
    assert "ns" not in md.parameters()
    source = Path(md.__file__).read_text(encoding="utf-8")
    assert "DEFAULT_PS" in source
    assert "DEFAULT_NS" not in source


def test_parameters_reject_an_absurd_length():
    for bad in (0, -1, 101, 1000):
        with pytest.raises(md.MDError):
            md.parameters(ps=bad)


def test_parameters_reject_an_absurd_timestep():
    for bad in (0, 5, 100):
        with pytest.raises(md.MDError):
            md.parameters(timestep_fs=bad)


def test_parameters_reject_an_absurd_temperature():
    for bad in (0, 100, 500):
        with pytest.raises(md.MDError):
            md.parameters(temperature=bad)


def test_parameters_reject_an_absurd_padding():
    for bad in (0, 0.1, 6):
        with pytest.raises(md.MDError):
            md.parameters(padding_nm=bad)


def test_parameters_are_deterministic():
    assert md.parameters(seed=7) == md.parameters(seed=7)


# ------------------------------------------------------------------ uploads


def test_a_real_receptor_passes_upload_validation():
    from v3.tests import fixtures

    detail = md.validate_receptor(fixtures.crambin_pdb())
    assert detail["n_protein_atoms"] > 300
    assert detail["n_residues"] >= 40, (
        "crambin has 46 residues; a smaller count would mean distinct residue "
        "types were counted instead of residues"
    )
    assert "ALA" in detail["known_residues"]
    assert detail["residue_types"]


def test_a_file_that_is_not_a_structure_is_refused():
    for bad in (b"", b"hello\nworld\n", b"HETATM    1  O   HOH A   1\n"):
        with pytest.raises(md.MDError):
            md.validate_receptor(bad)


def test_a_legal_ligand_passes_upload_validation():
    from v3.tests import fixtures

    detail = md.validate_ligand(fixtures.ligand_sdf())
    assert detail["n_atoms"] == 1
    assert detail["elements"] == ["C"]


def test_a_malformed_ligand_block_is_refused():
    """The old fixture wrote floats into integer fields; that must not upload."""
    from v3.tests import fixtures

    broken = fixtures.ligand_sdf().replace(
        b"   60.0000   40.0000   40.0000 C   0  0  0  0  0  0  0  0  0  0  0  0",
        b"   60.0000   40.0000   40.0000 C   0.000  0.000  0.000  0.00  0.00  0.00",
    )
    assert broken != fixtures.ligand_sdf()
    with pytest.raises(md.MDError):
        md.validate_ligand(broken)


def test_a_two_dimensional_ligand_is_refused():
    flat = (
        "ligand\n"
        "  YCG\n"
        "flat\n"
        "  1  0  0  0  0  0  0  0  0  0999 V2000\n"
        "    1.0000    2.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "M  END\n"
        "$$$$\n"
    ).encode()
    with pytest.raises(md.MDError) as exc:
        md.validate_ligand(flat)
    assert "三维" in str(exc.value)


# ------------------------------------------------------------------- limits


def test_the_module_states_the_stability_limit():
    """A short run is not proof of a stable complex, and the module says so."""
    source = Path(md.__file__).read_text(encoding="utf-8")
    assert "短时模拟不证明复合物稳定" in source
    assert "未做重复轨迹" in source


def test_the_module_refuses_to_report_a_binding_free_energy():
    """MM-GBSA must give an estimate with its limits, not a number."""
    source = Path(md.__file__).read_text(encoding="utf-8")
    assert "不得把该数值当作实验结合自由能" in source
    assert "极性项未计算" in source


def test_the_surface_area_is_reported_as_a_bound_not_as_sasa():
    """Summed isolated spheres are an upper bound, not a SASA calculation."""
    source = Path(md.__file__).read_text(encoding="utf-8")
    assert "sasa_upper_bound_nm2" in source
    assert "不是 Shrake-Rupley SASA" in source


# ----------------------------------------------------------------- MM-GBSA


def test_mmgbsa_counts_the_frames_it_was_given():
    """Three frames in means three frames reported, from real inputs."""
    frames = [_fake_positions(), _fake_positions(), _fake_positions()]
    result = md.mmgbsa_estimate(_fake_topology(), frames)
    assert result["frames"] == 3
    assert result["nonpolar_kj_per_mol"] is not None
    assert result["polar_kj_per_mol"] is None
    assert result["total_kj_per_mol"] is None
    assert "不给总数" in result["method"]
    assert "不得把该数值当作实验结合自由能" in result["note"]
    json.dumps(result, allow_nan=False)


def test_one_frame_reports_one_frame():
    result = md.mmgbsa_estimate(_fake_topology(), _fake_positions())
    assert result["frames"] == 1


def test_mmgbsa_refuses_a_frame_count_it_did_not_receive():
    """A declared count may not exceed the frames actually supplied."""
    with pytest.raises(md.MDError) as exc:
        md.mmgbsa_estimate(_fake_topology(), _fake_positions(), frames=3)
    assert "不一致" in str(exc.value)


def test_mmgbsa_needs_at_least_one_frame():
    with pytest.raises(md.MDError):
        md.mmgbsa_estimate(_fake_topology(), [])


def test_mmgbsa_needs_atoms():
    """An atomless topology is refused by the module, not by the test."""
    with pytest.raises(md.MDError) as exc:
        md.mmgbsa_estimate(_Topology([]), _fake_positions())
    assert "没有可估计的原子" in str(exc.value)


# ------------------------------------------------------- with OpenMM present


@pytest.mark.skipif(not md.openmm_available()[0], reason="OpenMM is required")
def test_a_real_run_produces_its_observable_quantities(tmp_path):
    """One real, short simulation over a real structure."""
    receptor = _fake_receptor()
    ligand = _fake_ligand()
    result = md.run(
        receptor, ligand, ps=0.001, seed=2026, report_frames=2,
        padding_nm=0.4, minimisation_iterations=20, trajectory_dir=tmp_path,
    )
    assert result["schema"] == "ycg.md-run.v1"
    assert result["n_particles"] > 0
    assert result["n_residues"] > 0
    assert result["steps"] >= 1
    assert result["openmm_version"]
    assert result["rdkit_version"]
    assert result["platform"]
    assert result["backbone_rmsd_nm"] is not None
    assert result["radius_of_gyration_nm"] is not None
    assert result["sasa_upper_bound_nm2"] is not None
    assert len(result["input_sha256"]["receptor.pdb"]) == 64
    assert "短时模拟不证明复合物稳定" in " ".join(result["limitations"])
    json.dumps(result, allow_nan=False)


@pytest.mark.skipif(not md.openmm_available()[0], reason="OpenMM is required")
def test_a_real_run_writes_a_real_trajectory(tmp_path):
    """The DCD is a real trajectory file with a digest, not a placeholder."""
    from hashlib import sha256

    result = md.run(
        _fake_receptor(), _fake_ligand(), ps=0.001, seed=5, report_frames=2,
        padding_nm=0.4, minimisation_iterations=10, trajectory_dir=tmp_path,
    )
    written = tmp_path / "trajectory.dcd"
    assert written.is_file()
    payload = written.read_bytes()
    assert payload[4:8] == b"CORD", "a DCD file starts with a CORD block"
    assert result["trajectory"]["bytes"] == len(payload)
    assert result["trajectory"]["sha256"] == sha256(payload).hexdigest()
    # The reporter has no close(); if the handle were leaked the file would
    # stay locked on Windows and neither archival nor cleanup could proceed.
    written.unlink()


@pytest.mark.skipif(not md.openmm_available()[0], reason="OpenMM is required")
def test_the_run_requires_an_output_directory(tmp_path):
    """No implicit working-directory output: the caller names the directory."""
    with pytest.raises(md.MDError) as exc:
        md.run(_fake_receptor(), _fake_ligand(), ps=0.001, seed=3)
    assert "trajectory_dir" in str(exc.value)


@pytest.mark.skipif(not md.openmm_available()[0], reason="OpenMM is required")
def test_the_run_does_not_write_into_the_working_directory(tmp_path):
    """A trajectory in the repository root was how the first draft polluted it."""
    import os

    before = set(os.listdir("."))
    md.run(
        _fake_receptor(), _fake_ligand(), ps=0.001, seed=9, report_frames=1,
        padding_nm=0.4, minimisation_iterations=5, trajectory_dir=tmp_path,
    )
    after = set(os.listdir("."))
    assert not {"trajectory.dcd"} & (after - before)


@pytest.mark.skipif(not md.openmm_available()[0], reason="OpenMM is required")
def test_a_real_run_records_its_parameters(tmp_path):
    result = md.run(
        _fake_receptor(), _fake_ligand(), ps=0.001, seed=11, report_frames=2,
        padding_nm=0.4, minimisation_iterations=20, trajectory_dir=tmp_path,
    )
    assert result["parameters"]["seed"] == 11
    assert result["parameters"]["timestep_fs"] == md.DEFAULT_TIMESTEP_FS
    assert result["parameters"]["force_field"] == md.FORCE_FIELD
    assert result["parameters"]["ps"] == 0.001


# ------------------------------------------------------------------ helpers


class _Atom:
    def __init__(self, index, name, element, residue):
        self.index = index
        self.name = name
        self.element = element
        self.residue = residue


class _Element:
    def __init__(self, symbol):
        self.symbol = symbol


class _Residue:
    def __init__(self, name):
        self.name = name


class _Topology:
    def __init__(self, atoms):
        self._atoms = atoms

    def atoms(self):
        return iter(self._atoms)


class _Position:
    """A minimal stand-in for OpenMM's position vector."""

    def __init__(self, values):
        self._values = values

    def value_in_unit(self, unit):
        return self._values


def _fake_topology():
    atoms = []
    for i in range(6):
        atoms.append(_Atom(i, "CA", _Element("C"), _Residue("ALA")))
    return _Topology(atoms)


def _fake_positions():
    import numpy as np

    return _Position(np.zeros((6, 3)))


def _fake_receptor():
    """The real crambin structure (PDB 1CRN), kept under v3/evidence/md/."""
    from v3.tests import fixtures

    return fixtures.crambin_pdb()


def _fake_ligand():
    """A synthetic one-carbon ligand, used only to exercise the code path."""
    from v3.tests import fixtures

    return fixtures.ligand_sdf()
