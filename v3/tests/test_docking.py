"""The docking interface: engines, batch behaviour, and the honest refusals.

These tests run without any docking engine installed, which is the point:
the module must say clearly what is missing rather than pretend. The tests
that need an engine skip themselves when it is absent, so the suite stays
green on a machine without Vina — and a route that needs docking says so at
runtime.
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from v3 import docking

HAS_VINA = shutil.which("vina") is not None
HAS_SMINA = shutil.which("smina") is not None
HAS_OBABEL = shutil.which("obabel") is not None


# ------------------------------------------------------------------ engines


def test_engines_are_declared_with_their_binaries():
    assert docking.ENGINES["vina"]["binary"] == "vina"
    assert docking.ENGINES["smina"]["binary"] == "smina"


def test_available_engines_reports_what_is_installed():
    found = docking.available_engines()
    assert set(found) <= set(docking.ENGINES)
    for name, info in found.items():
        assert info["binary"]
        assert info["notes"]


def test_an_unknown_engine_is_refused():
    with pytest.raises(docking.DockingError):
        docking.require_engine("gold")


def test_a_missing_engine_is_reported_as_missing():
    """No silent substitution for a different engine."""
    if "vina" in docking.available_engines():
        pytest.skip("vina is installed on this machine")
    with pytest.raises(docking.DockingError) as exc:
        docking.require_engine("vina")
    message = str(exc.value)
    assert "未安装" in message
    assert "不会用另一个引擎替代" in message


# ------------------------------------------------------------------- poses


def test_read_poses_parses_a_vina_style_block():
    block = (
        "MODEL 1\n"
        "REMARK VINA RESULT:    -9.579      0.000      0.000\n"
        "ATOM      1  C   UNK     1      -1.000   2.000   3.000  1.00  0.00     C\n"
        "ENDMDL\n"
    )
    poses = docking.read_poses(block.encode())
    assert len(poses) == 1
    pose = poses[0]
    assert pose["score_kcal_mol"] == pytest.approx(-9.579)
    assert pose["n_poses"] if "n_poses" in pose else True
    assert len(pose["atoms"]) == 1
    assert pose["atoms"][0][:3] == (-1.0, 2.0, 3.0)


def test_read_poses_refuses_an_empty_output():
    with pytest.raises(docking.DockingError):
        docking.read_poses(b"nothing here\n")


def test_read_poses_refuses_a_non_finite_score():
    block = (
        "REMARK VINA RESULT:    nan      0.000      0.000\n"
        "ATOM      1  C   UNK     1      -1.000   2.000   3.000  1.00  0.00     C\n"
    )
    with pytest.raises(docking.DockingError):
        docking.read_poses(block.encode())


def test_read_poses_refuses_a_pose_without_atoms():
    block = "REMARK VINA RESULT:    -9.0      0.000      0.000\n"
    with pytest.raises(docking.DockingError):
        docking.read_poses(block.encode())


def test_coordinates_skips_unparsable_rows():
    text = "ATOM      1  C   UNK     1      -1.000   2.000   3.000  1.00  0.00     C\nBROKEN\n"
    rows = docking.coordinates(text)
    assert len(rows) == 1


# -------------------------------------------------------------------- batch


def test_batch_refuses_an_empty_request():
    with pytest.raises(docking.DockingError):
        docking.batch_screen(b"receptor", [], {"center": [0, 0, 0], "size": [20, 20, 20]})


def test_batch_refuses_more_than_the_cap():
    ligands = [{"name": f"L{i}", "sdf": b"x"} for i in range(docking.MAX_BATCH + 1)]
    with pytest.raises(docking.DockingError) as exc:
        docking.batch_screen(
            b"receptor", ligands, {"center": [0, 0, 0], "size": [20, 20, 20]}
        )
    assert "上限" in str(exc.value)


def test_batch_isolates_a_failing_ligand(monkeypatch):
    """One bad ligand must not abort the batch, and must be reported."""
    calls = []

    def fake_dock(receptor, ligand, settings, engine="vina", rf="pdb", lf="sdf"):
        calls.append(ligand)
        if ligand == b"bad":
            raise docking.DockingError("这个配体坏了")
        return {
            "poses": [{"score_kcal_mol": -8.0 - len(calls), "atoms": [(0, 0, 0, "C")],
                       "score_low": 0.0, "score_high": 0.0, "block": ""}],
            "log": "ok",
            "archive": b"",
            "record": {"engine": engine},
        }

    monkeypatch.setattr(docking, "dock", fake_dock)
    monkeypatch.setattr(docking, "require_engine", lambda name: {"binary": "vina", "version": "1"})

    ligands = [{"name": "good1", "sdf": b"a"}, {"name": "bad", "sdf": b"bad"},
               {"name": "good2", "sdf": b"c"}]
    summary, results = docking.batch_screen(
        b"receptor", ligands, {"center": [0, 0, 0], "size": [20, 20, 20]}
    )
    assert summary["n_complete"] == 2
    assert summary["n_failed"] == 1
    assert len(summary["failures"]) == 1
    assert summary["failures"][0]["name"] == "bad"
    assert "这个配体坏了" in summary["failures"][0]["reason"]
    assert len(summary["ranking"]) == 2
    assert summary["ranking"][0]["rank"] == 1
    assert "未被静默丢弃" in summary["note"]



def test_batch_ranks_by_the_best_score(monkeypatch):
    def fake_dock(receptor, ligand, settings, engine="vina", rf="pdb", lf="sdf"):
        score = {"a": -7.0, "b": -9.0}[ligand.decode()]
        return {
            "poses": [{"score_kcal_mol": score, "atoms": [], "score_low": 0.0,
                       "score_high": 0.0, "block": ""}],
            "log": "", "archive": b"", "record": {},
        }

    monkeypatch.setattr(docking, "dock", fake_dock)
    monkeypatch.setattr(docking, "require_engine", lambda name: {"binary": "vina", "version": "1"})
    summary, _ = docking.batch_screen(
        b"r",
        [{"name": "A", "sdf": b"a"}, {"name": "B", "sdf": b"b"}],
        {"center": [0, 0, 0], "size": [20, 20, 20]},
    )
    assert [r["name"] for r in summary["ranking"]] == ["B", "A"]
    assert summary["ranking"][0]["score_kcal_mol"] == pytest.approx(-9.0)


def test_batch_states_the_engine_and_its_limits(monkeypatch):
    def fake_dock(receptor, ligand, settings, engine="vina", rf="pdb", lf="sdf"):
        return {"poses": [{"score_kcal_mol": -8.0, "atoms": [], "score_low": 0.0,
                           "score_high": 0.0, "block": ""}],
                "log": "", "archive": b"", "record": {}}

    monkeypatch.setattr(docking, "dock", fake_dock)
    monkeypatch.setattr(docking, "require_engine", lambda name: {"binary": name, "version": "1"})
    summary, _ = docking.batch_screen(
        b"r", [{"name": "A", "sdf": b"a"}], {"center": [0, 0, 0], "size": [20, 20, 20]}
    )
    assert summary["engine"] == "vina"
    assert summary["concurrency"] == docking.MAX_BATCH_CONCURRENCY
    assert "不同引擎的分数不可互相比较" in summary["note"]


# -------------------------------------------------------------------- PLIP


def test_plip_reports_its_absence_instead_of_faking(tmp_path, monkeypatch):
    monkeypatch.setattr(docking, "resolve_plip", lambda: None)
    result = docking.plip_interactions(b"receptor", b"ligand", tmp_path)
    assert result["available"] is False
    assert "未安装 PLIP" in result["reason"]
    assert result["interactions"] == []
    assert "不伪造" in result["fallback"]


def test_plip_reports_a_failure_instead_of_faking(tmp_path, monkeypatch):
    monkeypatch.setattr(docking, "resolve_plip", lambda: "/usr/bin/plip")

    def fake_run(command, **kwargs):
        class Proc:
            returncode = 1
            stdout = "plip exploded"

        return Proc()

    monkeypatch.setattr(docking.subprocess, "run", fake_run)
    receptor = (
        "ATOM      1  N   MET A   1       0.000   0.000   0.000  1.00  0.00           N\n"
    )
    ligand = (
        "HETATM    1  C1  LIG     1       1.000   0.000   0.000  1.00  0.00           C\n"
    )
    result = docking.plip_interactions(receptor.encode(), ligand.encode(), tmp_path)
    assert result["available"] is False
    assert "退出码" in result["reason"]
    assert result["interactions"] == []
    assert "plip exploded" in result["log"]


def test_plip_refuses_inputs_that_hold_no_atoms(tmp_path, monkeypatch):
    """A file with no ATOM records is a caller bug, not "no interactions"."""
    monkeypatch.setattr(docking, "resolve_plip", lambda: "/usr/bin/plip")
    empty_receptor = docking.plip_interactions(
        b"HEADER    nothing here\n", b"ATOM      1  N   MET A   1       0.000   0.000   0.000\n", tmp_path
    )
    assert empty_receptor["available"] is False
    assert "没有 ATOM 记录" in empty_receptor["reason"]
    empty_ligand = docking.plip_interactions(
        b"ATOM      1  N   MET A   1       0.000   0.000   0.000\n", b"REMARK only\n", tmp_path
    )
    assert empty_ligand["available"] is False
    assert "没有原子记录" in empty_ligand["reason"]


def test_the_ligand_rewrite_keeps_the_coordinates_in_their_columns():
    """PDB coordinates start at column 31; a one-character slip moves the ligand."""
    source = (
        "HETATM    5  C1  QUE A 400     -26.730   4.750  11.084  1.00  0.00           C\n"
    )
    (line,) = docking._ligand_as_hetatm(source)
    assert line[:6] == "HETATM"
    assert line[17:20] == "LIG"
    assert line[21] == "Z"
    assert line[22:26] == "   1"
    assert float(line[30:38]) == -26.730
    assert float(line[38:46]) == 4.750
    assert float(line[46:54]) == 11.084
    assert line[76:78].strip() == "C"


def test_the_protein_keeps_atoms_and_drops_every_other_ligand():
    receptor = (
        "HEADER    KINASE\n"
        "ATOM      1  N   MET A   1       0.000   0.000   0.000\n"
        "HETATM    2  C1  QUE A 400       1.000   0.000   0.000\n"
        "HETATM    3  O   HOH A 501       2.000   0.000   0.000\n"
        "TER\n"
    )
    kept, dropped = docking._protein_only(receptor)
    assert kept == [
        "ATOM      1  N   MET A   1       0.000   0.000   0.000",
        "TER",
    ]
    assert dropped == 2, "the co-crystal ligand and the water are both HETATM"


def test_the_report_parser_reads_classes_and_distances():
    report = (
        "Created on 2026/12/03 using PLIP v3.0.1\n"
        "\n"
        "**Hydrophobic Interactions**\n"
        "+-------+---------+\n"
        "| RESNR | RESTYPE | DIST |\n"
        "+=======+=========+======+\n"
        "| 19    | LEU     | 3.69 |\n"
        "| 27    | VAL     | 3.91 |\n"
        "+-------+---------+------+\n"
        "\n"
        "**Hydrogen Bonds**\n"
        "| RESNR | RESTYPE | DIST_D-A |\n"
        "| 42    | LYS     | 2.81 |\n"
        "\n"
        "**Something New**\n"
        "| RESNR | RESTYPE |\n"
        "| 7     | GLY     |\n"
    )
    rows, unknown = docking._parse_plip_report(report)
    assert [row["type"] for row in rows] == [
        "hydrophobic", "hydrophobic", "hbond", "something new",
    ]
    assert rows[0]["dist"] == "3.69"
    assert rows[2]["dist_d-a"] == "2.81"
    assert unknown == ["something new"], "an unknown class is kept, not dropped"


@pytest.mark.skipif(not docking.resolve_plip(), reason="PLIP is not installed")
def test_plip_runs_for_real_on_a_small_complex():
    """A real PLIP run on a synthetic two-atom contact; skipped when absent."""
    receptor = "".join(
        f"ATOM  {i:5d}  CA  ALA A{i:4d}    {0.0:8.3f}{0.0:8.3f}{i * 3.8:8.3f}"
        "  1.00  0.00           C\n"
        for i in range(1, 12)
    )
    ligand = (
        "HETATM    1  C1  LIG     1       2.100   0.000   0.000  1.00  0.00           C\n"
        "HETATM    2  O1  LIG     1       2.900   1.400   0.000  1.00  0.00           O\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        result = docking.plip_interactions(
            receptor.encode(), ligand.encode(), folder
        )
        report = Path(folder) / "plip" / "complex_report.txt"
        assert report.is_file(), result.get("reason")
    assert result["available"] is True, result.get("reason")
    assert result["version"] == "3.0.1"
    assert result["ligand_label"] == "LIG:Z:1"
    assert result["receptor_hetatm_dropped"] == 0
    assert result["n_interactions"] == len(result["interactions"])


# ------------------------------------------------------------- with engines


@pytest.mark.skipif(not (HAS_VINA and HAS_OBABEL), reason="vina and obabel are required")
def test_vina_runs_a_real_search(tmp_path):
    """A real search against a synthetic receptor and ligand."""
    receptor = (
        "ATOM      1  N   MET A   1       0.000   0.000   0.000  1.00  0.00           N\n"
        "ATOM      2  C   MET A   1       2.000   0.000   0.000  1.00  0.00           C\n"
        "ATOM      3  C   MET A   1       4.000   0.000   0.000  1.00  0.00           C\n"
        "END\n"
    ).encode()
    ligand = (
        "ligand\n"
        "  YCG     0.0000    0.0000    0.0000  0.00  0.00  0.00  0.00  0.00  0.00  0.00  0.00\n"
        "  1.0000    1.0000    0.0000 C   0.000  0.000  0.000  0.00  0.00  0.00  0.00  0.00  0.00\n"
        "M  END\n"
        "$$$$\n"
    ).encode()
    settings = {"center": [1.0, 0.0, 0.0], "size": [20.0, 20.0, 20.0], "seed": 2026,
                "chain": "A"}
    result = docking.dock(receptor, ligand, settings, engine="vina")
    assert result["poses"]
    assert result["record"]["engine"] == "vina"
    assert result["record"]["engine_version"]
    assert "vina" in result["log"] or "Vina" in result["log"]


@pytest.mark.skipif(not HAS_SMINA, reason="smina is required")
def test_smina_runs_a_real_search(tmp_path):
    receptor = (
        "ATOM      1  N   MET A   1       0.000   0.000   0.000  1.00  0.00           N\n"
        "ATOM      2  C   MET A   1       2.000   0.000   0.000  1.00  0.00           C\n"
        "END\n"
    ).encode()
    ligand = (
        "ligand\n"
        "  YCG     0.0000    0.0000    0.0000  0.00  0.00  0.00  0.00  0.00  0.00  0.00  0.00\n"
        "  1.0000    1.0000    0.0000 C   0.000  0.000  0.000  0.00  0.00  0.00  0.00  0.00  0.00\n"
        "M  END\n"
        "$$$$\n"
    ).encode()
    settings = {"center": [0.0, 0.0, 0.0], "size": [20.0, 20.0, 20.0], "seed": 2026,
                "chain": "A"}
    result = docking.dock(receptor, ligand, settings, engine="smina")
    assert result["poses"]
    assert result["record"]["engine"] == "smina"
    assert "不同尺度" in result["record"]["engine_notes"]


# --------------------------------------------------------------- Open Babel


def test_obabel_is_resolved_from_the_active_environment():
    """A broken PATH shim must not be chosen over the environment's own binary."""
    import os

    from v3 import docking

    binary = docking.ensure_obabel()
    assert os.path.isfile(binary)
    assert binary.lower().endswith("obabel.exe") or binary.lower().endswith("obabel")
    head = os.environ["PATH"].split(os.pathsep)[0]
    assert head == os.path.dirname(binary)


def test_missing_obabel_fails_with_an_explanation(tmp_path, monkeypatch):
    from v3 import docking

    monkeypatch.setattr(docking.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(docking.shutil, "which", lambda name: None)
    with pytest.raises(docking.DockingError, match="obabel"):
        docking.ensure_obabel()
