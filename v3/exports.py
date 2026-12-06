"""Word and Excel exports of what the archive already contains.

These are *views*, not new results: the docx is assembled from `summary.json`,
`report.md` and the archived CSV tables, and the xlsx is those tables with one
sheet each. Nothing here computes anything, so an export cannot disagree with
the numbers it presents.

Two rules:

* **missing libraries are reported, not hidden.** If `python-docx` or
  `openpyxl` is unavailable, the export is skipped and a small text member says
  which library is missing and how to install it. An archive that silently has
  no Word file is worse than one that says why;
* **exports are bounded.** A table is truncated at `MAX_ROWS` and `MAX_COLS`
  with a note in the cell below it, because an archive member has a size limit
  and a "complete" spreadsheet that blew the limit would lose the whole archive.

The bytes are deterministic for the same inputs: no timestamps, no random ids.
"""

import io
import re
import zipfile
from datetime import datetime, timezone

import pandas as pd

#: One sheet may not exceed these; the remainder is noted in the file.
MAX_ROWS = 200
MAX_COLS = 30

#: How many archived tables are exported.
MAX_TABLES = 12

#: A cell is truncated to this many characters.
MAX_CELL = 500

INSTALL_HINT = "pip install python-docx openpyxl 或 conda install -c conda-forge python-docx openpyxl"


def available() -> dict:
    """Which export libraries are importable."""
    found = {}
    try:
        import docx  # noqa: F401

        found["docx"] = True
    except ImportError:
        found["docx"] = False
    try:
        import openpyxl  # noqa: F401

        found["openpyxl"] = True
    except ImportError:
        found["openpyxl"] = False
    return found


def _cell(value) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "…"


def _tables(outputs: dict) -> dict:
    """The archived CSV tables, parsed, in a stable order."""
    found = {}
    for name, raw in sorted(outputs.items()):
        if not name.startswith("tables/") or not name.endswith(".csv"):
            continue
        try:
            frame = pd.read_csv(io.BytesIO(raw))
        except Exception:  # an unparsable table is skipped, not invented
            continue
        found[name] = frame
        if len(found) >= MAX_TABLES:
            break
    return found


#: Both Office formats stamp their core properties with the wall clock, which
#: would make two exports of identical results differ. They are pinned to a fixed
#: instant so "byte-stable export" is a fact and not a hope.
FIXED_STAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)
FIXED_AUTHOR = "ycg-research"

#: ZIP entry timestamps are also wall-clock by default in both writers, so the
#: package is rewritten with a fixed stamp after saving.
ZIP_STAMP = (1980, 1, 1, 0, 0, 0)


W3CDTF = "2026-01-01T00:00:00Z"


def _pin_core_xml(data: bytes) -> bytes:
    """Overwrite the W3CDTF stamps openpyxl/docx write at save time."""
    text = data.decode("utf-8")
    for tag in ("dcterms:created", "dcterms:modified"):
        text = re.sub(
            rf"(<{tag}[^>]*>)[^<]*(</{tag}>)", rf"\g<1>{W3CDTF}\g<2>", text
        )
    return text.encode("utf-8")


def _normalize_zip(raw: bytes) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(raw))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.endswith("docProps/core.xml"):
                data = _pin_core_xml(data)
            fresh = zipfile.ZipInfo(info.filename, date_time=ZIP_STAMP)
            fresh.compress_type = zipfile.ZIP_DEFLATED
            fresh.external_attr = info.external_attr
            target.writestr(fresh, data)
    return buffer.getvalue()


def _pin_docx(document):
    properties = document.core_properties
    properties.created = FIXED_STAMP
    properties.modified = FIXED_STAMP
    properties.last_printed = FIXED_STAMP
    properties.author = FIXED_AUTHOR
    properties.last_modified_by = FIXED_AUTHOR
    properties.revision = 1
    properties.title = "药尘光 V3.0 研究结果（自动生成）"
    return document


def docx_bytes(summary: dict, report: str, tables: dict) -> bytes:
    """Assemble one Word document from the summary, the report and the tables."""
    from docx import Document

    document = _pin_docx(Document())
    route = summary.get("route", "研究")
    document.add_heading(f"药尘光 V3.0 · {route} 研究结果", level=1)
    document.add_paragraph(
        "本文档由归档结果自动生成，是待作者审核的研究初稿。"
        "其中的数值与归档的 summary.json、tables/*.csv 同源，未做任何再计算。"
    )

    document.add_heading("一、结果摘要", level=2)
    scalar = {
        key: value
        for key, value in summary.items()
        if isinstance(value, (str, int, float, bool)) and value is not None
    }
    if scalar:
        table = document.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.rows[0].cells[0].text = "字段"
        table.rows[0].cells[1].text = "取值"
        for key in sorted(scalar):
            row = table.add_row().cells
            row[0].text = key
            row[1].text = _cell(scalar[key])

    document.add_heading("二、方法记录", level=2)
    for line in report.splitlines():
        text = line.strip()
        if not text:
            continue
        if text.startswith("#"):
            document.add_heading(text.lstrip("# ").strip(), level=3)
        elif text.startswith(("**", "-", "|")):
            document.add_paragraph(text.strip("*"))
        else:
            document.add_paragraph(text)

    document.add_heading("三、结果表", level=2)
    for name, frame in tables.items():
        document.add_heading(name.split("/")[-1], level=3)
        shown = frame.head(MAX_ROWS).iloc[:, :MAX_COLS]
        grid = document.add_table(rows=1, cols=len(shown.columns))
        grid.style = "Table Grid"
        for index, column in enumerate(shown.columns):
            grid.rows[0].cells[index].text = str(column)
        for _, record in shown.iterrows():
            cells = grid.add_row().cells
            for index, value in enumerate(record.tolist()):
                cells[index].text = _cell(value)
        if len(frame) > MAX_ROWS or frame.shape[1] > MAX_COLS:
            document.add_paragraph(
                f"表 {name} 共 {len(frame)} 行 {frame.shape[1]} 列，"
                f"此处截取前 {MAX_ROWS} 行、{MAX_COLS} 列；完整数据见归档中的同名 CSV。"
            )

    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_zip(buffer.getvalue())


def xlsx_bytes(tables: dict, summary: dict | None = None) -> bytes:
    """One sheet per archived table, numbers kept as numbers.

    A route with no CSV tables (the target dossier is a JSON record) would
    otherwise export a single empty sheet. In that case the summary's scalar
    fields become the sheet, so the workbook still carries the result.
    """
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.properties.created = FIXED_STAMP
    workbook.properties.modified = FIXED_STAMP
    workbook.properties.creator = FIXED_AUTHOR
    workbook.properties.lastModifiedBy = FIXED_AUTHOR
    workbook.remove(workbook.active)
    for name, frame in tables.items():
        stem = name.split("/")[-1].removesuffix(".csv")[:31] or "sheet"
        sheet = workbook.create_sheet(stem)
        shown = frame.head(MAX_ROWS).iloc[:, :MAX_COLS]
        sheet.append([str(column) for column in shown.columns])
        for record in shown.itertuples(index=False):
            sheet.append([value if isinstance(value, (int, float, str)) else str(value)
                          for value in record])
        sheet.freeze_panes = "A2"
        if len(frame) > MAX_ROWS or frame.shape[1] > MAX_COLS:
            sheet.cell(row=len(shown) + 3, column=1).value = (
                f"共 {len(frame)} 行 {frame.shape[1]} 列，已截取前 {MAX_ROWS} 行、{MAX_COLS} 列"
            )
    if not workbook.sheetnames:
        sheet = workbook.create_sheet("summary")
        sheet.append(["字段", "取值"])
        for key in sorted((summary or {})):
            value = (summary or {})[key]
            if isinstance(value, (str, int, float, bool)):
                sheet.append([key, _cell(value)])
        sheet.freeze_panes = "A2"
        if sheet.max_row == 1:
            sheet.append(["说明", "本次没有可导出的表格，也没有标量摘要"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return _normalize_zip(buffer.getvalue())


def attach(outputs: dict, summary: dict) -> dict:
    """Return {archive_member: bytes} for the exports this result supports.

    Never raises: an export that cannot be produced must not fail a study. When
    a library is missing, the returned member says so instead of the archive
    quietly lacking a Word file.
    """
    library = available()
    missing = sorted(name for name, ok in library.items() if not ok)
    if missing:
        return {
            "export-unavailable.txt": (
                "未生成 Word/Excel 导出：缺少 "
                + "、".join(missing)
                + "。安装："
                + INSTALL_HINT
                + "\n归档中的 summary.json、report.md 与 tables/*.csv 不受影响。\n"
            ).encode("utf-8")
        }
    report = ""
    raw = outputs.get("report.md")
    if raw:
        report = raw.decode("utf-8", errors="replace")
    tables = _tables(outputs)
    produced = {}
    try:
        produced["report.docx"] = docx_bytes(summary, report, tables)
    except Exception as exc:  # a renderer failure is reported, not disguised
        produced["export-unavailable.txt"] = (
            f"Word 导出失败：{type(exc).__name__}: {exc}\n"
            "归档中的 summary.json、report.md 与 tables/*.csv 不受影响。\n"
        ).encode("utf-8")
    try:
        produced["tables.xlsx"] = xlsx_bytes(tables, summary)
    except Exception as exc:
        note = produced.get("export-unavailable.txt", b"")
        produced["export-unavailable.txt"] = note + (
            f"Excel 导出失败：{type(exc).__name__}: {exc}\n"
        ).encode("utf-8")
    return produced
