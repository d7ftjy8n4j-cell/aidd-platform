"""Which roles a question needs, and why the others do not.

The directive asks the platform to say three things, not one: which analyses it
will run, **why** those, and **why it skipped the rest**. A list of steps without
the skip reasons is how a workstation silently turns every study into the same
five-step pipeline.

So the output is deliberately full coverage: every role appears exactly once,
either in ``steps`` or in ``skipped``, each with a concrete reason that names its
trigger (the route or the words that caused it). ``steps ∪ skipped`` equals all
eight roles — there is no third state where a role was quietly forgotten.

Scope limits, stated rather than implied:

* selection here is **deterministic rules**, not a model call. It is auditable and
  costs nothing, which is what you want for the step that decides what to spend
  money on. A model may later reorder or veto, but it must not be the only thing
  deciding.
* the only reasons to block outright are the ones the platform genuinely cannot
  honour: clinical conclusions and unregistered routes. Blocking is not used for
  "I am unsure".
"""

from __future__ import annotations

from v3 import agents

#: Roles that every study needs, whatever the route: something has to frame the
#: question, and something has to audit the result before a human signs it.
CORE_ROLES = ("hypothesis", "reviewer")

#: Route → the extra roles that route genuinely needs.
ROUTE_ROLES: dict[str, tuple[str, ...]] = {
    "herb_disease": ("literature", "pharmacology", "wet_lab"),
    "network": ("literature", "pharmacology", "wet_lab"),
    "target": ("pharmacology", "wet_lab"),
    "egfr_rf": ("drug_discovery", "wet_lab"),
    "gnn": ("drug_discovery", "wet_lab"),
    "screen": ("drug_discovery", "wet_lab"),
    "generate": ("drug_discovery", "wet_lab"),
    "egfr_external": ("drug_discovery", "wet_lab"),
    "literature": ("literature",),
    "omics": ("omics", "wet_lab"),
    "redock": ("structure", "wet_lab"),
    "docking_batch": ("structure", "wet_lab"),
    "md": ("structure", "wet_lab"),
}

#: Keyword → role, for questions whose route is absent or generic. Keywords are
#: matched literally on the question text; each hit is reported with the word.
KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("文献", "报道", "已发表", "机制", "综述"), "literature"),
    (("成分", "中药", "复方", "配伍", "靶点"), "pharmacology"),
    (("表达", "组学", "转录", "差异基因", "RNA"), "omics"),
    (("模型", "预测", "筛选", "生成", "机器学习", "活性"), "drug_discovery"),
    (("对接", "结构", "口袋", "动力学", "结合自由能"), "structure"),
    (("实验", "验证", "细胞", "动物", "湿实验"), "wet_lab"),
)

#: Requests the platform will not dress up as something it can answer.
BLOCKING: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("临床疗效", "临床有效性", "能治好", "治愈率", "毒副作用", "安全性证明"),
        "本平台不产出临床疗效、毒性或安全性结论；这类问题需要临床试验而非计算。",
    ),
    (
        ("保证有效", "确保成功", "一定能成", "一定有效", "肯定有效",
         "确保有效", "保证治愈", "必定有效"),
        "科研结论不能预先保证；平台只提供可证伪的证据与待验证假设。",
    ),
)

ROLE_ORDER = tuple(role.id for role in agents.ROLES)


def _skip_reason(role: str, route: str | None) -> str:
    if route:
        return f"路线 {route} 不需要{agents.get(role).title}这一步"
    return f"问题没有触发{agents.get(role).title}的条件"


def plan_roles(
    question: str,
    route: str | None = None,
    *,
    has_data: dict | None = None,
) -> dict:
    """Return the role sequence, the skips with reasons, and any hard stop.

    ``has_data`` lets a caller say what is already uploaded (``{"omics": True}``).
    It can only *add* a role, never remove one the route requires — an uploaded
    matrix does not make omics unnecessary, it makes it possible.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("问题不能为空")
    text = question.strip()
    has_data = has_data or {}

    for words, reason in BLOCKING:
        hit = [word for word in words if word in text]
        if hit:
            return {
                "question": text,
                "route": route,
                "blocked": True,
                "blocked_reason": f"{reason}（命中：{'、'.join(hit)}）",
                "steps": [],
                "skipped": [
                    {"role": role, "reason": "问题已被拦截，未进入角色编排"}
                    for role in ROLE_ORDER
                ],
                "review_required": True,
                "review_reason": "被拦截的问题需要研究者改写，而不是继续执行",
            }

    wanted: dict[str, str] = {}
    for role in CORE_ROLES:
        wanted[role] = (
            "先把科学问题转成可证伪假设"
            if role == "hypothesis"
            else "任何进入执行的计划都必须先被审查"
        )

    if route:
        if route not in ROUTE_ROLES:
            raise ValueError(f"未知研究路线：{route!r}")
        for role in ROUTE_ROLES[route]:
            wanted.setdefault(role, f"路线 {route} 需要{agents.get(role).title}")

    for words, role in KEYWORDS:
        hit = [word for word in words if word in text]
        if hit and role not in wanted:
            wanted[role] = f"问题提到「{'、'.join(hit)}」，需要{agents.get(role).title}"

    for role, present in has_data.items():
        if present and role in ROLE_ORDER and role not in wanted:
            wanted[role] = f"已上传{agents.get(role).title}所需数据，可以进入这一步"

    steps = [
        {"order": index + 1, "role": role, "title": agents.get(role).title,
         "reason": wanted[role]}
        for index, role in enumerate(role for role in ROLE_ORDER if role in wanted)
    ]
    skipped = [
        {"role": role, "title": agents.get(role).title, "reason": _skip_reason(role, route)}
        for role in ROLE_ORDER
        if role not in wanted
    ]

    return {
        "question": text,
        "route": route,
        "blocked": False,
        "blocked_reason": None,
        "steps": steps,
        "skipped": skipped,
        "review_required": True,
        "review_reason": "角色序列只是建议；进入执行仍须人工审核计划",
    }


def check(result: dict) -> None:
    """Assert the coverage invariant on an already-computed result.

    Cheap enough to call in tests and in the API, and it fails loudly if someone
    later adds a role to :mod:`v3.agents` without updating this module.
    """
    chosen = [step["role"] for step in result["steps"]]
    dropped = [item["role"] for item in result["skipped"]]
    if set(chosen) & set(dropped):
        raise ValueError(f"同一角色同时被选中与跳过：{sorted(set(chosen) & set(dropped))}")
    if set(chosen) | set(dropped) != set(ROLE_ORDER):
        missing = set(ROLE_ORDER) - (set(chosen) | set(dropped))
        raise ValueError(f"有角色既未被选中也未被跳过：{sorted(missing)}")
    for item in [*result["steps"], *result["skipped"]]:
        if not item.get("reason"):
            raise ValueError(f"角色 {item['role']} 缺少理由")
