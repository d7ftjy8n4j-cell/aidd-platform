"""Engine parity: does a second scoring function find the same binding mode?

The scientific question is narrow on purpose. Two engines' scores are not on one
scale, so "which is lower" is meaningless; what is meaningful is whether the top
pose is the same shape in the same pocket. These tests pin three behaviours:

* the RMSD between identical poses is zero, and between shifted poses is the shift;
* two poses whose atom order disagrees are **refused**, because lining them up by
  index would print a number for pairs of different atoms;
* with fewer than two engines the call refuses instead of running one engine twice
  and reporting perfect agreement.

The pose fixtures are written through :func:`pdb_atom` so the coordinates land in
PDB columns 31-54; a hand-aligned f-string is exactly the mistake that produced a
silently shifted ligand earlier in this project.
"""

import io
import json
from zipfile import ZipFile

import pytest

from v3 import docking


def pdb_atom(serial, name, element, x, y, z, residue="LIG", chain="Z", resid=1):
    """One ATOM line with coordinates in their real columns (31-54)."""
    return (
        f"ATOM  {serial:5d} {name:<4s} {residue:>3s} {chain:1s}{resid:4d}    "
        f"{x:8.3f}{y:8.3f}{z:8.3f}{1.0:6.2f}{0.0:6.2f}          {element:>2s}"
    )


def pose_block(dx=0.0, dy=0.0, dz=0.0, score=-7.5, swap_names=False):
    """Two poses of the same two-atom ligand, shifted by (dx, dy, dz)."""
    first, second = ("C1", "O1") if not swap_names else ("O1", "C1")
    elements = ("C", "O") if not swap_names else ("O", "C")
    lines = []
    for model, model_score in ((1, score), (2, score + 0.6)):
        lines.append(f"MODEL {model}")
        lines.append(f"REMARK VINA RESULT:    {model_score:8.3f}      0.000      0.000")
        lines.append(pdb_atom(1, first, elements[0], 1.0 + dx, 2.0 + dy, 3.0 + dz))
        lines.append(pdb_atom(2, second, elements[1], 4.0 + dx, 5.0 + dy, 6.0 + dz))
        lines.append("ENDMDL")
    return "\n".join(lines) + "\n"


def archive_with(poses_text):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as zf:
        zf.writestr("docking/poses.pdbqt", poses_text)
    return {
        "archive": buffer.getvalue(),
        "info": {"vina_version": "1.2.5"},
        "record": {"engine_version": "smina v2019"},
    }


def test_the_fixture_parses_as_two_poses():
    models = docking.read_poses(pose_block())
    assert len(models) == 2
    assert models[0]["score_kcal_mol"] == pytest.approx(-7.5)
    assert len(models[0]["atoms"]) == 2


def test_identical_poses_give_zero_rmsd():
    atoms = docking.coordinates(pose_block().split("ENDMDL")[0])
    assert docking._pose_rmsd(atoms, atoms) == pytest.approx(0.0, abs=1e-12)


def test_a_known_shift_is_measured_exactly():
    atoms_a = docking.coordinates(pose_block().split("ENDMDL")[0])
    atoms_b = docking.coordinates(pose_block(dx=3.0, dy=4.0).split("ENDMDL")[0])
    # every atom moved (3, 4, 0): the norm is exactly 5
    assert docking._pose_rmsd(atoms_a, atoms_b) == pytest.approx(5.0, abs=1e-9)


def test_mismatched_atom_order_is_refused():
    atoms_a = docking.coordinates(pose_block().split("ENDMDL")[0])
    atoms_b = docking.coordinates(pose_block(swap_names=True).split("ENDMDL")[0])
    with pytest.raises(docking.DockingError, match="原子顺序不一致"):
        docking._pose_rmsd(atoms_a, atoms_b)


def test_parity_refuses_with_a_single_engine(monkeypatch):
    monkeypatch.setattr(docking, "available_engines", lambda: {"vina": {"binary": "vina"}})
    with pytest.raises(docking.DockingError) as exc:
        docking.parity(b"rec", b"lig", {"center": [0, 0, 0], "size": [20, 20, 20]})
    message = str(exc.value)
    assert "两个已安装引擎" in message
    assert "冒充" in message


def test_parity_compares_the_two_top_poses(monkeypatch):
    monkeypatch.setattr(
        docking, "available_engines",
        lambda: {"vina": {"binary": "vina"}, "smina": {"binary": "smina"}},
    )
    payload = {
        "vina": archive_with(pose_block()),
        "smina": archive_with(pose_block(dx=2.0, score=-8.1)),
    }

    def fake_dock(receptor, ligand, settings, engine="vina", **kwargs):
        return payload[engine]

    monkeypatch.setattr(docking, "dock", fake_dock)
    report = docking.parity(b"rec", b"lig", {"center": [0, 0, 0], "size": [20, 20, 20]})

    assert report["schema"] == "ycg.engine-parity.v1"
    assert report["engines"] == ["vina", "smina"]
    assert report["runs"]["vina"]["n_poses"] == 2
    assert report["runs"]["smina"]["best_score_kcal_mol"] == pytest.approx(-8.1)
    comparison = report["comparisons"][0]
    assert comparison["top_pose_rmsd_A"] == pytest.approx(2.0, abs=1e-6)
    assert comparison["score_delta_kcal_mol"] == pytest.approx(-0.6, abs=1e-6)
    # the report must not present the score difference as a ranking
    assert "不可互相比较" in report["note"]
    assert "不能推广" in report["note"]
    json.dumps(report)


def test_parity_output_does_not_leak_atom_arrays(monkeypatch):
    monkeypatch.setattr(
        docking, "available_engines",
        lambda: {"vina": {"binary": "vina"}, "smina": {"binary": "smina"}},
    )
    payload = {"vina": archive_with(pose_block()), "smina": archive_with(pose_block())}
    monkeypatch.setattr(
        docking, "dock",
        lambda receptor, ligand, settings, engine="vina", **kw: payload[engine],
    )
    report = docking.parity(b"rec", b"lig", {"center": [0, 0, 0], "size": [20, 20, 20]})
    assert "top_atoms" not in json.dumps(report), "原子数组不应进入摘要"
    assert report["comparisons"][0]["top_pose_rmsd_A"] == pytest.approx(0.0, abs=1e-9)
