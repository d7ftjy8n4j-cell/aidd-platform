"""Structural alerts: PAINS and Brenk.

A candidate that hits a PAINS or Brenk pattern is a candidate whose measured
activity may come from something other than the intended mechanism —
aggregation, fluorescence, redox cycling, a reactive electrophile. The alerts
are the standard first screen before anyone spends a plate on a compound.

Three things this module refuses to do:

* **it does not decide anything.** A hit is a reason to look at the assay, not
  a verdict on the compound. Plenty of approved drugs hit a PAINS pattern, and
  plenty of clean structures fail in cells for other reasons. The result says
  "flagged", never "invalid";
* **it does not treat a parse failure as clean.** An unreadable SMILES is
  reported as unreadable, because "no alerts found" and "could not look" are
  different statements;
* **it does not silently filter.** Filtering is a policy decision for the
  researcher, so this module only annotates; the routes decide what to keep.

The catalogs come from RDKit's bundled PAINS and Brenk definitions, so the
screening is reproducible offline and needs no new dependency.
"""

from rdkit import Chem
from rdkit.Chem import FilterCatalog

#: The catalogs this platform screens against, by RDKit's names.
CATALOGS = ("PAINS", "BRENK")

#: A note that travels with every result, because the numbers are easy to
#: over-read as a verdict.
INTERPRETATION = (
    "结构警报是复核理由，不是结论：命中说明该结构的活性可能来自非目标机制"
    "（聚集、荧光、氧化还原、反应性亲电体等），需要回看实验设计；未命中不说明化合物有效。"
)


class AlertError(ValueError):
    """The alert screen cannot run as stated."""


def _catalog(name: str):
    params = FilterCatalog.FilterCatalogParams()
    kind = {
        "PAINS": FilterCatalog.FilterCatalogParams.FilterCatalogs.PAINS,
        "BRENK": FilterCatalog.FilterCatalogParams.FilterCatalogs.BRENK,
    }.get(name)
    if kind is None:
        raise AlertError(f"未知的结构警报目录：{name}")
    params.AddCatalog(kind)
    return FilterCatalog.FilterCatalog(params)


_CATALOGS: dict | None = None


def available() -> dict:
    """Which catalogs loaded, with their entry counts."""
    global _CATALOGS
    if _CATALOGS is None:
        loaded = {}
        for name in CATALOGS:
            catalog = _catalog(name)
            loaded[name] = catalog.GetNumEntries()
        _CATALOGS = loaded
    return dict(_CATALOGS)


def scan(smiles: str) -> dict:
    """Screen one structure and report every hit with its catalog."""
    if not isinstance(smiles, str) or not smiles.strip():
        return {
            "smiles": smiles,
            "parsed": False,
            "alert_count": None,
            "alerts": [],
            "clean": None,
            "problem": "结构为空，未做警报筛查",
        }
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {
            "smiles": smiles,
            "parsed": False,
            "alert_count": None,
            "alerts": [],
            "clean": None,
            "problem": "结构无法解析，未做警报筛查",
        }
    hits = []
    for name in CATALOGS:
        catalog = _catalog(name)
        for entry in catalog.GetMatches(mol):
            hits.append(
                {
                    "catalog": name,
                    "description": entry.GetDescription(),
                }
            )
    return {
        "smiles": smiles,
        "parsed": True,
        "alert_count": len(hits),
        "alerts": hits,
        "clean": not hits,
        "problem": None,
    }


def summarise(results) -> dict:
    """Aggregate a scan over many structures.

    Unparsed structures are counted separately from clean ones: pooling them
    would turn "we could not look" into "we looked and found nothing".
    """
    rows = list(results)
    scanned = [r for r in rows if r["parsed"]]
    flagged = [r for r in scanned if r["alert_count"]]
    unparsed = [r for r in rows if not r["parsed"]]
    per_catalog: dict[str, int] = {}
    for row in flagged:
        for hit in row["alerts"]:
            per_catalog[hit["catalog"]] = per_catalog.get(hit["catalog"], 0) + 1
    return {
        "catalogs": available(),
        "structures": len(rows),
        "scanned": len(scanned),
        "flagged": len(flagged),
        "clean": len(scanned) - len(flagged),
        "unparsed": len(unparsed),
        "hits_per_catalog": dict(sorted(per_catalog.items())),
        "interpretation": INTERPRETATION,
    }


def annotate(result: dict) -> str:
    """A one-cell summary of one scan, for a results table."""
    if not result["parsed"]:
        return "未筛查（结构无法解析）"
    if not result["alert_count"]:
        return ""
    return "; ".join(
        f"{hit['catalog']}:{hit['description']}" for hit in result["alerts"]
    )
