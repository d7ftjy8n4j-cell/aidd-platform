"""Canonical identifiers for compounds, targets, structures and diseases.

The platform crosses databases constantly: a TCMSP ingredient becomes a
PubChem CID, a ChEMBL molecule, an InChIKey and an isomeric SMILES; a gene
symbol becomes a UniProt accession, a ChEMBL target, an Entrez id and an
Ensembl id. Every one of those steps can go wrong quietly, and a wrong join is
a wrong result that still looks plausible.

Three rules govern this module:

1. **A name is never identity.** No function here treats an equal label as
   evidence that two records are the same entity. Matching is by identifier.
2. **Ambiguity is data, not an exception to swallow.** A second candidate, a
   missing namespace, or a record whose stereochemistry disagrees with its
   connectivity is recorded in `problems` and travels with the result.
3. **Formats are checked.** A malformed accession fails at the boundary
   instead of joining two unrelated things later.

What the module does not do: fetch anything. Callers supply what the database
said, and this module says what can and cannot be concluded from it.
"""

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

#: InChIKey: 14 characters of connectivity, 10 of stereochemistry/isotopes, and
#: a protonation flag.
INCHIKEY = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")

#: UniProtKB accession, canonical and isoform forms.
UNIPROT = re.compile(r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-\d+)?$")

#: ChEMBL identifier, shared by molecules, targets, assays and documents; the
#: namespace is the field name, not the string.
CHEMBL = re.compile(r"^CHEMBL\d+$")

#: Ensembl gene / transcript / protein stable ids.
ENSEMBL = re.compile(r"^ENS(?:G|T|P|MUSG|MUST|MUSP)\d{6,}$")

#: Disease ontologies.
DOID = re.compile(r"^DOID:\d+$")
EFO = re.compile(r"^EFO:\d{7}$")
MONDO = re.compile(r"^MONDO:\d{7}$")

#: PDB entry code: one digit then three alphanumerics.
PDB = re.compile(r"^[0-9][A-Za-z0-9]{3}$")


class IdentityError(ValueError):
    """A record carries an identifier that cannot mean what it claims to."""


def _require(pattern: re.Pattern, value: str, label: str) -> str:
    text = str(value).strip()
    if not pattern.match(text):
        raise IdentityError(f"{label} 格式无效：{value!r}")
    return text


def _digits(value, label: str) -> str:
    text = str(value).strip()
    if not text.isdigit():
        raise IdentityError(f"{label} 必须是数字：{value!r}")
    return text


def problem(code: str, detail: str) -> dict:
    """One recorded problem, with a stable code for callers to branch on."""
    return {"code": code, "detail": detail}


def connectivity(inchikey: str) -> str:
    """The 14-character connectivity block of an InChIKey.

    Two structures with the same block are the same constitution; they may
    still differ in stereochemistry, which is exactly the difference that a
    plain string comparison of full keys would call "different molecule".
    """
    return _require(INCHIKEY, inchikey, "InChIKey")[:14]


def _rdkit():
    from rdkit import Chem

    return Chem


def _inchikey_of(smiles: str) -> str | None:
    Chem = _rdkit()
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    try:
        return Chem.MolToInchiKey(mol)
    except Exception:  # the InChI library can refuse a structure
        return None


def _flat_smiles(smiles: str) -> str | None:
    Chem = _rdkit()
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    return Chem.MolToSmiles(mol, isomericSmiles=False)


@dataclass(frozen=True)
class CompoundIdentity:
    """A compound as the databases describe it, with what disagrees."""

    canonical_smiles: str | None = None
    isomeric_smiles: str | None = None
    inchikey: str | None = None
    pubchem_cid: str | None = None
    chembl_molecule: str | None = None
    name: str | None = None
    problems: tuple = field(default_factory=tuple)

    @property
    def connectivity(self) -> str | None:
        return connectivity(self.inchikey) if self.inchikey else None

    def as_dict(self) -> dict:
        return {
            "canonical_smiles": self.canonical_smiles,
            "isomeric_smiles": self.isomeric_smiles,
            "inchikey": self.inchikey,
            "connectivity": self.connectivity,
            "pubchem_cid": self.pubchem_cid,
            "chembl_molecule": self.chembl_molecule,
            "name": self.name,
            "problems": list(self.problems),
        }


@dataclass(frozen=True)
class TargetIdentity:
    """A protein target across its namespaces."""

    gene_symbol: str | None = None
    uniprot: tuple = field(default_factory=tuple)
    chembl_target: str | None = None
    entrez_gene: str | None = None
    ensembl: str | None = None
    organism_tax_id: str | None = None
    target_type: str | None = None
    problems: tuple = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return {
            "gene_symbol": self.gene_symbol,
            "uniprot": list(self.uniprot),
            "chembl_target": self.chembl_target,
            "entrez_gene": self.entrez_gene,
            "ensembl": self.ensembl,
            "organism_tax_id": self.organism_tax_id,
            "target_type": self.target_type,
            "problems": list(self.problems),
        }


@dataclass(frozen=True)
class StructureIdentity:
    """A coordinate set, with where it came from and how good it is."""

    pdb_id: str | None = None
    chain: str | None = None
    source: str | None = None
    resolution_angstrom: float | None = None
    ligand_id: str | None = None
    binding_site: str | None = None
    problems: tuple = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return {
            "pdb_id": self.pdb_id,
            "chain": self.chain,
            "source": self.source,
            "resolution_angstrom": self.resolution_angstrom,
            "ligand_id": self.ligand_id,
            "binding_site": self.binding_site,
            "problems": list(self.problems),
        }


@dataclass(frozen=True)
class DiseaseIdentity:
    """A disease across the three ontologies the platform accepts."""

    name: str | None = None
    doid: str | None = None
    efo: str | None = None
    mondo: str | None = None
    problems: tuple = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "doid": self.doid,
            "efo": self.efo,
            "mondo": self.mondo,
            "problems": list(self.problems),
        }


# ------------------------------------------------------------------ builders


def compound(*, canonical_smiles=None, isomeric_smiles=None, inchikey=None,
             pubchem_cid=None, chembl_molecule=None, name=None) -> CompoundIdentity:
    """Check one compound record and report what cannot be reconciled.

    The checks are deliberately cross-namespace: a supplied InChIKey is
    recomputed from the supplied SMILES, because a record whose key and
    structure disagree is worse than a record missing one of them.
    """
    problems: list[dict] = []
    key = _require(INCHIKEY, inchikey, "InChIKey") if inchikey else None
    cid = _digits(pubchem_cid, "PubChem CID") if pubchem_cid is not None else None
    chembl = (
        _require(CHEMBL, chembl_molecule, "ChEMBL 分子 ID")
        if chembl_molecule
        else None
    )

    if canonical_smiles and isomeric_smiles:
        flat_a, flat_b = _flat_smiles(canonical_smiles), _flat_smiles(isomeric_smiles)
        if flat_a is None or flat_b is None:
            problems.append(problem("invalid", "SMILES 无法解析"))
        elif flat_a != flat_b:
            problems.append(
                problem(
                    "conflict",
                    f"canonical 与 isomeric SMILES 的连接性不同：{flat_a} vs {flat_b}",
                )
            )

    if key and (canonical_smiles or isomeric_smiles):
        source = isomeric_smiles or canonical_smiles
        computed = _inchikey_of(source)
        if computed is None:
            problems.append(problem("invalid", "无法从 SMILES 计算 InChIKey"))
        elif computed[:14] != key[:14]:
            problems.append(
                problem(
                    "conflict",
                    f"记录的 InChIKey 连接性 {key[:14]} 与结构计算值 {computed[:14]} 不一致",
                )
            )
        elif computed != key:
            problems.append(
                problem(
                    "stereo",
                    f"结构计算得到 {computed}，记录写作 {key}：立体化学不一致",
                )
            )

    return CompoundIdentity(
        canonical_smiles=canonical_smiles,
        isomeric_smiles=isomeric_smiles,
        inchikey=key,
        pubchem_cid=cid,
        chembl_molecule=chembl,
        name=name,
        problems=tuple(problems),
    )


def target(*, gene_symbol=None, uniprot: Sequence[str] | str | None = None,
           chembl_target=None, entrez_gene=None, ensembl=None,
           organism_tax_id=None, target_type=None) -> TargetIdentity:
    """Check one target record.

    A multi-accession record is not flattened into "the first one": it is
    reported as several candidates, because picking one silently is how a
    multi-subunit or a family member gets mistaken for the intended target.
    """
    problems: list[dict] = []
    accessions: tuple[str, ...] = ()
    if uniprot:
        values = (uniprot,) if isinstance(uniprot, str) else tuple(uniprot)
        cleaned = tuple(_require(UNIPROT, v, "UniProt 登录号") for v in values if v)
        accessions = cleaned
        if len(cleaned) > 1:
            problems.append(
                problem(
                    "ambiguous",
                    f"存在 {len(cleaned)} 个 UniProt 候选：{', '.join(cleaned)}",
                )
            )
    chembl = (
        _require(CHEMBL, chembl_target, "ChEMBL 靶点 ID") if chembl_target else None
    )
    entrez = _digits(entrez_gene, "Entrez Gene ID") if entrez_gene is not None else None
    ens = _require(ENSEMBL, ensembl, "Ensembl ID") if ensembl else None
    tax = _digits(organism_tax_id, "物种 tax_id") if organism_tax_id is not None else None
    if target_type and target_type != "SINGLE PROTEIN":
        problems.append(
            problem("ambiguous", f"靶点类型为 {target_type}，不是单一蛋白")
        )
    if not (accessions or chembl):
        problems.append(problem("missing", "缺少 UniProt 与 ChEMBL 两种标识"))
    return TargetIdentity(
        gene_symbol=gene_symbol,
        uniprot=accessions,
        chembl_target=chembl,
        entrez_gene=entrez,
        ensembl=ens,
        organism_tax_id=tax,
        target_type=target_type,
        problems=tuple(problems),
    )


def structure(*, pdb_id=None, chain=None, source=None, resolution_angstrom=None,
              ligand_id=None, binding_site=None) -> StructureIdentity:
    """Check one structure record. A missing resolution is not zero."""
    problems: list[dict] = []
    pid = _require(PDB, pdb_id, "PDB ID") if pdb_id else None
    resolved_chain = None
    if chain is not None:
        text = str(chain).strip()
        if len(text) != 1:
            raise IdentityError(f"蛋白链必须是单个字符：{chain!r}")
        resolved_chain = text
    resolution = None
    if resolution_angstrom is not None:
        resolution = float(resolution_angstrom)
        if resolution <= 0:
            raise IdentityError(f"分辨率必须为正数（Å）：{resolution_angstrom!r}")
        # 3.5 Å is the usual working limit: beyond it side chains are largely
        # unresolved, so a docking result or a contact claim rests on backbone
        # only. The record keeps the value and says so.
        if resolution > 3.5:
            problems.append(
                problem(
                    "quality",
                    f"分辨率 {resolution:g} Å 偏低：侧链多数不可解析，"
                    "对接与接触判断只能依赖主链",
                )
            )
    if source and source not in {"RCSB", "AlphaFold", "upload"}:
        problems.append(problem("ambiguous", f"结构来源 {source} 不在已知来源内"))
    if pid and source == "AlphaFold":
        problems.append(problem("conflict", "AlphaFold 模型不应带 PDB 条目号"))
    return StructureIdentity(
        pdb_id=pid,
        chain=resolved_chain,
        source=source,
        resolution_angstrom=resolution,
        ligand_id=ligand_id,
        binding_site=binding_site,
        problems=tuple(problems),
    )


def disease(*, name=None, doid=None, efo=None, mondo=None) -> DiseaseIdentity:
    """Check one disease record; at least one ontology id must be present."""
    problems: list[dict] = []
    d = _require(DOID, doid, "DOID") if doid else None
    e = _require(EFO, efo, "EFO") if efo else None
    m = _require(MONDO, mondo, "MONDO") if mondo else None
    if not (d or e or m):
        problems.append(
            problem("missing", "缺少 DOID / EFO / MONDO 标识，只有名称不足以认定疾病实体")
        )
    return DiseaseIdentity(name=name, doid=d, efo=e, mondo=m, problems=tuple(problems))


# ------------------------------------------------------------------- merging


def merge(label: str, records: Iterable[CompoundIdentity | TargetIdentity
                                      | StructureIdentity | DiseaseIdentity]):
    """Merge records of one kind, reporting conflicts instead of picking one.

    Returns `(merged, problems)`. A field present with two different values is
    a conflict; a field present once wins. Nothing is chosen by majority and
    nothing is dropped silently.
    """
    merged: dict = {}
    problems: list[dict] = []
    for record in records:
        body = record.as_dict()
        for key, value in body.items():
            if key == "problems" or value in (None, "", [], ()):
                continue
            if key not in merged:
                merged[key] = value
                continue
            if merged[key] != value:
                if isinstance(merged[key], list) and isinstance(value, list):
                    if set(map(str, merged[key])) == set(map(str, value)):
                        continue
                problems.append(
                    problem(
                        "conflict",
                        f"{label} 的 {key} 存在冲突：{merged[key]!r} vs {value!r}",
                    )
                )
        problems.extend(record.problems)
    return merged, problems


def same_entity(left, right) -> bool | None:
    """Whether two records are the same entity, on identifiers only.

    Returns `None` when the question cannot be answered — no shared namespace.
    A shared *name* is never enough, so name-only records return `None` rather
    than `True`.
    """
    shared = False
    for key in ("inchikey", "pubchem_cid", "chembl_molecule", "uniprot",
                "chembl_target", "entrez_gene", "ensembl", "pdb_id",
                "doid", "efo", "mondo"):
        a = left.as_dict().get(key) if hasattr(left, "as_dict") else None
        b = right.as_dict().get(key) if hasattr(right, "as_dict") else None
        if not a or not b:
            continue
        shared = True
        if isinstance(a, list) or isinstance(b, list):
            if not set(map(str, a)) & set(map(str, b)):
                return False
        elif a != b:
            return False
    return True if shared else None


def unresolved(identity) -> list[dict]:
    """The problems that make an identity unusable for a claim."""
    blocking = {"invalid", "conflict", "stereo", "ambiguous", "missing"}
    return [p for p in identity.problems if p["code"] in blocking]
