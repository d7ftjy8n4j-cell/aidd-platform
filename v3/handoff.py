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
ROUTES = frozenset(
    {"network", "target", "herb_disease", "egfr_rf", "egfr_external", "redock", "screen"}
)
SHA256 = re.compile(r"^[0-9a-f]{64}$")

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


def proposition(key, statement, falsifier, supported_by):
    """One testable claim plus the observation that would refute it."""
    if not re.fullmatch(r"H[1-9]", key):
        raise HandoffError(f"命题编号必须形如 H1：{key!r}")
    return {
        "id": key,
        "statement": _text(statement, f"{key}.statement"),
        "falsifier": _text(falsifier, f"{key}.falsifier"),
        "supported_by": _text(supported_by, f"{key}.supported_by", limit=120),
    }


def assay(category, purpose, readout):
    """A measurement *category*. Never a protocol, never a dose, never an n."""
    return {
        "category": _text(category, "assay.category", limit=120),
        "purpose": _text(purpose, "assay.purpose"),
        "readout": _text(readout, "assay.readout"),
    }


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
    if len(review_items) > MAX_REVIEW_ITEMS:
        raise HandoffError(f"审核项数量超过 {MAX_REVIEW_ITEMS}")

    known = set(evidence)
    for item in propositions:
        if item["supported_by"] not in known:
            raise HandoffError(
                f"{item['id']} 引用了不存在的证据文件：{item['supported_by']}"
            )

    primary = propositions[0]["supported_by"]
    evidence_id = digest(evidence[primary])
    if not SHA256.match(evidence_id):  # defensive: digest() must be sha256 hex
        raise HandoffError("证据摘要格式无效")

    bindings = {}
    for name in sorted({p["supported_by"] for p in propositions}):
        bindings[name] = digest(evidence[name])

    doc = {
        "schema": SCHEMA,
        "route": route,
        "status": STATUS,
        "evidence_id": evidence_id,
        "primary_evidence": primary,
        "evidence_bindings": bindings,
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
    bindings = doc.get("evidence_bindings") or {}
    for item in doc["propositions"]:
        if item["supported_by"] not in bindings:
            raise HandoffError(f"命题 {item['id']} 的证据未绑定摘要")
    if doc.get("signature", {}).get("signed_by_platform") is not False:
        raise HandoffError("平台不得声称已签署实验交接")
    return True
