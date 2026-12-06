"""Loopback-only, single-user project and research API."""

import json
import re
from pathlib import PurePosixPath
from typing import Annotated, Literal
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware
from v3 import entities, omics_geo, paper_outputs, resolve, store
from v3.dataservices import DataServiceError
from v3.feedback import router as feedback_router
from v3.planner import Plan, propose, route_issue
from v3.science import ROOT, ROUTES

app = FastAPI(title="YCG Research Studio", version="3.0-phase4")
app.include_router(feedback_router)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"]
)


@app.middleware("http")
async def local_mutations(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if (
            request.headers.get("x-ycg-action") != "local"
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "需要本地工作台操作"}, 403)
    return await call_next(request)


class ProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=4, max_length=1000)
    ]
    method: Literal["llm", "manual"] = "llm"
    manual_plan: Plan | None = None


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ppi_min: int | None = Field(default=None, strict=True, ge=150, le=1000)
    background: Literal["library", "drug"] | None = None
    structure_snapshot: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    max_screen: int | None = Field(default=None, strict=True, ge=100, le=10000)
    top_k: int | None = Field(default=None, strict=True, ge=10, le=200)
    ro5_only: bool | None = Field(default=None, strict=True)
    ranking: Literal["score", "scaffold"] | None = None
    search_term: str | None = Field(default=None, min_length=2, max_length=500)
    page_size: int | None = Field(default=None, strict=True, ge=1, le=50)
    ps: float | None = Field(default=None, strict=True, gt=0, le=100)
    seed: int | None = Field(default=None, strict=True, ge=0, le=2**31 - 1)
    batch_adjust: bool | None = Field(default=None, strict=True)
    engine: Literal["vina", "smina"] | None = None
    plip: bool | None = Field(default=None, strict=True)
    candidates_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    center: list[float] | None = Field(default=None, min_length=3, max_length=3)
    size: list[float] | None = Field(default=None, min_length=3, max_length=3)
    max_ligands: int | None = Field(default=None, strict=True, ge=1, le=64)
    chain: str | None = Field(default=None, min_length=1, max_length=1)
    # 分子生成（generate 路线）：边界与 v3.generate_route.LIMITS 一致，
    # 两处都校验，是为了让错误在 API 边界就说清楚，而不是等 worker 里才失败。
    epochs: int | None = Field(default=None, strict=True, ge=1, le=60)
    n_generate: int | None = Field(default=None, strict=True, ge=1, le=1000)
    temperature: float | None = Field(default=None, strict=True, ge=0.3, le=1.6)
    threads: int | None = Field(default=None, strict=True, ge=1, le=16)
    # 化学空间投影（screen 路线）：umap 需要 umap-learn，缺失时路线退回 PCA 并记录原因。
    projection: Literal["pca", "umap"] | None = None


MAX_LIBRARY_BYTES = 5 * 1024 * 1024


class CandidateUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    format: Literal["lines", "csv"] = "lines"
    content_base64: str = Field(min_length=4, max_length=4 * ((MAX_LIBRARY_BYTES + 2) // 3))


class OmicsUpload(BaseModel):
    """One uploaded omics file: the matrix or the group table."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["expression", "samples", "genesets"]
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    content_base64: str = Field(
        min_length=4, max_length=4 * ((MAX_LIBRARY_BYTES + 2) // 3)
    )


class PaperUpload(BaseModel):
    """One uploaded paper (UTF-8 text) for the local literature index."""

    model_config = ConfigDict(extra="forbid")
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    pmid: str | None = Field(default=None, max_length=20)
    doi: str | None = Field(default=None, max_length=120)
    content_base64: str = Field(
        min_length=4, max_length=4 * ((MAX_LIBRARY_BYTES + 2) // 3)
    )


class DockingUpload(BaseModel):
    """One uploaded batch-docking input: the receptor structure or the ligand library."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["receptor", "ligands"]
    format: Literal["sdf", "smiles"] = "sdf"
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    content_base64: str = Field(
        min_length=4, max_length=4 * ((MAX_LIBRARY_BYTES + 2) // 3)
    )


class MDUpload(BaseModel):
    """One uploaded MD input: the receptor structure or the ligand."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["receptor", "ligand"]
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    content_base64: str = Field(
        min_length=4, max_length=4 * ((MAX_LIBRARY_BYTES + 2) // 3)
    )


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Plan
    options: Options | None = None
    reviewer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


@app.get("/api/feedback-examples/sleep.csv")
def sleep_reference():
    return FileResponse(ROOT / "examples/sleep.csv", media_type="text/csv", filename="sleep.csv")


@app.get("/api/routes")
def routes():
    return ROUTES


@app.get("/api/agents")
def agents():
    """The eight professional roles and the tools each is allowed to call.

    Read-only and key-free on purpose: this endpoint describes the permission
    model, so a reviewer can check that, say, the reviewer role cannot propose a
    plan. Running a role needs a provider and is not exposed here.
    """
    from v3 import agents as rolebook

    try:
        rolebook.ensure_ready()
        ready = True
        problem = None
    except rolebook.RoleError as exc:
        ready = False
        problem = str(exc)
    return {
        "roles": rolebook.roles(),
        "ready": ready,
        "problem": problem,
        "note": (
            "角色的自然语言输出未经核对；只有工具调用返回的平台数据可作为证据。"
        ),
    }


@app.get("/api/agents/plan")
def agent_plan(question: str, route: str | None = None):
    """Recommend a role sequence, including why each skipped role was skipped."""
    from v3 import orchestrator

    try:
        result = orchestrator.plan_roles(question, route)
        orchestrator.check(result)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return result


@app.get("/api/model")
def model():
    """Which model service is in use, what it may do, and what it has spent.

    Never returns the key: only whether one is present. This is the endpoint a
    reviewer or an operator reads to answer "what produced this plan, and how
    much did the study cost".
    """
    from v3 import providers, toolregistry

    try:
        provider = providers.resolve()
        described = provider.describe()
    except providers.ProviderError as exc:
        raise HTTPException(409, str(exc)) from exc
    ledger = providers.Ledger()
    toolregistry.ensure_builtins()
    return {
        "provider": described,
        "tools": [
            {"name": entry["name"], "authority": toolregistry.tool(entry["name"]).authority}
            for entry in toolregistry.schema_list()
        ],
        "max_tokens_per_call": providers.max_tokens(),
        "token_budget": ledger.budget,
        "tokens_spent": ledger.spent(),
        "tokens_remaining": ledger.remaining(),
    }


@app.get("/api/system")
def system():
    """What this deployment can actually do, including what is missing.

    A reviewer should be able to see that a docking engine, PLIP or an optional
    exporter is absent, instead of discovering it from a failed run. No secret is
    returned: only whether a component is present.
    """
    import importlib.util
    import os
    import shutil
    import sys
    from pathlib import Path

    from v3 import docking, explain, science

    def present(module):
        return importlib.util.find_spec(module) is not None

    obabel_candidates = [Path(sys.prefix) / "bin" / "obabel"]
    if os.name == "nt":
        obabel_candidates.insert(0, Path(sys.prefix) / "Library" / "bin" / "obabel.exe")
    obabel = next(
        (str(path) for path in obabel_candidates if path.is_file()),
        shutil.which("obabel"),
    )
    return {
        "versions": science.versions(),
        "routes": sorted(science.ROUTES),
        "engines": {
            "supported": sorted(docking.ENGINES),
            "installed": sorted(docking.available_engines()),
            "open_babel": obabel,
            "plip": docking.resolve_plip(),
        },
        "optional": {
            "openmm": present("openmm"),
            "shap": explain.shap_available(),
            "python_docx": present("docx"),
            "openpyxl": present("openpyxl"),
        },
        "data_policy": {
            "offline": os.getenv("YCG_OFFLINE", "") not in ("", "0", "false", "no"),
            "cache": os.getenv("YCG_HTTP_CACHE", "1") not in ("0", "false", "no"),
            "http_timeout_s": os.getenv("YCG_HTTP_TIMEOUT"),
            "http_retries": os.getenv("YCG_HTTP_RETRIES"),
        },
        "workspace": {"serve_frontend": (ROOT / "frontend/dist/index.html").is_file()},
    }


@app.get("/api/projects")
def projects():
    with store.db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT id,question,created FROM projects ORDER BY rowid DESC"
            )
        ]


@app.post("/api/projects", status_code=201)
def create(form: ProjectInput):
    if form.method == "llm":
        try:
            proposal = propose(form.question)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc
    elif form.manual_plan:
        proposal = {
            "plan": form.manual_plan.model_dump(),
            "model": None,
            "call": None,
            "method": "manual",
        }
    else:
        raise HTTPException(422, "人工模式需要填写计划")
    proposal["review_issue"] = route_issue(form.question, proposal["plan"])
    return store.project(store.create(form.question, proposal))


@app.get("/api/projects/{key}")
def project(key: str):
    try:
        return store.project(key)
    except KeyError as exc:
        raise HTTPException(404, "项目不存在") from exc


@app.post("/api/projects/{key}/structures")
def prepare_structures(key: str):
    from v3.structure_review import prepare
    from requests import RequestException

    project(key)
    try:
        return prepare(key)
    except (ValueError, KeyError, RequestException, IndexError, UnicodeError) as exc:
        raise HTTPException(422, f"结构核对失败：{exc}") from exc


@app.post("/api/projects/{key}/candidates", status_code=201)
def upload_candidates(key: str, form: CandidateUpload):
    """Accept a researcher's own compound library for the screen route.

    Stored content-addressed so the archive can pin the exact bytes that were
    screened. Anything unparsable is rejected here rather than failing later
    inside the worker.
    """
    import base64
    import binascii

    from v3.screen import parse_library

    project(key)
    try:
        raw = base64.b64decode(form.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "化合物库编码无效") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise HTTPException(422, "化合物库超出容量上限（5 MiB）")
    try:
        frame = parse_library(raw, form.format)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    has_labels = "pIC50" in frame.columns
    sha = store.add_candidates(
        key,
        raw,
        {
            "source": form.source,
            "format": form.format,
            "molecules": int(len(frame)),
            "has_labels": has_labels,
            "created": store.now(),
        },
    )
    return {"sha256": sha, "molecules": int(len(frame)), "has_labels": has_labels}


@app.post("/api/projects/{key}/omics-files", status_code=201)
def upload_omics_file(key: str, form: OmicsUpload):
    """Accept the expression matrix or the sample-group table.

    The file is parsed here so an unusable matrix is refused at upload
    time rather than failing later inside the worker. The bytes are stored
    content-addressed so the archive can pin exactly what was analysed.
    """
    import base64
    import binascii

    from v3 import omics as om

    project(key)
    try:
        raw = base64.b64decode(form.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "文件编码无效") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise HTTPException(422, "文件超出容量上限（5 MiB）")
    try:
        if form.kind == "expression":
            frame = om.parse_matrix(raw)
            detail = {"n_features": int(frame.shape[0]), "n_samples": int(frame.shape[1])}
        elif form.kind == "genesets":
            # A GMT file is the researcher's own gene-set library; parsing it at
            # upload time means an unusable file is refused before a task queues.
            sets = om.parse_gmt(raw)
            detail = {"gene_sets": len(sets)}
        else:
            # The group table is checked on its own shape here; whether
            # it covers the matrix is checked when the route runs, where
            # both files are known.
            om.parse_groups(raw)
            detail = {}
    except om.OmicsError as exc:
        raise HTTPException(422, str(exc)) from exc
    sha = store.add_upload(
        key, form.kind, raw, {"source": form.source, "created": store.now(), **detail}
    )
    return {"sha256": sha, "kind": form.kind, **detail}


@app.post("/api/projects/{key}/md-files", status_code=201)
def upload_md_file(key: str, form: MDUpload):
    """Accept the receptor structure or the ligand for the MD route.

    Both files are parsed here so an unusable structure is refused at upload
    time rather than failing after a task has been queued and reviewed. The
    bytes are stored content-addressed, so the archive pins exactly what was
    simulated.
    """
    import base64
    import binascii

    from v3 import md as md_engine

    project(key)
    try:
        raw = base64.b64decode(form.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "文件编码无效") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise HTTPException(422, "文件超出容量上限（5 MiB）")
    try:
        if form.kind == "receptor":
            detail = md_engine.validate_receptor(raw)
            kind = "md-receptor"
        else:
            detail = md_engine.validate_ligand(raw)
            kind = "md-ligand"
    except md_engine.MDError as exc:
        raise HTTPException(422, str(exc)) from exc
    sha = store.add_upload(
        key,
        kind,
        raw,
        {"source": form.source, "created": store.now(), **detail},
    )
    return {"sha256": sha, "kind": kind, **detail}


@app.post("/api/projects/{key}/paper-files", status_code=201)
def upload_paper(key: str, form: PaperUpload):
    """Accept one paper as UTF-8 text for the local literature index.

    Decoded here so a binary file or an empty upload is refused before a task is
    queued. PDF extraction is not attempted: a PDF's bytes are not text, and
    pretending otherwise would index garbage.
    """
    import base64
    import binascii

    project(key)
    try:
        raw = base64.b64decode(form.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "文件编码无效") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise HTTPException(422, "文件超出容量上限（5 MiB）")
    from v3 import pdf as pdftool

    if pdftool.looks_like_pdf(raw):
        # A PDF's bytes are not text; decode them as UTF-8 and the index fills
        # with mojibake that later citations point at.
        try:
            extracted = pdftool.extract(raw)
        except pdftool.PdfUnavailable as exc:
            raise HTTPException(422, str(exc)) from exc
        except pdftool.PdfError as exc:
            raise HTTPException(422, str(exc)) from exc
        text = extracted["text"]
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(422, "文件必须是 UTF-8 文本或 PDF") from exc
    if len(text.strip()) < 40:
        raise HTTPException(422, "正文过短（少于 40 字符），没有索引价值")
    sha = store.add_upload(
        key,
        "paper",
        raw,
        {"name": form.name, "pmid": form.pmid, "doi": form.doi,
         "created": store.now(), "chars": len(text)},
    )
    return {"sha256": sha, "kind": "paper", "chars": len(text), "name": form.name}


@app.post("/api/projects/{key}/docking-files", status_code=201)
def upload_docking_file(key: str, form: DockingUpload):
    """Accept the receptor structure or the ligand library for batch docking.

    Both are parsed here so a flat SDF or an unparseable SMILES library is refused
    at upload time rather than after a task has been queued and reviewed.
    """
    import base64
    import binascii

    from v3 import docking_batch

    project(key)
    try:
        raw = base64.b64decode(form.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, "文件编码无效") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise HTTPException(422, "文件超出容量上限（5 MiB）")
    try:
        if form.kind == "receptor":
            detail = docking_batch.validate_receptor(raw)
            kind = "dock-receptor"
        else:
            detail = docking_batch.validate_ligands(raw, form.format)
            kind = "dock-ligands"
    except docking_batch.BatchDockingError as exc:
        raise HTTPException(422, str(exc)) from exc
    sha = store.add_upload(
        key,
        kind,
        raw,
        {
            "source": form.source,
            "created": store.now(),
            "format": form.format if form.kind == "ligands" else None,
            **detail,
        },
    )
    return {"sha256": sha, "kind": kind, **detail}


@app.post("/api/projects/{key}/approve", status_code=201)
def approve(key: str, form: Approval):
    try:
        return {
            "task_id": store.submit(
                key,
                form.plan.model_dump(),
                form.reviewer,
                form.options.model_dump(exclude_none=True) if form.options else {},
            )
        }
    except KeyError as exc:
        raise HTTPException(404, "项目不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/projects/{key}/tasks/{task}/cancel")
def cancel(key: str, task: str):
    if not store.cancel(key, task):
        raise HTTPException(409, "当前任务无法取消")
    return {"status": "cancelled"}


def result_path(key, task):
    with store.db() as c:
        row = c.execute(
            "SELECT archive FROM tasks WHERE id=? AND project=? AND status='complete'",
            (task, key),
        ).fetchone()
    if not row:
        raise HTTPException(404, "尚无已完成的实验包")
    return store.home() / row["archive"]


@app.get("/api/projects/{key}/tasks/{task}/archive")
def export(key: str, task: str):
    p = result_path(key, task)
    return FileResponse(p, filename=p.name, media_type="application/zip")


@app.get("/api/projects/{key}/tasks/{task}/result")
def result(key: str, task: str):
    with ZipFile(result_path(key, task)) as z:
        return {
            "report": z.read("report.md").decode(),
            "summary": json.loads(z.read("summary.json")),
            "reference": json.loads(z.read("reference.json"))
            if "reference.json" in z.namelist()
            else None,
            "handoff": json.loads(z.read("handoff.json"))
            if "handoff.json" in z.namelist()
            else None,
            "graph": {
                "nodes": preview_table(z, "tables/ranking.csv", limit=1000),
                "edges": preview_table(z, "tables/ppi_edges.csv", limit=1000),
            }
            if "tables/ppi_edges.csv" in z.namelist()
            else None,
            "docking": {
                "receptor": z.read("sources/receptor.pdb").decode("ascii"),
                "reference": z.read("sources/reference.sdf").decode(),
                "poses": z.read("docking/poses.pdbqt").decode().split("ENDMDL")[:-1],
            }
            if "docking/poses.pdbqt" in z.namelist()
            else None,
            "ranking": preview_table(z, "tables/ranking.csv"),
            "terms": preview_table(z, "tables/enrichment.csv", by_collection=True),
            "literature": preview_table(z, "tables/citations.csv", limit=50),
            "screen": {
                "flow": preview_table(z, "tables/screen_flow.csv"),
                "shortlist": preview_table(z, "tables/screen_shortlist.csv", limit=50),
                "predictions": preview_table(z, "tables/screen_predictions.csv", limit=50),
            }
            if "tables/screen_shortlist.csv" in z.namelist()
            else None,
            "sources": json.loads(z.read("source-index.json")),
        }


def preview_table(z, name, by_collection=False, limit=10):
    import csv
    import io

    if name not in z.namelist():
        return []
    with z.open(name) as f:
        rows = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
        picked = []
        counts = {}
        for row in rows:
            group = row["collection"] if by_collection else "all"
            if counts.get(group, 0) < limit:
                picked.append(row)
                counts[group] = counts.get(group, 0) + 1
            if not by_collection and len(picked) >= limit:
                break
        return picked


@app.get("/api/projects/{key}/tasks/{task}/artifacts")
def artifacts(key: str, task: str):
    """What the archive contains, grouped by purpose — read, never recomputed."""
    try:
        return paper_outputs.scan(result_path(key, task))
    except ValueError as exc:  # duplicate or unsafe member names
        raise HTTPException(422, str(exc)) from None


@app.get("/api/projects/{key}/tasks/{task}/artifact")
def artifact(key: str, task: str, path: str, download: bool = False):
    """Serve one archive member.

    Only members that exist in this task's archive can be requested, paths are
    validated, and anything a browser could execute is served as an attachment
    under a sandboxing CSP — an uploaded SVG must not become script in the
    studio's origin.
    """
    archive = result_path(key, task)
    try:
        data, truncated = paper_outputs.read_member(archive, path)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except KeyError:
        raise HTTPException(404, "归档中没有该成员")

    suffix = PurePosixPath(path).suffix.lstrip(".").lower()
    media = paper_outputs.INLINE_TYPES.get(suffix, "application/octet-stream")
    inline = (
        not download
        and suffix in {"png", "svg", "pdf", "md", "csv", "json"}
    )
    filename = PurePosixPath(path).name
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src data:",
        "Content-Disposition": (
            f"inline; filename*=UTF-8''{_quoted(filename)}"
            if inline
            else f"attachment; filename*=UTF-8''{_quoted(filename)}"
        ),
    }
    if truncated:
        headers["X-YCG-Truncated"] = "true"
    return Response(content=data, media_type=media, headers=headers)


def _quoted(name):
    from urllib.parse import quote

    return quote(name, safe="")


@app.get("/api/resolve/target")
def resolve_target(symbol: str | None = None, uniprot: str | None = None):
    """Look a target up across UniProt, Ensembl and ChEMBL.

    Read-only and side-effect free: it resolves identifiers, it does not start a
    study. Whatever could not be resolved is returned as a problem naming the
    endpoint, so a caller never sees a blank field and assumes absence.
    """
    if not symbol and not uniprot:
        raise HTTPException(422, "需要 symbol 或 uniprot 之一")
    # Reuse the entity layer's pattern: a second copy of an accession grammar is a
    # second place for it to drift.
    if uniprot and not entities.UNIPROT.match(uniprot):
        raise HTTPException(422, "UniProt 登录号格式不合法")
    if symbol and not re.fullmatch(r"[A-Za-z0-9\-\.]{1,32}", symbol):
        raise HTTPException(422, "基因符号格式不合法")
    return resolve.target(symbol, uniprot=uniprot)


@app.get("/api/resolve/disease")
def resolve_disease(name: str):
    """Resolve a disease name to DOID / EFO / MONDO, exact labels only."""
    cleaned = name.strip()
    if len(cleaned) < 3:
        raise HTTPException(422, "疾病名称至少 3 个字符")
    if len(cleaned) > 200:
        raise HTTPException(422, "疾病名称过长")
    return resolve.disease(cleaned)


class GeoImport(BaseModel):
    """Import one GEO series into a project as the two omics uploads.

    ``group_rule`` is required and explicit: the platform will not turn sample
    titles into groups on its own, because that decision sets every downstream
    p-value.
    """

    model_config = ConfigDict(extra="forbid")
    gse: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^GSE\d{2,7}$")]
    group_rule: dict[str, str]
    drop_unmatched: bool = False


@app.get("/api/geo/search")
def geo_search(q: str, retmax: int = 5):
    """Search GEO series. Read-only; nothing is stored."""
    cleaned = q.strip()
    if len(cleaned) < 3:
        raise HTTPException(422, "检索词至少 3 个字符")
    if not 1 <= retmax <= 20:
        raise HTTPException(422, "retmax 必须在 1 与 20 之间")
    try:
        return omics_geo.search(cleaned, retmax=retmax)
    except omics_geo.GeoError as exc:
        raise HTTPException(422, str(exc)) from exc
    except DataServiceError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/geo/series/{gse}")
def geo_series(gse: str, max_rows: int = 200):
    """Metadata and grouping candidates for one series, with a bounded preview."""
    if not 1 <= max_rows <= 2000:
        raise HTTPException(422, "max_rows 必须在 1 与 2000 之间")
    try:
        series = omics_geo.fetch(gse, max_rows=max_rows)
    except omics_geo.GeoError as exc:
        raise HTTPException(422, str(exc)) from exc
    except DataServiceError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {
        "gse": series["gse"],
        "title": series["title"],
        "platform": series["platform"],
        "pubmed": series["pubmed"],
        "n_samples": series["n_samples"],
        "n_probes": series["n_probes"],
        "truncated": series["truncated"],
        "source": series["source"],
        "candidates": omics_geo.group_candidates(series),
        "samples": [
            {
                "gsm": sample["gsm"],
                "title": sample["title"],
                "characteristics": sample["characteristics"],
            }
            for sample in series["samples"][:50]
        ],
    }


@app.post("/api/projects/{key}/geo", status_code=201)
def geo_import(key: str, form: GeoImport):
    """Fetch a series and store it as the omics route's two uploads."""
    project(key)
    from v3 import omics as om

    try:
        series = omics_geo.fetch(form.gse)
        matrix_csv, groups_csv, report = omics_geo.to_uploads(
            series, form.group_rule, drop_unmatched=form.drop_unmatched
        )
        frame = om.parse_matrix(matrix_csv)
        om.parse_groups(groups_csv, list(frame.columns))
    except omics_geo.GeoError as exc:
        raise HTTPException(422, str(exc)) from exc
    except om.OmicsError as exc:
        raise HTTPException(422, f"GEO 数据无法被组学路线解析：{exc}") from exc
    except DataServiceError as exc:
        raise HTTPException(503, str(exc)) from exc
    store.add_upload(
        key, "expression", matrix_csv,
        {"source": f"geo:{form.gse}", "created": store.now(),
         "n_features": int(frame.shape[0]), "n_samples": int(frame.shape[1])},
    )
    store.add_upload(
        key, "samples", groups_csv,
        {"source": f"geo:{form.gse}", "created": store.now(), **report["group_sizes"]},
    )
    return {"gse": form.gse, "report": report,
            "n_features": int(frame.shape[0]), "n_samples": int(frame.shape[1])}


@app.get("/api/projects/{key}/tasks/{task}/eln")
def eln_export(key: str, task: str, operator: str | None = None,
               instrument: str | None = None):
    """Export one completed experiment as a ``ycg.eln/1`` record.

    Only reviewed measurements are included, and the record states that no
    instrument is connected — the platform did not run the experiment.
    """
    from v3 import eln

    try:
        record = eln.build(key, task, operator=operator, instrument=instrument)
    except eln.ElnError as exc:
        message = str(exc)
        code = 404 if "找不到任务" in message else 409
        raise HTTPException(code, message) from exc
    return record


if (ROOT / "frontend/dist/index.html").is_file():
    app.mount(
        "/", StaticFiles(directory=ROOT / "frontend/dist", html=True), name="studio"
    )
