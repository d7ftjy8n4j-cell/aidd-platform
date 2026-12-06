"""Bind a computational result to a reviewable wet-lab handoff.

The platform has no laboratory. It cannot measure a compound, stain a blot or
dose an animal, so this module never writes a protocol. It writes the smallest
honest artifact a wet lab can act on: falsifiable propositions derived from the
computed evidence, the assay categories that could test them, the review steps a
researcher must perform, and the inferences this evidence does not license.

Every handoff is content-addressed. The `evidence_id` is the SHA-256 of the
artifact that carries the numbers, so a reviewer can re-derive it and detect a
silently edited result. A handoff without a resolvable evidence artifact is
rejected rather than emitted.
"""

import math
import re

SCHEMA = "ycg-handoff/1"
STATUS = "awaiting_experimental_review"
#: Version of the Markdown report renderer this code implements.
#: "1" — the route's own report text, nothing appended.
#: "2" — the same text plus the evidence-level paragraph (attach_levels).
#: Archives record the version they were written with; replay applies it
#: instead of pretending an older report is a divergence.
REPORT_RENDER = "2"
LEVEL_PREFIX = "证据等级："
ROUTES = frozenset(
    {
        "network", "target", "herb_disease", "egfr_rf", "egfr_external",
        "redock", "screen", "literature", "omics", "md", "docking_batch",
        "gnn", "generate",
    }
)
SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Evidence levels, ordered from weakest to strongest. A handoff states which
# kind of evidence backs each proposition so a reader never has to guess, and so
# that levels are never summed into a single claim of truth: a database
# association plus a docking pose is still a computational argument, not a
# demonstrated effect.
EVIDENCE_LEVELS = (
    "literature",      # 文献证据
    "database",        # 数据库关联证据
    "omics",           # 组学关联证据
    "ml_prediction",   # 机器学习预测证据
    "structure",       # 结构计算证据
    "biochem",         # 生化实验验证
    "cell",            # 细胞实验验证
    "animal",          # 动物实验验证
    "clinical",        # 临床证据
)
LEVEL_SET = frozenset(EVIDENCE_LEVELS)
LEVEL_LABELS = {
    "literature": "文献证据",
    "database": "数据库关联证据",
    "omics": "组学关联证据",
    "ml_prediction": "机器学习预测证据",
    "structure": "结构计算证据",
    "biochem": "生化实验验证",
    "cell": "细胞实验验证",
    "animal": "动物实验验证",
    "clinical": "临床证据",
}
# Levels that come from an actual measurement rather than a computation.
EXPERIMENTAL_LEVELS = frozenset({"biochem", "cell", "animal", "clinical"})

# A handoff is a scientific claim surface, so bound what one may contain. These
# limits keep a reviewer able to read it in one sitting.
MAX_PROPOSITIONS = 6
MAX_ASSAYS = 6
MAX_REVIEW_ITEMS = 8
MAX_TEXT = 500


class HandoffError(ValueError):
    """The computational evidence cannot be turned into an honest handoff."""


def _text(value, field, *, limit=MAX_TEXT, allow_empty=False):
    if not isinstance(value, str):
        raise HandoffError(f"{field} 必须是字符串")
    text = value.strip()
    if not text and not allow_empty:
        raise HandoffError(f"{field} 不能为空")
    if len(text) > limit:
        raise HandoffError(f"{field} 超过 {limit} 字符")
    return text


def proposition(key, statement, falsifier, supported_by, levels=None):
    """One testable claim plus the observation that would refute it.

    `levels` names the kinds of evidence that back the claim. When omitted the
    level is left empty and `build()` refuses the handoff: a proposition with
    an unstated evidence level is exactly the kind of claim this contract
    exists to prevent.
    """
    if not re.fullmatch(r"H[1-9]", key):
        raise HandoffError(f"命题编号必须形如 H1：{key!r}")
    if levels is None:
        clean_levels = []
    else:
        if isinstance(levels, str):
            levels = [levels]
        if not isinstance(levels, (list, tuple)):
            raise HandoffError(f"{key}.levels 必须是字符串列表")
        clean_levels = []
        for level in levels:
            if level not in LEVEL_SET:
                raise HandoffError(f"{key}.levels 含未知证据等级：{level!r}")
            if level not in clean_levels:
                clean_levels.append(level)
    return {
        "id": key,
        "statement": _text(statement, f"{key}.statement"),
        "falsifier": _text(falsifier, f"{key}.falsifier"),
        "supported_by": _text(supported_by, f"{key}.supported_by", limit=120),
        "evidence_levels": clean_levels,
    }


def assay(category, purpose, readout, *, controls=None, statistics=None,
          sample_size_basis=None, reagents=None, ethics=None):
    """A measurement *category* and the design elements a lab needs to run it.

    The platform still writes no protocol: no dose, no concentration, no
    duration and no absolute sample size. What it does supply is the *shape*
    of the design a reviewer would have to fill in:

    * `controls` — the positive and negative controls the assay needs;
    * `statistics` — the primary and secondary readouts and the planned test;
    * `sample_size_basis` — the effect and power the size should be derived
      from, not a number;
    * `reagents` — the reagents and equipment the assay category implies;
    * `ethics` — the safety and ethics items that must be cleared.

    Every field is optional so a route can state only what it actually knows.
    `validate()` requires the design elements on a handoff, because a
    "suggested assay" that says nothing about controls or statistics is not
    something a lab can act on.
    """
    entry = {
        "category": _text(category, "assay.category", limit=120),
        "purpose": _text(purpose, "assay.purpose"),
        "readout": _text(readout, "assay.readout"),
    }
    for key, value in (
        ("controls", controls),
        ("statistics", statistics),
        ("sample_size_basis", sample_size_basis),
        ("reagents", reagents),
        ("ethics", ethics),
    ):
        if value is None:
            continue
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, (list, tuple)):
            raise HandoffError(f"assay.{key} 必须是字符串或字符串列表")
        entry[key] = [_text(v, f"assay.{key}", limit=300) for v in value]
    return entry


#: The design elements a suggested assay must carry before a reviewer can
#: act on it. A handoff may not ship an assay that names a measurement and
#: nothing else.
REQUIRED_ASSAY_FIELDS = ("controls", "statistics", "sample_size_basis")


def assay_with_design(category, purpose, readout, extra=None):
    """An assay with the shared design elements filled in.

    The templates live in `v3/design.py` so every route proposes the same
    shape of design and the wording stays consistent. `extra` overrides
    individual elements for a route that knows something more specific.
    """
    from v3.design import design_for

    return assay(category, purpose, readout, **design_for(category, extra))


def level_line(doc):
    """One report line naming the evidence levels behind the handoff."""
    summary = doc.get("evidence_levels") or {}
    levels = summary.get("labels") or []
    if not levels:
        return ""
    return "证据等级：" + "、".join(levels) + "。" + summary.get("note", "")


def attach_levels(outputs, doc):
    """Append the evidence-level line to a route's report.

    The report and the handoff must say the same thing: a reader who only
    sees the Markdown must still learn that the claims rest on computation
    rather than on measurements.
    """
    line = level_line(doc)
    report = outputs.get("report.md")
    if not line or report is None:
        return outputs
    outputs["report.md"] = (
        report.decode("utf-8").rstrip() + "\n\n" + line + "\n"
    ).encode("utf-8")
    return outputs


def strip_level_line(raw: bytes) -> bytes:
    """Remove the evidence-level paragraph attach_levels appends.

    Used only when replaying an archive whose renderer predates the paragraph:
    the archive's own renderer is reproduced, not the current one. Anything the
    route itself wrote is left byte-for-byte intact, so a tampered report still
    fails the replay.
    """
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    lines = text.rstrip("\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines or not lines[-1].startswith(LEVEL_PREFIX):
        return raw
    lines.pop()
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines).encode("utf-8")


def build(
    route,
    evidence,
    propositions,
    assays,
    review_items,
    limitation,
    *,
    does_not_establish=None,
    context=None,
):
    """Assemble a validated handoff document.

    `evidence` is a mapping of artifact name to its bytes for the artifacts this
    handoff depends on. The primary evidence id is the SHA-256 of the first
    artifact named by the propositions' `supported_by`, so the binding is
    explicit rather than implied.
    """
    from v3.science import digest  # local import avoids a science<->handoff cycle

    if route not in ROUTES:
        raise HandoffError(f"未知研究路线：{route!r}")
    if not propositions:
        raise HandoffError("交接至少需要一条可证伪命题")
    if len(propositions) > MAX_PROPOSITIONS:
        raise HandoffError(f"命题数量超过 {MAX_PROPOSITIONS}")
    if not assays:
        raise HandoffError("交接至少需要一类建议测定")
    if len(assays) > MAX_ASSAYS:
        raise HandoffError(f"建议测定数量超过 {MAX_ASSAYS}")
    for entry in assays:
        missing = [f for f in REQUIRED_ASSAY_FIELDS if not entry.get(f)]
        if missing:
            raise HandoffError(
                f"建议测定「{entry['category']}」缺少设计要素：{'、'.join(missing)}。"
                "交接必须给出对照、统计计划与样本量依据。"
            )
    if len(review_items) > MAX_REVIEW_ITEMS:
        raise HandoffError(f"审核项数量超过 {MAX_REVIEW_ITEMS}")

    known = set(evidence)
    for item in propositions:
        if item["supported_by"] not in known:
            raise HandoffError(
                f"{item['id']} 引用了不存在的证据文件：{item['supported_by']}"
            )
        if not item.get("evidence_levels"):
            raise HandoffError(f"{item['id']} 未声明证据等级")
        for level in item["evidence_levels"]:
            if level not in LEVEL_SET:
                raise HandoffError(f"{item['id']} 的证据等级非法：{level!r}")

    primary = propositions[0]["supported_by"]
    evidence_id = digest(evidence[primary])
    if not SHA256.match(evidence_id):  # defensive: digest() must be sha256 hex
        raise HandoffError("证据摘要格式无效")

    bindings = {}
    for name in sorted({p["supported_by"] for p in propositions}):
        bindings[name] = digest(evidence[name])

    # Level summary: which kinds of evidence the handoff rests on, and whether
    # any of them is experimental. A handoff whose highest level is
    # computational says so explicitly — that is the whole point of stating
    # levels instead of leaving them implicit.
    levels_present = sorted(
        {level for p in propositions for level in p["evidence_levels"]},
        key=lambda lv: EVIDENCE_LEVELS.index(lv),
    )
    experimental = sorted(set(levels_present) & EXPERIMENTAL_LEVELS)
    summary = {
        "levels_present": levels_present,
        "labels": [LEVEL_LABELS[lv] for lv in levels_present],
        "has_experimental_evidence": bool(experimental),
        "experimental_levels": experimental,
        "computational_only": not experimental,
        "note": (
            "本交接的证据全部来自计算与数据库关联，尚未包含任何实验测量；"
            "命题仍需湿实验验证。"
            if not experimental
            else "本交接包含实验测量证据，但平台本身不签署结论。"
        ),
    }

    doc = {
        "schema": SCHEMA,
        "route": route,
        "status": STATUS,
        "evidence_id": evidence_id,
        "primary_evidence": primary,
        "evidence_bindings": bindings,
        "evidence_levels": summary,
        "propositions": propositions,
        "suggested_assays": assays,
        "review_items": [_text(x, "review_item") for x in review_items],
        "limitation": _text(limitation, "limitation", limit=1000),
        "platform_does_not_establish": [
            _text(x, "does_not_establish", limit=300)
            for x in (
                does_not_establish
                or [
                    "平台不具备实验设备，未执行任何测量",
                    "计算与数据库关联不能确立因果或临床疗效",
                    "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
                ]
            )
        ],
        "signature": {
            "signed_by_platform": False,
            "note": "本文件由计算证据生成，须经研究者审核并签署后才可作为实验依据。",
        },
    }
    if context:
        clean = {}
        for key, value in context.items():
            if value is None:
                continue
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                continue
            clean[str(key)] = value if isinstance(value, (int, float, bool, str)) else str(value)
        if clean:
            doc["context"] = clean
    return doc


def validate(doc):
    """Re-check a handoff read back from an archive. Raises HandoffError."""
    if not isinstance(doc, dict):
        raise HandoffError("交接文件不是对象")
    if doc.get("schema") != SCHEMA:
        raise HandoffError(f"交接文件 schema 不符：{doc.get('schema')!r}")
    if doc.get("route") not in ROUTES:
        raise HandoffError("交接文件路线未知")
    if doc.get("status") != STATUS:
        raise HandoffError("交接文件状态非法")
    if not SHA256.match(str(doc.get("evidence_id", ""))):
        raise HandoffError("交接文件缺少有效证据摘要")
    if not doc.get("propositions"):
        raise HandoffError("交接文件没有命题")
    for item in doc["propositions"]:
        for field in ("id", "statement", "falsifier", "supported_by"):
            if not str(item.get(field, "")).strip():
                raise HandoffError(f"命题缺少 {field}")
        levels = item.get("evidence_levels")
        if not levels:
            raise HandoffError(f"命题 {item.get('id')} 未声明证据等级")
        for level in levels:
            if level not in LEVEL_SET:
                raise HandoffError(f"命题 {item.get('id')} 的证据等级非法：{level!r}")
    summary = doc.get("evidence_levels") or {}
    if not summary.get("levels_present"):
        raise HandoffError("交接文件缺少证据等级汇总")
    bindings = doc.get("evidence_bindings") or {}
    for item in doc["propositions"]:
        if item["supported_by"] not in bindings:
            raise HandoffError(f"命题 {item['id']} 的证据未绑定摘要")
    if doc.get("signature", {}).get("signed_by_platform") is not False:
        raise HandoffError("平台不得声称已签署实验交接")
    for entry in doc.get("suggested_assays") or []:
        missing = [f for f in REQUIRED_ASSAY_FIELDS if not entry.get(f)]
        if missing:
            raise HandoffError(
                f"建议测定「{entry.get('category', '')}」缺少设计要素：{'、'.join(missing)}"
            )
    return True
