"""Word and Excel exports, and the trajectory figures that feed them.

The exports are asserted by re-opening them with the same libraries a reviewer
would use — a non-empty blob proves nothing about whether the document is
readable or whether it contains the numbers.
"""

import io
import json

import pandas as pd
import pytest

from v3 import exports, figures_md


def csv_bytes(rows, columns):
    buffer = io.StringIO()
    buffer.write(",".join(columns) + "\n")
    for row in rows:
        buffer.write(",".join(str(value) for value in row) + "\n")
    return buffer.getvalue().encode()


def outputs(tables=None, report="# 结果\n\n正文一句话。"):
    body = {"report.md": report.encode("utf-8")}
    body.update(tables or {})
    return body


# ---------------------------------------------------------------- exports


def test_both_documents_are_produced_and_openable():
    out = outputs({"tables/observables.csv": csv_bytes([("a", 1.5)], ["name", "value"])})
    summary = {"route": "md", "n_particles": 100}
    produced = exports.attach(out, summary)
    assert "report.docx" in produced and "tables.xlsx" in produced

    from docx import Document
    from openpyxl import load_workbook

    document = Document(io.BytesIO(produced["report.docx"]))
    assert any("研究结果" in p.text for p in document.paragraphs)
    assert document.tables, "the summary should be rendered as a table"

    book = load_workbook(io.BytesIO(produced["tables.xlsx"]))
    assert "observables" in book.sheetnames


def test_a_missing_library_is_named_instead_of_producing_nothing(monkeypatch):
    monkeypatch.setattr(exports, "available", lambda: {"docx": False, "openpyxl": True})
    produced = exports.attach(outputs(), {"route": "target"})
    assert set(produced) == {"export-unavailable.txt"}
    note = produced["export-unavailable.txt"].decode()
    assert "docx" in note
    assert "python-docx" in note
    assert "不受影响" in note


def test_a_route_without_tables_still_exports_its_summary():
    from openpyxl import load_workbook

    produced = exports.attach(outputs(), {"route": "target", "reference": "CHEMBL50"})
    book = load_workbook(io.BytesIO(produced["tables.xlsx"]))
    assert book.sheetnames == ["summary"]
    sheet = book["summary"]
    values = {row[0].value: row[1].value for row in sheet.iter_rows(min_row=2)}
    assert values["route"] == "target"
    assert values["reference"] == "CHEMBL50"


def test_a_large_table_is_truncated_with_a_note_not_dropped():
    from openpyxl import load_workbook

    rows = [(index, float(index)) for index in range(exports.MAX_ROWS + 50)]
    out = outputs({"tables/big.csv": csv_bytes(rows, ["index", "value"])})
    produced = exports.attach(out, {"route": "screen"})
    book = load_workbook(io.BytesIO(produced["tables.xlsx"]))
    sheet = book["big"]
    assert sheet.max_row <= exports.MAX_ROWS + 3
    last = sheet.cell(row=sheet.max_row, column=1).value
    assert "已截取" in str(last)


def test_the_word_document_reports_the_truncation_too():
    from docx import Document

    rows = [(index,) for index in range(exports.MAX_ROWS + 5)]
    out = outputs({"tables/big.csv": csv_bytes(rows, ["index"])})
    produced = exports.attach(out, {"route": "screen"})
    text = "\n".join(p.text for p in Document(io.BytesIO(produced["report.docx"])).paragraphs)
    assert "完整数据见归档" in text


def test_an_unparsable_table_is_skipped_rather_than_invented(monkeypatch):
    """pandas is tolerant, so the guard is exercised where it lives."""
    from openpyxl import load_workbook

    def refuse(*_args, **_kwargs):
        raise ValueError("cannot parse")

    monkeypatch.setattr(exports.pd, "read_csv", refuse)
    out = outputs({"tables/broken.csv": b"not,a,table"})
    produced = exports.attach(out, {"route": "screen"})
    book = load_workbook(io.BytesIO(produced["tables.xlsx"]))
    assert book.sheetnames == ["summary"]
    assert "broken" not in book.sheetnames

    out = outputs({"tables/broken.csv": b"\x00\x01not,a,table\x00"})
    produced = exports.attach(out, {"route": "screen"})
    book = load_workbook(io.BytesIO(produced["tables.xlsx"]))
    assert book.sheetnames == ["summary"]


def test_the_export_is_deterministic():
    """Two exports of the same results must match, even a second apart.

    Both Office formats stamp core properties with the wall clock by default; the
    sleep is what makes this test catch that (it previously passed only because
    both calls landed in the same second).
    """
    import time

    out = outputs({"tables/t.csv": csv_bytes([("a", 1)], ["k", "v"])})
    first = exports.attach(out, {"route": "md", "n": 1})
    time.sleep(1.2)
    second = exports.attach(out, {"route": "md", "n": 1})
    assert first["tables.xlsx"] == second["tables.xlsx"]
    assert first["report.docx"] == second["report.docx"]


# ---------------------------------------------------------------- figures


def frames_csv(rows):
    return csv_bytes(rows, ["time_ps", "backbone_rmsd_nm",
                            "radius_of_gyration_nm", "potential_energy_kj_per_mol"])


def test_the_trajectory_figure_is_produced_in_four_formats():
    out = {"tables/frames.csv": frames_csv([(0.5, 0.01, 0.99, -100.0),
                                            (1.0, 0.02, 0.99, -101.0)])}
    produced = figures_md.trajectory_curves(out)
    assert {name.rsplit(".", 1)[-1] for name in produced} == {"svg", "pdf", "tiff", "png"}
    assert all(name.startswith("figures/md-trajectory.") for name in produced)


def test_one_frame_is_not_drawn_as_a_trajectory():
    """A single point would suggest a trend that was never sampled."""
    out = {"tables/frames.csv": frames_csv([(0.5, 0.01, 0.99, -100.0)])}
    assert figures_md.trajectory_curves(out) == {}


def test_a_missing_table_draws_nothing_instead_of_failing():
    assert figures_md.trajectory_curves({}) == {}
    assert figures_md.rmsf_profile({}) == {}


def test_the_rmsf_figure_needs_residues():
    empty = csv_bytes([], ["residue", "rmsf_nm"])
    assert figures_md.rmsf_profile({"tables/rmsf.csv": empty}) == {}
    rows = [(f"A:{index}:ALA", 0.01 * index) for index in range(1, 6)]
    produced = figures_md.rmsf_profile({"tables/rmsf.csv": csv_bytes(rows, ["residue", "rmsf_nm"])})
    assert "figures/md-rmsf.svg" in produced


def test_the_figures_do_not_plot_the_composition_bound_as_a_curve():
    """SASA depends only on composition here, so a time series would be flat."""
    source = figures_md.__doc__ or ""
    joined = " ".join(series[0] for series in figures_md.SERIES)
    assert "sasa" not in joined
    assert "sasa_upper_bound_nm2" not in json.dumps(
        [list(item) for item in figures_md.SERIES]
    )
