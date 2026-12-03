"""Index a finished archive so a reader can pick a figure, a table or a document.

The output centre has one rule, the same one the figures themselves follow: it
shows what the archive actually contains. Nothing is added, nothing is renamed
into something it is not, and a missing figure stays missing.

An archive is a zip of pre-computed members, so this module never recomputes a
number. It walks the member list, groups the members by what they are for, and
reports sizes and row counts so a reader can tell a 4-row table from a 1600-row
one before downloading it.
"""

import csv
import io
from pathlib import PurePosixPath
from zipfile import ZipFile

SCHEMA = "ycg.archive-index.v1"

#: Figure formats, in the order a reader is most likely to want them. SVG first
#: because a paper needs vector art; TIFF last because it is the largest.
FIGURE_ORDER = ("svg", "png", "pdf", "tiff")

#: Rows counted per table. Beyond this the count is a lower bound and says so.
ROW_COUNT_CAP = 200000
#: Bytes read per table when counting rows, so one huge CSV cannot stall a page.
ROW_COUNT_BYTES = 8 * 1024 * 1024


def _safe_member(name):
    """Reject anything that is not a plain relative path inside the archive."""
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("..", "") for part in path.parts):
        raise ValueError(f"归档成员路径不合法：{name!r}")
    return name


def _count_rows(zf, name):
    """Count data rows of a CSV member, or return None when it cannot be counted.

    None means "not counted", never zero: a table that failed to parse must not
    look like an empty table.
    """
    try:
        with zf.open(name) as handle:
            raw = handle.read(ROW_COUNT_BYTES)
    except (KeyError, OSError):
        return None
    truncated = len(raw) >= ROW_COUNT_BYTES
    text = raw.decode("utf-8-sig", errors="replace")
    if truncated:
        text = text.rsplit("\n", 1)[0]
    reader = csv.reader(io.StringIO(text))
    try:
        rows = sum(1 for _ in reader)
    except csv.Error:
        return None
    rows = max(0, rows - 1)  # the header is not a row
    if truncated:
        rows = min(rows, ROW_COUNT_CAP)
    return rows


def _figure_entry(stem, formats):
    ordered = [fmt for fmt in FIGURE_ORDER if fmt in formats]
    ordered += sorted(fmt for fmt in formats if fmt not in FIGURE_ORDER)
    return {
        "stem": stem,
        "formats": {fmt: formats[fmt] for fmt in ordered},
        "preferred": ordered[0] if ordered else None,
    }


def scan(archive_path):
    """Group one archive's members into figures, tables, documents and the rest.

    ``archive_path`` is a path or an open file object, the same thing
    :class:`zipfile.ZipFile` accepts.
    """
    figures = {}
    tables = []
    documents = []
    cards = []
    knime = []
    docking = []
    sources = []
    other = []
    total_bytes = 0
    seen = set()

    with ZipFile(archive_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = _safe_member(info.filename)
            if name in seen:
                # archive.py refuses duplicates on write; if one ever appears,
                # surface it instead of silently keeping the second copy.
                raise ValueError(f"归档存在重复成员：{name}")
            seen.add(name)
            total_bytes += info.file_size
            suffix = PurePosixPath(name).suffix.lstrip(".").lower()
            parts = PurePosixPath(name).parts
            head = parts[0] if len(parts) > 1 else ""

            if head == "figures" and len(parts) == 2:
                stem = PurePosixPath(name).stem
                figures.setdefault(stem, {})[suffix] = info.file_size
            elif head == "tables" and len(parts) == 2 and suffix == "csv":
                tables.append(
                    {
                        "name": PurePosixPath(name).stem,
                        "path": name,
                        "bytes": info.file_size,
                        "rows": _count_rows(zf, name),
                    }
                )
            elif head == "cards" and len(parts) == 2:
                cards.append({"path": name, "bytes": info.file_size,
                              "name": PurePosixPath(name).name})
            elif head == "knime" and len(parts) == 2:
                knime.append({"path": name, "bytes": info.file_size,
                              "name": PurePosixPath(name).name})
            elif head == "docking" and len(parts) == 2:
                docking.append({"path": name, "bytes": info.file_size,
                                "name": PurePosixPath(name).name})
            elif head == "sources" and len(parts) == 2:
                sources.append({"path": name, "bytes": info.file_size,
                                "name": PurePosixPath(name).name})
            elif head == "" and suffix in ("md", "docx", "xlsx", "json", "txt"):
                documents.append({"path": name, "bytes": info.file_size,
                                  "name": name,
                                  "kind": _document_kind(name)})
            else:
                other.append({"path": name, "bytes": info.file_size})

    return {
        "schema": SCHEMA,
        "total_members": len(seen),
        "total_bytes": total_bytes,
        "figures": [
            _figure_entry(stem, formats) for stem, formats in sorted(figures.items())
        ],
        "tables": sorted(tables, key=lambda item: item["path"]),
        "documents": sorted(documents, key=lambda item: _document_rank(item["path"])),
        "cards": sorted(cards, key=lambda item: item["path"]),
        "knime": sorted(knime, key=lambda item: item["path"]),
        "docking": sorted(docking, key=lambda item: item["path"]),
        "sources": sorted(sources, key=lambda item: item["path"]),
        "other": sorted(other, key=lambda item: item["path"]),
        "note": (
            "本索引只描述归档里已有的成员，不重算任何数值；"
            "rows 为数据行数（不含表头），无法解析时为 null。"
        ),
    }


def _document_kind(name):
    if name == "report.md":
        return "report"
    if name == "report.docx":
        return "report_docx"
    if name == "tables.xlsx":
        return "tables_xlsx"
    if name == "summary.json":
        return "summary"
    if name == "reference.json":
        return "reference"
    if name == "handoff.json":
        return "handoff"
    if name == "source-index.json":
        return "source_index"
    if name == "manifest.json":
        return "manifest"
    if name.startswith("export-unavailable"):
        return "export_unavailable"
    return "json"


def _document_rank(name):
    """A reader wants the report first, then the machine-readable records."""
    order = {
        "report.md": 0,
        "report.docx": 1,
        "tables.xlsx": 2,
        "summary.json": 3,
        "handoff.json": 4,
        "reference.json": 5,
        "mesh.json": 6,
        "manifest.json": 7,
        "source-index.json": 8,
    }
    return (order.get(name, 50), name)


#: Members a browser may render inline. Everything else is offered as a
#: download so a stray HTML or SVG never executes in the app's origin.
INLINE_TYPES = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "pdf": "application/pdf",
    "tiff": "image/tiff",
    "md": "text/markdown; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
}


def read_member(archive_path, member, limit_bytes=None):
    """Return one member's bytes after checking it exists and is a plain path.

    ``limit_bytes`` caps what is read; the caller gets ``truncated`` so it can
    say so rather than pretend the file ended there.
    """
    name = _safe_member(member)
    with ZipFile(archive_path) as zf:
        try:
            info = zf.getinfo(name)
        except KeyError:
            raise KeyError(f"归档中没有成员 {name}") from None
        if limit_bytes is None or info.file_size <= limit_bytes:
            with zf.open(name) as handle:
                return handle.read(), False
        with zf.open(name) as handle:
            return handle.read(limit_bytes), True
