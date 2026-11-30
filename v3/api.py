"""Loopback-only, single-user project and research API."""

import json
from typing import Annotated, Literal
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware
from v3 import store
from v3.planner import Plan, propose, route_issue
from v3.science import ROOT, ROUTES

app = FastAPI(title="YCG Research Studio", version="3.0-p0")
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


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Plan
    reviewer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


@app.get("/api/routes")
def routes():
    return ROUTES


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


@app.post("/api/projects/{key}/approve", status_code=201)
def approve(key: str, form: Approval):
    try:
        return {"task_id": store.submit(key, form.plan.model_dump(), form.reviewer)}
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
            "sources": json.loads(z.read("source-index.json")),
        }


if (ROOT / "frontend/dist/index.html").is_file():
    app.mount(
        "/", StaticFiles(directory=ROOT / "frontend/dist", html=True), name="studio"
    )
