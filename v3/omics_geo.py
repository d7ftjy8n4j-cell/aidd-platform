"""Fetch a GEO series and turn it into the two files the omics route expects.

Why this exists: the omics route could already analyse an expression matrix, but a
researcher had to find the matrix, unzip it, rename the header and type the sample
table by hand. That is where transcription errors enter a study. This module does
the mechanical part — search, download, parse, reshape — and leaves **one** decision
to the researcher, deliberately:

**Grouping is never inferred.** Sample titles in GEO are free text ("Lung
Tumor_GT00006", "Normal Lung_GT00006"). Turning those into `tumor` / `normal` by
guessing would be the single most consequential silent decision in the whole
pipeline: every downstream p-value depends on it. So :func:`group_candidates`
reports the distinct title prefixes with their counts, and :func:`to_uploads`
refuses to run until the caller supplies the mapping. An unmatched sample is an
error that names the sample, not a sample dropped from the table.

What is recorded: the series accession, title, platform, PubMed id, the number of
probes and samples kept, and how many table rows were skipped as unparseable. The
download itself goes through :mod:`v3.dataservices`, so the payload is cached by
content, honours ``YCG_OFFLINE``, and a missing cache names the URL instead of
silently returning nothing.

Expression Atlas is **not** wired, and the reason is recorded rather than papered
over: the gene-query endpoint ``/gxa/json/expression`` answered HTTP 404 on
2026-12-03, and the endpoint that does answer (``/gxa/json/experiments``, 2.6 MB)
ignores the gene filter entirely — so it cannot serve a targeted fetch.
"""

import csv
import gzip
import io
import json
import re
from urllib.parse import quote

from v3 import dataservices

SCHEMA = "ycg.geo-series.v1"

ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
ESUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
MATRIX = (
    "https://ftp.ncbi.nlm.nih.gov/geo/series/{bucket}/{gse}/matrix/"
    "{gse}_series_matrix.txt.gz"
)

#: Bumped when the parser's output shape changes, so an archived upload can be
#: traced to the code that produced it.
PARSER_VERSION = "1"

GSE = re.compile(r"^GSE\d{2,7}$")


class GeoError(ValueError):
    """A GEO request that cannot be honoured, with the reason in the message."""


def _client(client):
    return client or dataservices.default_client()


def matrix_url(gse):
    """The FTP path for a series matrix; GEO buckets the last three digits."""
    if not GSE.match(gse or ""):
        raise GeoError(f"GSE 编号格式不合法：{gse!r}")
    digits = gse[3:]
    bucket = f"GSE{digits[:-3]}nnn" if len(digits) > 3 else "GSEnnn"
    return MATRIX.format(bucket=bucket, gse=gse)


def _json(document):
    return json.loads(document.raw.decode("utf-8"))


def search(term, *, retmax=5, client=None):
    """Find GEO series matching ``term``; returns summaries, not results.

    A DataSet query, not a DataSets one: ``db=gds`` covers both, and the entry
    type filter keeps series in and platforms out.
    """
    if not term or not term.strip():
        raise GeoError("检索词不能为空")
    if not 1 <= int(retmax) <= 20:
        raise GeoError("retmax 必须在 1 与 20 之间")
    service = _client(client)
    found = _json(
        service.get(
            ESEARCH,
            {
                "db": "gds",
                "term": f"({term}) AND gse[ETYP]",
                "retmode": "json",
                "retmax": str(int(retmax)),
            },
        )
    )
    ids = (found.get("esearchresult") or {}).get("idlist") or []
    if not ids:
        return {"term": term, "n_found": 0, "series": []}
    summary = _json(
        service.get(
            ESUMMARY,
            {"db": "gds", "id": ",".join(ids), "retmode": "json"},
        )
    )
    result = summary.get("result") or {}
    series = []
    for uid in result.get("uids") or []:
        item = result.get(uid) or {}
        accession = item.get("accession") or ""
        if not accession.startswith("GSE"):
            continue
        series.append(
            {
                "gse": accession,
                "title": (item.get("title") or "").strip(),
                "n_samples": _maybe_int(item.get("n_samples")),
                "platform": item.get("gpl") or "",
                "pubmed": item.get("pubmedids") or [],
                "taxon": item.get("taxon") or "",
                "summary": (item.get("summary") or "")[:400],
            }
        )
    return {
        "term": term,
        "n_found": _maybe_int((found.get("esearchresult") or {}).get("count")) or len(series),
        "series": series,
    }


def _maybe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _split_quoted(line):
    """GEO writes tab-separated **quoted** values; ``csv`` handles that exactly."""
    return next(csv.reader(io.StringIO(line), delimiter="\t", quotechar='"'))


def parse_series_matrix(text):
    """Parse a ``*_series_matrix.txt`` payload into metadata, samples and probes.

    Anything the parser does not recognise is counted, not ignored silently: a
    matrix whose table-shape changed would otherwise yield zero probes and look
    like an empty study.
    """
    meta = {}
    sample_titles, sample_accessions, sample_sources = [], [], []
    characteristics = {}
    probes = []
    skipped_rows = 0
    table_started = False
    header = None

    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        if line.startswith("!"):
            parts = _split_quoted(line)
            key = parts[0][1:]
            values = parts[1:]
            if key == "Sample_title":
                sample_titles = values
            elif key == "Sample_geo_accession":
                sample_accessions = values
            elif key == "Sample_source_name_ch1":
                sample_sources = values
            elif key.startswith("Sample_characteristics_ch1"):
                characteristics.setdefault(key, []).append(values)
            else:
                meta.setdefault(key, []).extend(values)
            continue
        if not table_started:
            header = _split_quoted(line)
            table_started = True
            continue
        cells = _split_quoted(line)
        if len(cells) != len(header):
            skipped_rows += 1
            continue
        probe = cells[0].strip()
        if not probe:
            skipped_rows += 1
            continue
        probes.append({"id": probe, "values": cells[1:]})

    if not table_started:
        raise GeoError("文件里没有表达表格（未找到表头行）")
    if header is None or len(header) < 2:
        raise GeoError("表达表格列数不足，无法识别样本列")

    gsms = [cell.strip() for cell in header[1:]]
    count = len(gsms)
    # `characteristics` is {key: [row_values]}; GEO repeats the key once per line,
    # and the first occurrence carries the aligned values.
    sample_characteristics = []
    for index in range(count):
        body = {}
        for key, rows in characteristics.items():
            values = rows[0] if rows else []
            if index < len(values):
                label, _, value = values[index].partition(":")
                body[(label.strip() or key)] = value.strip() or values[index].strip()
        sample_characteristics.append(body)

    samples = []
    for index, gsm in enumerate(gsms):
        samples.append(
            {
                "gsm": gsm,
                "title": sample_titles[index] if index < len(sample_titles) else "",
                "source": sample_sources[index] if index < len(sample_sources) else "",
                "characteristics": sample_characteristics[index],
            }
        )
    return {
        "schema": SCHEMA,
        "parser_version": PARSER_VERSION,
        "gse": _first(meta.get("Series_geo_accession")),
        "title": _first(meta.get("Series_title")),
        "platform": _first(meta.get("Series_platform_id")),
        "pubmed": _all(meta.get("Series_pubmed_id")),
        "status": _first(meta.get("Series_status")),
        "n_samples": count,
        "n_probes": len(probes),
        "skipped_rows": skipped_rows,
        "samples": samples,
        "probes": probes,
    }


def _first(values):
    return values[0] if values else None


def _all(values):
    return list(values or [])


def fetch(gse, *, client=None, max_rows=None):
    """Download and parse one series matrix.

    ``max_rows`` exists for previews and tests. A truncated download says so in
    ``truncated`` and must never be analysed as if it were the whole series.
    """
    url = matrix_url(gse)
    document = _client(client).get(url)
    try:
        text = gzip.decompress(document.raw).decode("utf-8", errors="replace")
    except OSError as exc:
        raise GeoError(f"series matrix 解压失败（{url}）：{exc}") from exc
    series = parse_series_matrix(text)
    series["source"] = {
        "url": url,
        "sha256": (document.meta or {}).get("sha256"),
        "retrieved_utc": (document.meta or {}).get("retrieved_utc"),
        "cache": (document.meta or {}).get("cache"),
    }
    series["truncated"] = False
    if max_rows is not None:
        limit = int(max_rows)
        if limit < 1:
            raise GeoError("max_rows 必须为正整数")
        if len(series["probes"]) > limit:
            series["probes"] = series["probes"][:limit]
            series["n_probes"] = len(series["probes"])
            series["truncated"] = True
    return series


def group_candidates(series):
    """Distinct leading tokens of the sample titles, with counts.

    These are **candidates for a human to confirm**, not assignments. The token is
    the text before the first ``_`` or ``:`` after trimming, which is the shape GEO
    submitters usually produce; when it is useless (every title unique) the counts
    make that visible immediately.
    """
    counts = {}
    for sample in series.get("samples") or []:
        title = (sample.get("title") or sample.get("source") or sample.get("gsm") or "")
        token = re.split(r"[_:|]", title.strip(), maxsplit=1)[0].strip()
        if token:
            counts[token] = counts.get(token, 0) + 1
    return [
        {"label": label, "n_samples": n}
        for label, n in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def to_uploads(series, group_rule, *, drop_unmatched=False):
    """Build the two uploads, with grouping supplied explicitly.

    ``group_rule`` maps a title prefix (case-insensitive) to a group name. Every
    sample must match exactly one rule; otherwise the error lists the samples that
    did not, because a silently ungrouped sample changes the group sizes and every
    statistic downstream.
    """
    if not group_rule:
        candidates = group_candidates(series)
        raise GeoError(
            "必须显式给出分组规则（标题前缀 → 组名），平台不根据样本标题猜分组。"
            "候选：" + "、".join(f"{c['label']}({c['n_samples']})" for c in candidates)
        )
    rules = [
        (str(prefix).strip().casefold(), str(group).strip())
        for prefix, group in group_rule.items()
        if str(prefix).strip() and str(group).strip()
    ]
    if not rules:
        raise GeoError("分组规则为空")

    samples = series.get("samples") or []
    probes = series.get("probes") or []
    if not samples or not probes:
        raise GeoError("该 series 没有可用的样本或探针")

    assignments = {}
    unmatched = []
    ambiguous = []
    for sample in samples:
        title = (sample.get("title") or sample.get("source") or "").casefold()
        matched = [group for prefix, group in rules if title.startswith(prefix)]
        if len(matched) == 1:
            assignments[sample["gsm"]] = matched[0]
        elif not matched:
            unmatched.append(sample["gsm"])
        else:
            ambiguous.append({"gsm": sample["gsm"], "groups": sorted(set(matched))})

    if ambiguous:
        raise GeoError(
            "以下样本同时匹配多条分组规则，规则需要更精确："
            + "；".join(f"{item['gsm']} → {item['groups']}" for item in ambiguous[:5])
        )
    if unmatched:
        if not drop_unmatched:
            raise GeoError(
                f"{len(unmatched)} 个样本没有匹配任何分组规则："
                + "、".join(unmatched[:8])
                + "。请补全规则，或显式选择丢弃（会改变组大小）。"
            )
        for gsm in unmatched:
            assignments.pop(gsm, None)

    keep = [sample for sample in samples if sample["gsm"] in assignments]
    if not keep:
        raise GeoError("分组后没有剩余样本")
    groups_present = sorted(set(assignments.values()))
    if len(groups_present) < 2:
        raise GeoError(
            f"分组后只剩 {groups_present or '空'} 一组，差异表达需要两组以上"
        )

    matrix_rows = ["gene," + ",".join(sample["gsm"] for sample in keep)]
    positions = [i for i, sample in enumerate(samples) if sample["gsm"] in assignments]
    for probe in probes:
        cells = []
        for position in positions:
            value = probe["values"][position] if position < len(probe["values"]) else ""
            cells.append("" if value in ("", "null", "NULL", "NA") else value)
        matrix_rows.append(probe["id"] + "," + ",".join(cells))
    matrix_csv = ("\n".join(matrix_rows) + "\n").encode("utf-8")

    group_rows = ["sample,group"]
    group_rows += [f"{sample['gsm']},{assignments[sample['gsm']]}" for sample in keep]
    groups_csv = ("\n".join(group_rows) + "\n").encode("utf-8")

    counts = {}
    for group in assignments.values():
        counts[group] = counts.get(group, 0) + 1
    return matrix_csv, groups_csv, {
        "schema": SCHEMA,
        "gse": series.get("gse"),
        "title": series.get("title"),
        "parser_version": PARSER_VERSION,
        "group_rule": dict(group_rule),
        "group_sizes": counts,
        "n_samples_used": len(keep),
        "n_samples_dropped": len(unmatched) if drop_unmatched else 0,
        "n_probes": len(probes),
        "truncated": bool(series.get("truncated")),
        "source": series.get("source"),
        "note": (
            "分组由研究者显式给出并逐样本匹配；平台未根据标题推断分组。"
            "探针未做基因符号映射——若下游按基因符号分析，需另行提供映射表。"
        ),
    }
