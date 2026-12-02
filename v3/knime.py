"""KNIME-compatible export: the archived tables plus an explicit column schema.

KNIME reads CSV through its CSV Reader node, but it needs to know which columns
are identifiers (strings, keep leading zeros) and which are numbers (so statistics
nodes work). Guessing that in the GUI is where exported tables usually go wrong.

So every archive carries:

    knime/columns.json   one entry per archived table, with inferred column types
    knime/README.md      how to import, and which inference rule was applied

The types are **inferred from the archived values**, not declared by hand: a
column is ``long`` only when every non-empty value parses as an integer, ``double``
when every non-empty value parses as a finite float, ``boolean`` for true/false,
otherwise ``string``. A column with missing values keeps its type and says how
many were missing, because "0 missing" and "some missing" behave differently in
KNIME's statistics nodes.

These are views: they are written as captures, so an archive's byte-for-byte
recompute does not depend on them.
"""

import csv
import io
import json
import math

SCHEMA = "ycg-knime/1"
DELIMITER = ","

README = """# KNIME 导入说明

本目录由药尘光 V3.0 自动生成，用于把归档表格带进 KNIME。

## 文件

- `columns.json`：每张表的列名与推断类型（`string` / `long` / `double` / `boolean`），
  以及每列的缺失值数量。
- 同名的 `tables/*.csv` 仍在归档根目录下，本目录不复制数据。

## 导入步骤

1. 用 **CSV Reader** 节点读取 `tables/<name>.csv`；
2. 分隔符 `,`，引号 `"`，编码 `UTF-8`，首行为列名；
3. 在 *Spec* 页签里按 `columns.json` 设置列类型。ID 列（ChEMBL/UniProt/PDB/基因符号等）
   一律设为 `String`，否则前导零与混合 ID 会被数字节点改形；
4. 若某列在 `columns.json` 里被标为 `string` 但看起来是数字，通常因为它含有空值与非数字
   混排；这类列按字符串处理最安全，需要数值时请先在 KNIME 里用 *String to Number* 显式转换。

## 注意

- 类型是**从归档值推断**的，不是人工声明的；推断规则写在 `columns.json` 的 `inference` 字段里。
- 缺失值不会被填充：`missing` 只报告数量。
"""


class KnimeError(ValueError):
    """Raised when the tables cannot be described (malformed CSV, no tables)."""


def _is_int(text):
    try:
        int(text)
    except (TypeError, ValueError):
        return False
    return True


def _is_float(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return False
    return math.isfinite(value)


def infer_column(values):
    """Infer one column's KNIME type from its non-empty string values."""
    present = [value for value in values if value is not None and str(value).strip() != ""]
    missing = len(values) - len(present)
    if not present:
        return {"type": "string", "missing": missing, "reason": "整列为空，按字符串导出"}
    lowered = {value.strip().lower() for value in present}
    if lowered <= {"true", "false"}:
        return {"type": "boolean", "missing": missing, "reason": "全部为 true/false"}
    if all(_is_int(value) for value in present):
        return {"type": "long", "missing": missing, "reason": "全部为整数"}
    if all(_is_float(value) for value in present):
        return {"type": "double", "missing": missing, "reason": "全部为有限浮点数"}
    return {
        "type": "string",
        "missing": missing,
        "reason": "含非数值内容（ID、单位或混合格式），按字符串保留原样",
    }


def describe_table(raw):
    """Describe one archived CSV (bytes) as a list of columns."""
    text = raw.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=DELIMITER)
    rows = list(reader)
    if not rows:
        raise KnimeError("表格为空")
    header, body = rows[0], rows[1:]
    columns = []
    for index, name in enumerate(header):
        values = [row[index] if index < len(row) else "" for row in body]
        described = infer_column(values)
        columns.append({"name": name, **described})
    return {"rows": len(body), "columns": columns}


def bundle(outputs):
    """Build the two KNIME members from a route's archived outputs."""
    tables = {
        name[len("tables/"):-len(".csv")]: raw
        for name, raw in outputs.items()
        if name.startswith("tables/") and name.endswith(".csv")
    }
    if not tables:
        raise KnimeError("该路线没有 CSV 表格，无法生成 KNIME 列定义")
    document = {
        "schema": SCHEMA,
        "delimiter": DELIMITER,
        "encoding": "UTF-8",
        "inference": (
            "按归档值推断：全整数 → long；全有限浮点 → double；全 true/false → boolean；"
            "其余 → string；missing 只计数，不填充"
        ),
        "tables": {
            name: {
                "csv": f"tables/{name}.csv",
                **describe_table(raw),
            }
            for name, raw in sorted(tables.items())
        },
    }
    return {
        "knime/columns.json": (
            json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8"),
        "knime/README.md": README.encode("utf-8"),
    }


def attach(outputs):
    """Return the KNIME members, or a single explanation when there is nothing to export."""
    try:
        return bundle(outputs)
    except KnimeError as exc:
        return {"knime/README.md": f"未生成列定义：{exc}\n".encode("utf-8")}
