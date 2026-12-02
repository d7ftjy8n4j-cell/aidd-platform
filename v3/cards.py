"""Dataset and model cards: the metadata a third party needs before using a score.

A prediction on its own is not evidence. What makes a number reviewable is the
answer to a fixed set of questions: which target, which endpoint, which data
snapshot, which features in which order, which split, how well it did on
structures it never saw, whether the probability means anything, where it stops
being applicable, and what it must not be used for.

This module produces those two documents as archive members:

    cards/dataset-card.json    what the training data was
    cards/model-card.json      what the model is, and what it is not
    cards/model-card.md        the same, readable without a parser

Design rules:

* **No invented values.** Every field is either measured by the caller or is an
  explicit `not_run` / `not_estimable` marker. A missing external validation is
  recorded as not run — never as "good".
* **Deterministic bytes.** No clock, no host name, fixed key order and
  separators, so the same run gives the same card and the digest is stable.
* **Validation at the boundary.** A card missing target, features or split
  raises instead of silently shipping an incomplete claim.
"""

import hashlib
import json

SCHEMA = "ycg-card/1"

DATASET_KIND = "dataset"
MODEL_KIND = "model"

#: Frozen identity of the only target this platform has trained a model for.
#: Kept here so a card cannot claim a target the exporter does not know.
TARGETS = {
    "CHEMBL203": {"uniprot": "P00533", "gene": "EGFR", "organism": "Homo sapiens"},
}

CALIBRATION_STATES = ("uncalibrated", "calibrated", "not_estimable")

EXTERNAL_STATES = ("evaluated", "not_run_in_this_archive", "not_estimable")


class CardError(ValueError):
    """Raised when a card would be published with a missing or invalid field."""


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise CardError(f"{field} 必须是非空字符串，实际为 {value!r}")
    return value.strip()


def _integer(value, field):
    if isinstance(value, bool) or not isinstance(value, int):
        raise CardError(f"{field} 必须是整数，实际为 {value!r}")
    if value < 0:
        raise CardError(f"{field} 不能为负，实际为 {value}")
    return value


def _number_or_none(value, field):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CardError(f"{field} 必须是数值或 null，实际为 {value!r}")
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise CardError(f"{field} 必须是有限数值，实际为 {value}")
    return value


def _texts(values, field, allow_empty=False):
    if not isinstance(values, (list, tuple)):
        raise CardError(f"{field} 必须是字符串列表，实际为 {type(values).__name__}")
    out = [_text(v, f"{field}[{i}]") for i, v in enumerate(values)]
    if not out and not allow_empty:
        raise CardError(f"{field} 不能为空：卡片必须声明自身的局限")
    return out


def _mapping(value, field):
    if not isinstance(value, dict) or not value:
        raise CardError(f"{field} 必须是非空对象")
    return value


def _target(target):
    info = TARGETS.get(target)
    if info is None:
        raise CardError(f"未登记的靶点 {target!r}：模型卡不允许声明平台未训练过的靶点")
    return {"chembl_id": target, **info}


def digest(document):
    """Stable SHA-256 of a card, over the same canonical bytes that get archived."""
    return hashlib.sha256(dumps(document)).hexdigest()


def dumps(document):
    return (
        json.dumps(
            document, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    ).encode()


# ------------------------------------------------------------------ dataset


def dataset_card(
    *,
    name,
    source,
    target,
    endpoint,
    labels,
    counts,
    cleaning,
    split,
    licence,
    limitations,
    member=None,
):
    """Describe one training snapshot.

    ``source``      url / method / retrieved_utc / sha256 of the bytes used
    ``endpoint``    activity_type, unit and the arithmetic that defines pActivity
    ``labels``      positive / negative / excluded definitions
    ``counts``      rows_in_file, molecules_after_cleaning, train, test, test_positive
    ``cleaning``    ordered de-duplication and filtering stages actually applied
    ``split``       method text plus shared_scaffolds measured by the caller
    """
    source = _mapping(source, "source")
    endpoint = _mapping(endpoint, "endpoint")
    labels = _mapping(labels, "labels")
    counts = _mapping(counts, "counts")
    split = _mapping(split, "split")
    if not isinstance(cleaning, (list, tuple)) or not cleaning:
        raise CardError("cleaning 必须列出清洗阶段，不能为空")

    document = {
        "schema": SCHEMA,
        "kind": DATASET_KIND,
        "name": _text(name, "name"),
        "target": _target(_text(target, "target")),
        "endpoint": {
            "activity_type": _text(endpoint.get("activity_type"), "endpoint.activity_type"),
            "unit": _text(endpoint.get("unit"), "endpoint.unit"),
            "definition": _text(endpoint.get("definition"), "endpoint.definition"),
        },
        "labels": {
            key: _text(labels.get(key), f"labels.{key}")
            for key in ("positive", "negative", "excluded")
        },
        "source": {
            "url": _text(source.get("url"), "source.url"),
            "method": _text(source.get("method"), "source.method"),
            "retrieved_utc": _text(source.get("retrieved_utc"), "source.retrieved_utc"),
            "sha256": _text(source.get("sha256"), "source.sha256"),
        },
        "counts": {
            key: _integer(counts.get(key), f"counts.{key}")
            for key in (
                "rows_in_file",
                "molecules_after_cleaning",
                "train",
                "test",
                "test_positive",
            )
        },
        "cleaning": [dict(stage) if isinstance(stage, dict) else {"stage": _text(stage, "cleaning[]")}
                     for stage in cleaning],
        "split": {
            "method": _text(split.get("method"), "split.method"),
            "shared_scaffolds": _integer(
                split.get("shared_scaffolds"), "split.shared_scaffolds"
            ),
        },
        "licence": _text(licence, "licence"),
        "limitations": _texts(limitations, "limitations"),
    }
    if member is not None:
        document["provenance"] = {"archive_member": _text(member, "member")}
    return document


# -------------------------------------------------------------------- model


def model_card(
    *,
    model_sha256,
    route,
    target,
    endpoint,
    threshold,
    features,
    feature_source,
    hyperparameters,
    dataset,
    metrics,
    calibration,
    applicability_domain,
    intended_use,
    out_of_scope,
    limitations,
    external_validation=None,
    member=None,
):
    """Describe one trained model and the evidence behind it.

    ``external_validation`` is a dict. When omitted the card records
    ``not_run_in_this_archive`` together with the route where the frozen model is
    checked, because "not evaluated here" must never read as "passed".
    """
    dataset = _mapping(dataset, "dataset")
    metrics = _mapping(metrics, "metrics")
    calibration = _mapping(calibration, "calibration")
    applicability_domain = _mapping(applicability_domain, "applicability_domain")

    state = _text(calibration.get("state"), "calibration.state")
    if state not in CALIBRATION_STATES:
        raise CardError(f"calibration.state 必须是 {CALIBRATION_STATES} 之一，实际为 {state!r}")
    if state == "calibrated":
        # A calibration claim without the fitted transform and its evidence is
        # exactly the failure mode the card exists to prevent.
        _text(calibration.get("method"), "calibration.method")
        _mapping(calibration.get("evidence"), "calibration.evidence")
    if state == "not_estimable":
        _text(calibration.get("reason"), "calibration.reason")

    if external_validation is None:
        external_validation = {
            "state": "not_run_in_this_archive",
            "route": "egfr_external",
            "note": (
                "本次训练没有对外部测定做核验；冻结模型的外部核验在 egfr_external "
                "路线单独归档。不要把本次骨架留出的 AUC 当作外部预测性能。"
            ),
        }
    else:
        external_validation = _mapping(external_validation, "external_validation")
        ext_state = _text(external_validation.get("state"), "external_validation.state")
        if ext_state not in EXTERNAL_STATES:
            raise CardError(
                f"external_validation.state 必须是 {EXTERNAL_STATES} 之一，实际为 {ext_state!r}"
            )
        external_validation = {**external_validation, "state": ext_state}

    document = {
        "schema": SCHEMA,
        "kind": MODEL_KIND,
        "model_id": _text(model_sha256, "model_sha256"),
        "route": _text(route, "route"),
        "task": "binary activity classification",
        "target": _target(_text(target, "target")),
        "endpoint": _text(endpoint, "endpoint"),
        "threshold": _number_or_none(threshold, "threshold"),
        "features": {
            "ordered": _texts(features, "features"),
            "source": _text(feature_source, "feature_source"),
            "note": "顺序即列顺序；换序会让同一分子得到不同分数，因此随卡片固化。",
        },
        "hyperparameters": _mapping(hyperparameters, "hyperparameters"),
        "training_data": {
            "card_sha256": _text(dataset.get("card_sha256"), "dataset.card_sha256"),
            "member": _text(dataset.get("member"), "dataset.member"),
            "split": _text(dataset.get("split"), "dataset.split"),
            "n_train": _integer(dataset.get("n_train"), "dataset.n_train"),
            "n_test": _integer(dataset.get("n_test"), "dataset.n_test"),
            "n_test_positive": _integer(
                dataset.get("n_test_positive"), "dataset.n_test_positive"
            ),
        },
        "metrics": {
            key: _number_or_none(metrics.get(key), f"metrics.{key}")
            for key in ("roc_auc", "average_precision", "balanced_accuracy")
        },
        "metrics_note": (
            "骨架留出指标；同一历史快照内部的结构外推，不包括前瞻验证、"
            "时间外推或跨实验室可迁移性。"
        ),
        "calibration": dict(calibration),
        "applicability_domain": dict(applicability_domain),
        "external_validation": external_validation,
        "intended_use": _texts(intended_use, "intended_use"),
        "out_of_scope": _texts(out_of_scope, "out_of_scope"),
        "limitations": _texts(limitations, "limitations"),
    }
    if member is not None:
        document["provenance"] = {"archive_member": _text(member, "member")}
    return document


# ------------------------------------------------------------------ render


def _fmt(value):
    if value is None:
        return "不可估计"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def to_markdown(card):
    """Render either card kind without a parser. Deterministic."""
    if not isinstance(card, dict) or card.get("schema") != SCHEMA:
        raise CardError("只有本模块生成的卡片可以渲染")
    target = card.get("target") or {}
    lines = []
    if card["kind"] == DATASET_KIND:
        lines.append(f"# 数据集卡 · {card['name']}")
        lines.append("")
        lines.append(f"- 靶点：{target.get('gene')} / {target.get('uniprot')} / {target.get('chembl_id')}")
        end = card["endpoint"]
        lines.append(f"- 终点：{end['activity_type']}（{end['unit']}）；{end['definition']}")
        lab = card["labels"]
        lines.append(f"- 标签：阳性 = {lab['positive']}；阴性 = {lab['negative']}；排除 = {lab['excluded']}")
        src = card["source"]
        lines.append(f"- 来源：{src['url']}（{src['method']}，抓取于 {src['retrieved_utc']}）")
        lines.append(f"- 快照 SHA-256：`{src['sha256']}`")
        counts = card["counts"]
        lines.append(
            f"- 计数：文件 {counts['rows_in_file']} 行 → 清洗后 {counts['molecules_after_cleaning']} 个分子"
            f"（训练 {counts['train']}、测试 {counts['test']}，测试阳性 {counts['test_positive']}）"
        )
        lines.append(f"- 划分：{card['split']['method']}；骨架交集 {card['split']['shared_scaffolds']}")
        lines.append(f"- 许可：{card['licence']}")
        lines.append("")
        lines.append("## 清洗阶段")
        for stage in card["cleaning"]:
            lines.append(f"- `{json.dumps(stage, ensure_ascii=False, sort_keys=True)}`")
        lines.append("")
        lines.append("## 局限")
        lines.extend(f"- {item}" for item in card["limitations"])
        return "\n".join(lines) + "\n"

    if card["kind"] == MODEL_KIND:
        data = card["training_data"]
        lines.append(f"# 模型卡 · {target.get('gene')} · {card['endpoint']}")
        lines.append("")
        lines.append(f"- 模型 ID：`{card['model_id']}`")
        lines.append(f"- 路线：`{card['route']}`；任务：{card['task']}；判定阈值：{_fmt(card['threshold'])}")
        lines.append(f"- 特征（顺序固化，共 {len(card['features']['ordered'])} 项）："
                     f"{', '.join(card['features']['ordered'])}")
        lines.append(f"- 训练数据卡：`{data['card_sha256']}`（{data['member']}）")
        lines.append(f"- 划分：{data['split']}；训练 {data['n_train']}、测试 {data['n_test']}"
                     f"（阳性 {data['n_test_positive']}）")
        m = card["metrics"]
        lines.append(
            f"- 骨架留出：ROC-AUC {_fmt(m['roc_auc'])}、平均精确率 {_fmt(m['average_precision'])}、"
            f"平衡准确率 {_fmt(m['balanced_accuracy'])}"
        )
        lines.append(f"- 说明：{card['metrics_note']}")
        cal = card["calibration"]
        lines.append(f"- 概率校准：`{cal['state']}`"
                     + (f"；{cal['method']}" if cal.get("method") else ""))
        dom = card["applicability_domain"]
        lines.append(f"- 适用域：{dom.get('rule')}")
        ext = card["external_validation"]
        lines.append(f"- 外部核验：`{ext['state']}`" + (f"；{ext['route']}" if ext.get("route") else ""))
        if ext.get("note"):
            lines.append(f"  - {ext['note']}")
        for key in ("pooled", "stress", "gates", "screening_gate_passed"):
            if key in ext:
                value = ext[key]
                lines.append(f"  - {key}: `{json.dumps(value, ensure_ascii=False, sort_keys=True)}`")
        lines.append("")
        lines.append("## 适用用途")
        lines.extend(f"- {item}" for item in card["intended_use"])
        lines.append("")
        lines.append("## 明确不适用")
        lines.extend(f"- {item}" for item in card["out_of_scope"])
        lines.append("")
        lines.append("## 局限")
        lines.extend(f"- {item}" for item in card["limitations"])
        return "\n".join(lines) + "\n"

    raise CardError(f"未知卡片类型 {card['kind']!r}")
