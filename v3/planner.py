"""A single tool permission: propose a reviewable plan, with no execution authority."""

import json
import os
from typing import Literal
from datetime import datetime, timezone

import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Hypothesis(BaseModel):
    """One competing scientific hypothesis, with the evidence for and against it.

    `supporting` and `contradicting` name evidence *files* in the project's
    archive, not conclusions. A hypothesis with neither is not a hypothesis the
    platform can hand on; `insufficient_evidence` says so explicitly instead
    of leaving the reviewer to guess.
    """

    model_config = ConfigDict(extra="forbid")
    statement: str = Field(min_length=1, max_length=600)
    supporting: list[str] = Field(default_factory=list, max_length=8)
    contradicting: list[str] = Field(default_factory=list, max_length=8)
    status: Literal["supported", "contradicted", "insufficient_evidence"] = (
        "insufficient_evidence"
    )


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: Literal[
        "herb_disease", "target", "egfr_rf", "screen", "egfr_external",
        "network", "redock", "literature", "omics", "unsupported",
    ]
    rationale: str = Field(min_length=1, max_length=600)
    #: Competing hypotheses the plan intends to discriminate between. A plan
    #: may state one, but then it has to say why that one was chosen.
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=4)
    #: Why the selected route discriminates between the stated hypotheses.
    discrimination: str = Field(default="", max_length=600)


# A reasoning model spends completion budget on its private reasoning before it
# emits the tool call. With the old fixed 240 the call was silently truncated
# (finish_reason="length", no tool_calls) and surfaced as an opaque KeyError.
# Non-reasoning models stop early anyway, so a larger ceiling costs nothing.
DEFAULT_MAX_TOKENS = 1600
MIN_MAX_TOKENS = 64
MAX_MAX_TOKENS = 32_000


def max_tokens() -> int:
    """Completion budget, overridable via YCG_LLM_MAX_TOKENS."""
    raw = os.getenv("YCG_LLM_MAX_TOKENS")
    if raw is None or not raw.strip():
        return DEFAULT_MAX_TOKENS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_TOKENS
    if not MIN_MAX_TOKENS <= value <= MAX_MAX_TOKENS:
        return DEFAULT_MAX_TOKENS
    return value


def propose(question: str) -> dict:
    url = os.getenv("YCG_LLM_BASE_URL", "http://127.0.0.1:18081/v1").rstrip("/")
    token = os.getenv("YCG_LLM_API_KEY")
    model = os.getenv("YCG_LLM_MODEL", "local")
    schema = Plan.model_json_schema()
    tool = {
        "name": "propose_plan",
        "description": "Select a supported study or abstain. No task can run until reviewed.",
        "parameters": schema,
    }
    instruction = (
        "Select a route using propose_plan. For licorice (甘草) plus type 2 diabetes (糖尿病) choose herb_disease. "
        "For the archived human EGFR reference compound alone choose target. For independent-assay EGFR validation, calibration or applicability domain choose egfr_external. For training or internal scaffold validation choose egfr_rf. "
        "For screening a compound collection / ranking candidates / shortlisting molecules against EGFR choose screen. "
        "For searching published literature and checking PMIDs choose literature. "
        "Choose network for licorice and type 2 diabetes STRING or enrichment; choose redock only for DAPK1 5AUW quercetin redocking. Otherwise choose unsupported. "
        "Write a short reason. Only propose the plan."
    )
    body = {
        "model": model,
        "tools": [{"type": "function", "function": tool}],
        "tool_choice": {"type": "function", "function": {"name": "propose_plan"}},
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": question},
        ],
        "temperature": 0,
        "max_tokens": max_tokens(),
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        resp = requests.post(
            url + "/chat/completions", json=body, headers=headers, timeout=(5, 60)
        )
        resp.raise_for_status()
        raw = resp.json()
        choice = raw["choices"][0]
        finish = choice.get("finish_reason")
        message = choice.get("message") or {}
        calls = message.get("tool_calls") or []
        # Distinguish "the budget ran out" from "the model ignored the tool".
        # Both end with no usable plan, but the fix is completely different.
        if finish == "length":
            raise RuntimeError(
                f"模型输出被截断（finish_reason=length，max_tokens={body['max_tokens']}）。"
                "推理模型会把思考计入该预算，请调大 YCG_LLM_MAX_TOKENS 或改用非推理模型。"
            )
        if not calls:
            raise RuntimeError(
                f"模型未返回工具调用（finish_reason={finish}）；请确认该模型支持 function calling。"
            )
        if (
            len(calls) != 1
            or calls[0].get("type") != "function"
            or calls[0].get("function", {}).get("name") != "propose_plan"
        ):
            raise ValueError("模型返回了工具注册表以外的请求")
        plan = Plan.model_validate_json(calls[0]["function"]["arguments"])
    except (
        requests.RequestException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        ValidationError,
    ) as exc:
        raise RuntimeError(
            f"研究计划未生成，请核对模型服务与工具调用支持 ({type(exc).__name__}: {exc})"
        ) from exc
    return {
        "plan": plan.model_dump(),
        "call": calls[0],
        "model": raw.get("model", model),
        "provider_id": raw.get("id"),
        "usage": raw.get("usage"),
        "request": body,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }


def route_issue(question: str, plan: dict) -> str | None:
    """Reject a plan that silently drops an explicitly named herb/disease intersection.

    Also enforces the multiple-hypothesis rule: a plan that states exactly one
    hypothesis must say how the chosen route discriminates it. A single
    hypothesis with no discriminating test is an assertion, not a study, and
    the gate refuses it rather than letting it reach a reviewer unexamined.
    """
    q = question.casefold()
    herb = "甘草" in q or "licorice" in q or "liquorice" in q
    disease = "糖尿病" in q or "diabetes" in q
    network_requested = any(
        term in q for term in ("ppi", "string", "富集", "enrichment")
    )
    if herb and disease and network_requested and plan["route"] == "herb_disease":
        return "问题包含网络或富集分析，请审核包含 STRING 与 GO/KEGG 的路线。"
    if herb and disease and plan["route"] in {"target", "egfr_rf", "egfr_external", "redock"}:
        return "问题同时指定了甘草与糖尿病。当前路线跳过了两者的交集分析，请修改路线，或另建一个仅研究 EGFR 的项目。"

    hypotheses = plan.get("hypotheses") or []
    discrimination = (plan.get("discrimination") or "").strip()
    if len(hypotheses) == 1 and not discrimination:
        return (
            "计划只提出了一条假设，未说明所选路线如何区分它。"
            "请补充第二条竞争假设，或在 discrimination 中写明该路线如何检验这一条。"
        )
    if len(hypotheses) >= 2 and not discrimination:
        return (
            "计划提出了多条竞争假设，但未说明所选路线如何区分它们。"
            "请在 discrimination 中写明该路线如何区分这些假设。"
        )
    for item in hypotheses:
        if not item.get("supporting") and not item.get("contradicting"):
            return (
                f"假设「{item.get('statement', '')[:40]}…」既无支持证据也无反对证据，"
                "请补充证据文件或将其状态标为 insufficient_evidence。"
            )
    return None
