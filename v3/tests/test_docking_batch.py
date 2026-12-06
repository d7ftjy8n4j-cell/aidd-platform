"""Batch docking: parsing, box validation, honest accounting of failures."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from v3 import docking
from v3 import docking_batch as db
from v3.science import encoded

RECEPTOR = (
    "ATOM      1  N   ALA A   1      10.000  20.000  30.000  1.00 20.00           N\n"
    "ATOM      2  CA  ALA A   1      11.000  20.000  30.000  1.00 20.00           C\n"
    "ATOM      3  CB  ALA A   1      12.000  21.000  30.000  1.00 20.00           C\n"
    "HETATM    4  O   HOH A 201      13.000  22.000  30.000  1.00 20.00           O\n"
).encode()


def _mol_block(name, flat=False):
    """A real MolBlock from RDKit; `flat` collapses every z so the record is 2D."""
    from rdkit import Chem
    from rdkit.Chem import AllChem

    mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    AllChem.EmbedMolecule(mol, randomSeed=11)
    conf = mol.GetConformer()
    if flat:
        for index in range(mol.GetNumAtoms()):
            point = conf.GetAtomPosition(index)
            conf.SetAtomPosition(index, (point.x, point.y, 0.0))
    mol.SetProp("_Name", name)
    return Chem.MolToMolBlock(mol)


def _sdf(records):
    return "".join(block + "\n$$$$\n" for block in records).encode()


# -------------------------------------------------------------------- parsing


def test_receptor_counts_atoms_chains_and_residues():
    detail = db.validate_receptor(RECEPTOR)
    assert detail == {"atoms": 4, "chains": ["A"], "residues": 2}


@pytest.mark.parametrize("raw", [b"", b"HEADER nothing here\n", b"REMARK only\n"])
def test_receptor_without_atoms_is_refused(raw):
    with pytest.raises(db.BatchDockingError, match="ATOM"):
        db.validate_receptor(raw)


def test_flat_sdf_record_is_refused_not_docked():
    """A 2D conformer has no depth; docking it would produce a meaningless pose."""
    raw = _sdf([_mol_block("flat", flat=True)])
    records, failures = db._from_sdf(raw)
    assert records == []
    assert failures[0]["ligand"] == "flat"
    assert "三维坐标" in failures[0]["reason"]


def test_three_dimensional_sdf_is_accepted():
    raw = _sdf([_mol_block("ester")])
    records, failures = db._from_sdf(raw)
    assert not failures
    assert records[0]["name"] == "ester"
    assert records[0]["sdf"].startswith(b"ester")


def test_unparseable_sdf_record_is_reported_with_its_name():
    raw = _sdf(["broken\n  fixture\nends\n"]) .replace(b"ends", b"ends")
    records, failures = db._from_sdf(raw)
    assert records == []
    assert failures and failures[0]["ligand"] == "broken"


def test_smiles_library_embeds_three_dimensions_and_names_entries():
    raw = b"CCO,ethanol\nnot-a-smiles,bad\nCCC\n"
    records, failures = db._from_smiles(raw, seed=7)
    assert [r["name"] for r in records] == ["ethanol", "ligand-003"]
    assert failures[0] == {"ligand": "bad", "reason": "SMILES 无法解析"}
    # The generated block really carries a third dimension.
    _records, _failures = db._from_sdf(records[0]["sdf"] + b"\n$$$$\n")
    assert _records, "embedded molecule should survive an SDF round-trip"


def test_validate_ligands_refuses_an_empty_library():
    with pytest.raises(db.BatchDockingError, match="没有可用分子"):
        db.validate_ligands(b"\n\n", "smiles", 42)


def test_unknown_library_format_is_refused():
    with pytest.raises(db.BatchDockingError, match="格式"):
        db.parse_ligands(b"CCO\n", "mol2", 42)


# ------------------------------------------------------------------ options


def test_box_is_required_because_the_platform_does_not_guess_a_pocket():
    with pytest.raises(db.BatchDockingError, match="center"):
        db.options_from({"size": [20, 20, 20]})


@pytest.mark.parametrize(
    "options",
    [
        {"center": [0, 0], "size": [20, 20, 20]},
        {"center": [0, 0, 0], "size": [0, 20, 20]},
        {"center": [0, 0, 0], "size": [20, 20, 41]},
        {"center": [0, 0, "x"], "size": [20, 20, 20]},
        {"center": [0, 0, 0], "size": [20, 20, 20], "engine": "glide"},
        {"center": [0, 0, 0], "size": [20, 20, 20], "seed": -1},
        {"center": [0, 0, 0], "size": [20, 20, 20], "seed": True},
        {"center": [0, 0, 0], "size": [20, 20, 20], "max_ligands": 0},
        {"center": [0, 0, 0], "size": [20, 20, 20], "max_ligands": docking.MAX_BATCH + 1},
        {"center": [0, 0, 0], "size": [20, 20, 20], "temperature": 300},
    ],
)
def test_invalid_options_are_refused(options):
    with pytest.raises(db.BatchDockingError):
        db.options_from(options)


def test_valid_options_are_normalised_to_floats():
    center, size, engine, seed, limit, chain = db.options_from(
        {"center": [1, 2, 3], "size": [20, 20, 20]})
    assert center == [1.0, 2.0, 3.0] and size == [20.0, 20.0, 20.0]
    assert (engine, seed, limit, chain) == ("vina", 42, db.DEFAULT_LIMIT, None)


def test_a_multi_chain_receptor_requires_an_explicit_chain(monkeypatch):
    """The platform does not guess which chain the researcher meant."""
    two_chains = RECEPTOR + b"ATOM      5  CA  GLY B   1      14.000  22.000  30.000  1.00 20.00           C\n"
    state = _state()
    state["sources"]["receptor.pdb"] = (two_chains, {"sha256": "a" * 64})
    monkeypatch.setattr(docking, "available_engines", lambda: {"vina"})
    with pytest.raises(db.BatchDockingError, match="多个链"):
        db.analyze(state, {"center": [10, 20, 30], "size": [20, 20, 20]},
                   lambda _: None, encoded, {})


# --------------------------------------------------------------- run wiring


def _state(ligands=None):
    raw = _sdf(ligands or [_mol_block("a"), _mol_block("b")])
    return {
        "sources": {
            "receptor.pdb": (RECEPTOR, {"sha256": "a" * 64, "url": "upload:receptor.pdb"}),
            "ligands.sdf": (raw, {"sha256": "b" * 64, "params": {"format": "sdf"}}),
        }
    }


def _fake_batch(monkeypatch, scores=(-7.5, -6.0), failing=False):
    def fake(receptor, ligands, settings, engine="vina", **kwargs):
        results = []
        for item, score in zip(ligands, scores):
            if failing:
                results.append({"name": item["name"], "status": "failed", "reason": "BoxError: 盒内无原子"})
                continue
            buf = BytesIO()
            with ZipFile(buf, "w") as z:
                z.writestr("poses.pdbqt", "MODEL 1\nENDMDL\n")
                z.writestr("run.json", '{"engine_version": "1.2.5"}')
                z.writestr("run.log", "log")
            results.append({
                "name": item["name"], "status": "complete",
                "best_score_kcal_mol": score, "n_poses": 1,
                "log": "log", "record": {"engine_version": "1.2.5"},
                "archive": buf.getvalue(),
            })
        complete = sorted(
            (r for r in results if r["status"] == "complete"),
            key=lambda r: r["best_score_kcal_mol"],
        )
        summary = {
            "engine": engine,
            "n_ligands": len(ligands),
            "n_complete": len(complete),
            "n_failed": len(ligands) - len(complete),
            "concurrency": 2,
            "ranking": [
                {"rank": i + 1, "name": r["name"], "score_kcal_mol": r["best_score_kcal_mol"]}
                for i, r in enumerate(complete)
            ],
            "failures": [
                {"name": r["name"], "reason": r["reason"]}
                for r in results if r["status"] == "failed"
            ],
            "note": "fixture",
        }
        return summary, results

    monkeypatch.setattr(docking, "batch_screen", fake)
    monkeypatch.setattr(docking, "available_engines", lambda: {"vina"})


def test_a_real_shaped_run_accounts_for_every_ligand(monkeypatch):
    _fake_batch(monkeypatch)
    captures = {}
    out = db.analyze(
        _state(), {"center": [10, 20, 30], "size": [20, 20, 20]},
        lambda _: None, encoded, captures,
    )
    summary = __import__("json").loads(out["summary.json"])
    assert summary["route"] == "docking_batch"
    assert (summary["n_complete"], summary["n_failed"]) == (2, 0)
    assert summary["engine_version"] == "1.2.5"
    assert [r["name"] for r in summary["ranking"]] == ["a", "b"]  # sorted by score
    assert "docking/best-poses.pdbqt" in out
    assert "handoff.json" in out and "tables/docking_batch.csv" in out
    # Captures carry the run record; outputs stay free of clocks.
    assert set(captures) == {"native/best-run.json", "native/best-run.log"}
    assert "completed_utc" not in out["summary.json"].decode()


def test_failures_are_listed_not_dropped(monkeypatch):
    _fake_batch(monkeypatch, failing=True)
    out = db.analyze(
        _state(), {"center": [10, 20, 30], "size": [20, 20, 20]},
        lambda _: None, encoded, {},
    )
    summary = __import__("json").loads(out["summary.json"])
    assert summary["n_complete"] == 0 and summary["n_failed"] == 2
    assert len(summary["failures"]) == 2
    assert "docking/best-poses.pdbqt" not in out
    # With no successful pose there is no binding proposition to hand off; the
    # failure itself becomes the only falsifiable statement.
    handoff = __import__("json").loads(out["handoff.json"])
    assert [p["id"] for p in handoff["propositions"]] == ["H3"]
    assert "失败" in handoff["propositions"][0]["statement"]


def test_preparation_failures_and_cap_appear_in_the_table(monkeypatch):
    _fake_batch(monkeypatch, scores=(-7.5,))
    ligands = [_mol_block("ok"), _mol_block("flat", flat=True)]
    out = db.analyze(
        _state(ligands), {"center": [10, 20, 30], "size": [20, 20, 20], "max_ligands": 1},
        lambda _: None, encoded, {},
    )
    summary = __import__("json").loads(out["summary.json"])
    assert summary["preparation_rejected"] == 1
    assert summary["ligands_docked"] == 1
    assert summary["not_docked_due_to_cap"] == 0
    table = out["tables/docking_batch.csv"].decode()
    assert "rejected_at_preparation" in table and "flat" in table


def test_missing_engine_fails_instead_of_switching(monkeypatch):
    monkeypatch.setattr(docking, "available_engines", lambda: set())
    with pytest.raises(db.BatchDockingError, match="未安装对接引擎"):
        db.analyze(_state(), {"center": [10, 20, 30], "size": [20, 20, 20]},
                   lambda _: None, encoded, {})


def test_without_a_ligand_library_the_run_refuses():
    state = {"sources": {"receptor.pdb": (RECEPTOR, {"sha256": "a" * 64})}}
    with pytest.raises(db.BatchDockingError, match="配体库"):
        db.analyze(state, {"center": [10, 20, 30], "size": [20, 20, 20]},
                   lambda _: None, encoded, {})


def test_the_route_is_accepted_by_the_plan_schema():
    """A route the API rejects at plan time can never be reviewed."""
    from v3.planner import Plan

    plan = Plan(route="docking_batch", rationale="批量对接自定义受体与配体库")
    assert plan.route == "docking_batch"


def test_the_route_is_registered_everywhere_it_matters():
    from v3 import handoff, science

    assert "docking_batch" in science.ROUTES
    assert "docking_batch" in handoff.ROUTES
