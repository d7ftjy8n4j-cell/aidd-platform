"""A model may propose a reviewable plan, and may look at what the platform offers.

Nothing else. The proposal is a *decision for a human*, not an execution: the
plan goes to a reviewer, and only an approved plan can queue a task. The one
read-only tool (`describe_routes`) exists so the model can see the routes this
platform can actually run instead of guessing at them.

The loop is bounded. A model that keeps asking for reads instead of deciding is
stopped after `MAX_TOOL_ROUNDS` and reported as a failure — not retried until
something falls out.
"""

import json
from datetime import datetime, timezone
from typing import Literal

import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from v3 import providers, toolregistry

# Kept as module constants so an existing caller or test that imports them keeps
# working; the values live in `providers`.
DEFAULT_MAX_TOKENS = providers.DEFAULT_MAX_TOKENS
MIN_MAX_TOKENS = providers.MIN_MAX_TOKENS
MAX_MAX_TOKENS = providers.MAX_MAX_TOKENS

#: How many model turns may be spent on read-only tools before a decision.
MAX_TOOL_ROUNDS = 3


class Hypothesis(BaseModel):
    """One competing scientific hypothesis, with the evidence for and against it.

    `supporting` and `contradicting` name evidence *files* in the project's
    archive, not conclusions. A hypothesis with neither is not a hypothesis the
    platform can hand on; `insufficient_evidence` says so explicitly instead of
    leaving the reviewer to guess.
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
        "network", "redock", "literature", "omics", "md", "docking_batch",
        "gnn", "generate",
        "unsupported",
    ]
    rationale: str = Field(min_length=1, max_length=600)
    #: Competing hypotheses the plan intends to discriminate between. A plan
    #: may state one, but then it has to say why that one was chosen.
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=4)
    #: Why the selected route discriminates between the stated hypotheses.
    discrimination: str = Field(default="", max_length=600)


def max_tokens() -> int:
    """Completion budget, overridable via YCG_LLM_MAX_TOKENS."""
    return providers.max_tokens()


INSTRUCTION = (
    "Select a route using propose_plan. If you are unsure which routes exist, "
    "call describe_routes first; it is read-only and returns the routes this "
    "platform can actually execute. "
    "For licorice (甘草) plus type 2 diabetes (糖尿病) choose herb_disease. "
    "For the archived human EGFR reference compound alone choose target. "
    "For independent-assay EGFR validation, calibration or applicability domain choose egfr_external. "
    "For training or internal scaffold validation choose egfr_rf. "
    "For screening a compound collection / ranking candidates / shortlisting molecules against EGFR choose screen. "
    "For searching published literature and checking PMIDs choose literature. "
    "For an uploaded expression matrix choose omics. "
    "For a short molecular dynamics run on uploaded structures choose md. "
    "Choose network for licorice and type 2 diabetes STRING or enrichment; "
    "choose redock only for DAPK1 5AUW quercetin redocking. Otherwise choose unsupported. "
    "Write a short reason. Only propose the plan; you cannot run anything."
)


def _name_of(call: dict) -> str:
    return ((call or {}).get("function") or {}).get("name") or ""


def propose(question: str, transport=None, provider=None) -> dict:
    """Ask the model for a plan, executing only read-only tools on the way.

    Returns the validated plan plus what it cost: provider, model, usage, the
    ledger entry, and a log of any read-only tool that was executed.
    """
    try:
        resolved = provider or providers.resolve()
        toolregistry.ensure_builtins()
        tools = toolregistry.schema_list()
        messages = [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": question},
        ]
        calls_log: list[dict] = []

        for round_index in range(1, MAX_TOOL_ROUNDS + 1):
            answer = providers.chat(resolved, messages, tools, "auto", transport)
            raw = answer["raw"]
            choice = raw["choices"][0]
            finish = choice.get("finish_reason")
            message = choice.get("message") or {}
            calls = message.get("tool_calls") or []

            # Distinguish "the budget ran out" from "the model ignored the tool".
            # Both end with no usable plan, but the fix is completely different.
            if finish == "length":
                raise RuntimeError(
                    "模型输出被截断（finish_reason=length，"
                    f"max_tokens={answer['request']['max_tokens']}）。"
                    "推理模型会把思考计入该预算，请调大 YCG_LLM_MAX_TOKENS 或改用非推理模型。"
                )
            if not calls:
                raise RuntimeError(
                    f"模型未返回工具调用（finish_reason={finish}）；"
                    "请确认该模型支持 function calling。"
                )

            requested = [_name_of(call) for call in calls]
            if "propose_plan" in requested:
                if len(calls) != 1:
                    raise ValueError("一次回复只接受一个 propose_plan 调用")
                plan = toolregistry.dispatch("propose_plan", calls[0]["function"]["arguments"])["plan"]
                return {
                    "plan": plan,
                    "call": calls[0],
                    "model": raw.get("model", resolved.model),
                    "provider": answer["provider"],
                    "provider_id": raw.get("id"),
                    "usage": raw.get("usage"),
                    "ledger": answer["ledger"],
                    "request": answer["request"],
                    "rounds": round_index,
                    "read_tool_calls": calls_log,
                    "generated_utc": datetime.now(timezone.utc).isoformat(),
                }

            # Only read-authority tools may run mid-conversation.
            messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content") or "",
                    "tool_calls": calls,
                }
            )
            for call in calls:
                name = _name_of(call)
                entry = toolregistry.tool(name)  # raises UnknownTool
                if entry.authority != toolregistry.READ:
                    raise ValueError(
                        f"工具 {name} 的权限是 {entry.authority}，不能在对话中执行"
                    )
                result = toolregistry.dispatch(name, call["function"].get("arguments") or "{}")
                calls_log.append({"round": round_index, "tool": name, "authority": entry.authority})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        raise RuntimeError(
            f"模型连续 {MAX_TOOL_ROUNDS} 轮只要求只读工具，未给出计划；"
            "已停止而不是无限重试。"
        )
    except (
        requests.RequestException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        ValidationError,
        providers.ProviderError,
        providers.BudgetExceeded,
        toolregistry.UnknownTool,
        toolregistry.AuthorityError,
    ) as exc:
        if isinstance(exc, (providers.BudgetExceeded,)):
            raise
        raise RuntimeError(
            f"研究计划未生成，请核对模型服务与工具调用支持 ({type(exc).__name__}: {exc})"
        ) from exc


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
        named = item.get("supporting") or item.get("contradicting")
        status = item.get("status") or "insufficient_evidence"
        if not named and status != "insufficient_evidence":
            # 自称 supported/contradicted 却点不出任何证据文件，是站不住的结论，
            # 不是可以放行的探索性假设，这里必须拦。
            return (
                f"假设「{item.get('statement', '')[:40]}…」标注为 {status}，"
                "但没有列出任何证据文件。请补充 supporting/contradicting，"
                "或改回 insufficient_evidence 表示尚未取得证据。"
            )
    return None
