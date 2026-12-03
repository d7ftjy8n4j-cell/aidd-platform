"""Turn a gene symbol or a disease name into cross-namespace identifiers.

Three rules decide the shape of this module, and all three come from the same
principle the rest of the platform follows: **an unresolvable identifier is a
finding, not an inconvenience.**

1. **Nothing is picked out of a crowd.** If ChEMBL returns three targets for one
   accession, or OLS returns two exact-label terms for one disease name, the
   result says so and leaves the field empty. Taking the first row is how a
   kinase family member silently becomes "the" target.
2. **A failed lookup is reported with its URL.** A timeout is not an absence: the
   record carries a ``source_unavailable`` problem naming the endpoint and the
   reason, so a reader cannot mistake "we could not ask" for "there is nothing
   there". This platform was built while ChEMBL's API was returning HTTP 500, so
   the distinction is not hypothetical.
3. **Every answer is reproducible.** Each request is made through
   :mod:`v3.dataservices`, which caches by content, honours the offline switch and
   records the payload digest. The provenance block repeats the URL and digest so
   an archive can be re-derived without this module.

Name matching is exact-label only (case-insensitive, trimmed). Anything looser —
"type 2 diabetes" against "type 2 diabetes mellitus" — is a guess dressed as a
lookup, and the ontology will happily return it.
"""

import json
from urllib.parse import quote

from v3 import entities
from v3.dataservices import DataServiceError, default_client

UNIPROT_ENTRY = "https://rest.uniprot.org/uniprotkb/{accession}.json"
UNIPROT_SEARCH = "https://rest.uniprot.org/uniprotkb/search"
ENSEMBL_LOOKUP = "https://rest.ensembl.org/lookup/symbol/{species}/{symbol}"
CHEMBL_PAGE = "https://www.ebi.ac.uk/chembl/api/data/target.json"
OLS_SEARCH = "https://www.ebi.ac.uk/ols4/api/search"

#: Which ``obo_id`` prefix an ontology may legitimately produce. EFO imports MONDO
#: terms, so an EFO-scoped search can answer with ``MONDO:…``; that is a cross
#: reference, not an EFO identifier, and must not be written into the EFO field.
ONTOLOGY_PREFIX = {"doid": "DOID:", "efo": "EFO:", "mondo": "MONDO:"}

HUMAN_TAXON = "9606"


def _get(url, params=None, client=None):
    """One document through the shared service; returns ``(payload, provenance)``."""
    service = client or default_client()
    document = service.get(url, params)
    meta = document.meta or {}
    provenance = {
        "url": url,
        "params": dict(params or {}),
        "sha256": meta.get("sha256"),
        "retrieved_utc": meta.get("retrieved_utc"),
        "cache": meta.get("cache"),
        "freshness": meta.get("freshness"),
        "source": meta.get("source") or meta.get("host"),
    }
    return json.loads(document.raw.decode("utf-8")), provenance


def _problem(code, detail):
    return entities.problem(code, detail)


def _unavailable(what, url, exc):
    """A named failure. The endpoint and the reason both belong in the record."""
    return _problem(
        "source_unavailable",
        f"{what} 查询失败：{url}（{type(exc).__name__}: {exc}）",
    )


# --------------------------------------------------------------------- target


def target(gene_symbol=None, *, uniprot=None, species="homo_sapiens", client=None):
    """Resolve a target from a gene symbol, a UniProt accession, or both.

    Returns::

        {"identity": {...}, "provenance": [...], "problems": [...],
         "candidates": {"chembl": [...], "uniprot": [...]}}

    ``identity`` is an :func:`entities.target` record; the identifier fields stay
    empty when the source could not be asked or answered ambiguously, and the
    reason appears in ``problems``.
    """
    provenance = []
    problems = []
    candidates = {"chembl": [], "uniprot": []}
    accession = (uniprot[0] if isinstance(uniprot, (list, tuple)) else uniprot) or None
    symbol = gene_symbol
    taxon = None

    # 1. UniProt: the anchor. It gives the symbol, the organism and the review state.
    if accession:
        url = UNIPROT_ENTRY.format(accession=accession)
        try:
            payload, record = _get(url, None, client)
            provenance.append(record)
            symbol = symbol or _first_gene_name(payload)
            taxon = _taxon(payload)
        except (DataServiceError, OSError, ValueError) as exc:
            problems.append(_unavailable("UniProt 条目", url, exc))
    elif gene_symbol:
        params = {
            "query": f"gene_exact:{gene_symbol} AND organism_id:{HUMAN_TAXON}",
            "fields": "accession,gene_names,organism_id,reviewed,protein_name",
            "format": "json",
            "size": "5",
        }
        try:
            payload, record = _get(UNIPROT_SEARCH, params, client)
            provenance.append(record)
            hits = payload.get("results") or []
            candidates["uniprot"] = [
                {
                    "accession": item.get("primaryAccession"),
                    "genes": [
                        gene.get("geneName", {}).get("value")
                        for gene in item.get("genes") or []
                    ],
                    "reviewed": (item.get("entryType") or "").startswith("reviewed"),
                }
                for item in hits
            ]
            if len(hits) == 1:
                accession = hits[0].get("primaryAccession")
                taxon = _taxon(hits[0])
            elif len(hits) > 1:
                problems.append(
                    _problem(
                        "ambiguous",
                        f"UniProt 对 {gene_symbol} 返回 {len(hits)} 个候选："
                        + "、".join(
                            c["accession"] or "?" for c in candidates["uniprot"]
                        )
                        + "；未自动选定",
                    )
                )
            else:
                problems.append(
                    _problem("missing", f"UniProt 没有 {gene_symbol} 的人类条目")
                )
        except (DataServiceError, OSError, ValueError) as exc:
            problems.append(_unavailable("UniProt 检索", UNIPROT_SEARCH, exc))

    # 2. Ensembl: symbol → ENSG. Silent when the symbol is unknown; a symbol the
    # resolver never learned cannot be looked up, and inventing one is worse.
    ensembl_id = None
    if symbol:
        url = ENSEMBL_LOOKUP.format(species=species, symbol=quote(symbol))
        try:
            payload, record = _get(
                url, {"content-type": "application/json", "expand": "0"}, client
            )
            provenance.append(record)
            if payload.get("biotype") == "protein_coding":
                ensembl_id = payload.get("id")
            else:
                problems.append(
                    _problem(
                        "ambiguous",
                        f"Ensembl 把 {symbol} 标为 {payload.get('biotype')}，"
                        "不是蛋白编码基因",
                    )
                )
        except (DataServiceError, OSError, ValueError) as exc:
            problems.append(_unavailable(f"Ensembl {symbol} 查询", url, exc))

    # 3. ChEMBL: accession → target id. This is the call that fails most often,
    # so the failure mode is spelled out rather than falling back to a name match.
    chembl_id = None
    if accession:
        params = {
            "target_components__accession": accession,
            "limit": "25",
            "format": "json",
        }
        try:
            payload, record = _get(CHEMBL_PAGE, params, client)
            provenance.append(record)
            candidates["chembl"] = [
                {
                    "target_chembl_id": item.get("target_chembl_id"),
                    "organism": item.get("organism"),
                    "target_type": item.get("target_type"),
                    "pref_name": item.get("pref_name"),
                }
                for item in payload.get("targets") or []
            ]
            singles = [
                item
                for item in candidates["chembl"]
                if item["target_type"] == "SINGLE PROTEIN"
            ]
            if len(singles) == 1:
                chembl_id = singles[0]["target_chembl_id"]
            elif len(singles) > 1:
                problems.append(
                    _problem(
                        "ambiguous",
                        f"ChEMBL 对 {accession} 返回 {len(singles)} 个单一蛋白靶点："
                        + "、".join(item["target_chembl_id"] or "?" for item in singles)
                        + "；未自动选定",
                    )
                )
            elif candidates["chembl"]:
                problems.append(
                    _problem(
                        "ambiguous",
                        f"ChEMBL 对 {accession} 只有非单一蛋白记录（"
                        + "、".join(
                            sorted({str(c["target_type"]) for c in candidates["chembl"]})
                        )
                        + "），不当作该靶点",
                    )
                )
            else:
                problems.append(
                    _problem("missing", f"ChEMBL 没有以 {accession} 为组分的靶点")
                )
        except (DataServiceError, OSError, ValueError) as exc:
            problems.append(_unavailable("ChEMBL 靶点查询", CHEMBL_PAGE, exc))

    identity = entities.target(
        gene_symbol=symbol,
        uniprot=accession,
        chembl_target=chembl_id,
        ensembl=ensembl_id,
        organism_tax_id=taxon or (HUMAN_TAXON if symbol else None),
    )
    problems.extend(identity.problems)
    return {
        "identity": identity.as_dict(),
        "provenance": provenance,
        "problems": problems,
        "candidates": candidates,
    }


def _first_gene_name(payload):
    genes = payload.get("genes") or []
    if not genes:
        return None
    return (genes[0].get("geneName") or {}).get("value")


def _taxon(payload):
    organism = payload.get("organism") or {}
    taxon = organism.get("taxonId")
    return str(taxon) if taxon is not None else None


# -------------------------------------------------------------------- disease


def disease(name, *, ontologies=("doid", "efo", "mondo"), client=None):
    """Resolve a disease name to DOID/EFO/MONDO, exactly and not approximately.

    A term counts only when the ontology's label equals the query after trimming
    and case folding **and** the returned ``obo_id`` belongs to the ontology that
    was asked. EFO imports MONDO, so an EFO-scoped search routinely answers with a
    ``MONDO:`` id — recorded as a cross-ontology note, never written into the EFO
    field.
    """
    wanted = name.strip().casefold()
    provenance = []
    problems = []
    matches = {}
    notes = []
    ids = {}
    for ontology in ontologies:
        url = OLS_SEARCH
        params = {
            "q": name,
            "ontology": ontology,
            "exact": "true",
            "rows": "10",
        }
        try:
            payload, record = _get(url, params, client)
            provenance.append(record)
            docs = (payload.get("response") or {}).get("docs") or []
        except (DataServiceError, OSError, ValueError) as exc:
            problems.append(_unavailable(f"OLS {ontology} 检索", url, exc))
            continue
        same_label = [
            doc
            for doc in docs
            if (doc.get("label") or "").strip().casefold() == wanted
        ]
        prefix = ONTOLOGY_PREFIX.get(ontology)
        native = [
            doc for doc in same_label if str(doc.get("obo_id") or "").startswith(prefix)
        ]
        cross = [
            doc
            for doc in same_label
            if not str(doc.get("obo_id") or "").startswith(prefix)
        ]
        matches[ontology] = [
            {
                "obo_id": doc.get("obo_id"),
                "label": doc.get("label"),
                "ontology_name": doc.get("ontology_name"),
                "native": str(doc.get("obo_id") or "").startswith(prefix),
            }
            for doc in same_label
        ]
        if cross:
            notes.append(
                f"{ontology.upper()} 本体无同名精确条目；OLS 在该本体返回 "
                + "、".join(str(doc.get("obo_id")) for doc in cross)
                + "（跨本体映射，未写入 " + ontology.upper() + " 字段）"
            )
        if len(native) == 1:
            ids[ontology] = native[0]["obo_id"]
        elif len(native) > 1:
            problems.append(
                _problem(
                    "ambiguous",
                    f"{ontology.upper()} 有 {len(native)} 个同名精确条目："
                    + "、".join(str(doc.get("obo_id")) for doc in native)
                    + "；未自动选定",
                )
            )
        elif not same_label:
            problems.append(
                _problem(
                    "missing",
                    f"{ontology.upper()} 没有与「{name}」同名精确的条目",
                )
            )

    identity = entities.disease(
        name=name,
        doid=ids.get("doid"),
        efo=ids.get("efo"),
        mondo=ids.get("mondo"),
    )
    problems.extend(identity.problems)
    return {
        "identity": identity.as_dict(),
        "provenance": provenance,
        "problems": problems,
        "matches": matches,
        "notes": notes,
    }
