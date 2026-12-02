"""KNIME export: types inferred from the archived values, not declared by hand."""

import json

import pytest

from v3 import knime


def _csv(text):
    return {"tables/t.csv": text.encode("utf-8")}


def test_integer_float_boolean_and_string_columns_are_distinguished():
    raw = (
        "id,score,flag,label\n"
        "0001,0.95,true,EGFR\n"
        "0002,-1,false,MET\n"
    ).encode("utf-8")
    described = knime.describe_table(raw)
    types = {column["name"]: column["type"] for column in described["columns"]}
    assert types == {"id": "long", "score": "double", "flag": "boolean", "label": "string"}
    assert described["rows"] == 2


def test_leading_zero_ids_stay_long_but_the_reason_is_recorded():
    """A zero-padded id parses as an integer; the README tells the user to set it to String."""
    raw = b"chembl_id\n0001\n0002\n"
    column = knime.describe_table(raw)["columns"][0]
    assert column["type"] == "long"
    assert "整数" in column["reason"]


def test_missing_values_are_counted_not_filled():
    raw = b"value\n1.5\n\n2.5\n"
    column = knime.describe_table(raw)["columns"][0]
    assert column["type"] == "double"
    assert column["missing"] == 1


def test_mixed_values_fall_back_to_string():
    raw = b"mixed\n1.5\nnot-a-number\n"
    column = knime.describe_table(raw)["columns"][0]
    assert column["type"] == "string"
    assert "非数值" in column["reason"]


def test_empty_column_is_string():
    raw = b"empty\n\n\n"
    column = knime.describe_table(raw)["columns"][0]
    assert column["type"] == "string"
    assert column["missing"] == 2


def test_bundle_is_deterministic_and_carries_the_inference_rule():
    outs = _csv("a,b\n1,2.5\n")
    first = knime.bundle(outs)
    second = knime.bundle(outs)
    assert first == second
    document = json.loads(first["knime/columns.json"])
    assert document["schema"] == knime.SCHEMA
    assert "推断" in document["inference"]
    assert document["tables"]["t"]["csv"] == "tables/t.csv"
    assert "CSV Reader" in first["knime/README.md"].decode("utf-8")


def test_a_route_without_tables_gets_an_explanation_instead_of_an_empty_schema():
    produced = knime.attach({"summary.json": b"{}"})
    assert set(produced) == {"knime/README.md"}
    assert "未生成列定义" in produced["knime/README.md"].decode("utf-8")


def test_malformed_table_is_reported():
    with pytest.raises(knime.KnimeError):
        knime.describe_table(b"")
