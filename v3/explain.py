"""Why did the frozen model score this molecule this way?

SHAP is used here as an *attribution* of the model's own arithmetic, not as a
mechanism. The explainer is :class:`shap.PermutationExplainer` over a callable
that performs exactly the same tree traversal as :func:`v3.model.score_features`;
the background is a deterministic sample of the training set, so the values can
be interpreted as "relative to an average training molecule".

Three properties are enforced and reported rather than assumed:

* **Additivity.** ``base_value + sum(shap)`` must equal the model score. The
  residual is measured per molecule and written into the result; a broken
  explainer is visible instead of silent.
* **Same model.** The callable is not a re-fit; it reads the archived
  ``model.json`` trees. An explanation of a re-trained forest would be an
  explanation of a different model.
* **Determinism.** The permutation sampler is seeded and ``max_evals`` is fixed,
  so the same inputs give the same numbers.

What this does *not* claim: a large SHAP value does not mean the descriptor is
causally responsible for activity, and it says nothing about chemistry outside
the training distribution.
"""

import importlib.util
import math

import numpy as np

from utils.teach_lab import compute_descriptors

DEFAULT_BACKGROUND = 40
DEFAULT_SEED = 7


class ExplainError(ValueError):
    """Raised when an explanation cannot be produced honestly."""


def shap_available():
    return importlib.util.find_spec("shap") is not None


def _vector(card, smiles):
    feats = compute_descriptors(smiles)
    if not feats:
        raise ExplainError("分子无法解析，不能解释")
    values = [feats[name] for name in card["features"]]
    if not all(math.isfinite(value) for value in values):
        raise ExplainError("分子描述符含非有限值，不能解释")
    return np.asarray(values, dtype=float)


def background_matrix(card, smiles_list, limit=DEFAULT_BACKGROUND):
    """Deterministic background sample: the k-th training molecule, not a random draw."""
    ordered = sorted({s for s in smiles_list if isinstance(s, str)})
    if len(ordered) < 2:
        raise ExplainError("背景集至少需要 2 个训练分子")
    step = max(1, len(ordered) // limit)
    chosen = ordered[::step][:limit]
    return np.vstack([_vector(card, s) for s in chosen]), chosen


def explain(card, molecules, training_smiles, *, seed=DEFAULT_SEED, max_evals=None,
            background_limit=DEFAULT_BACKGROUND):
    """Permutation SHAP for a handful of molecules against a training background.

    ``molecules`` is a list of ``{"id": str, "smiles": str}``. Returns the values,
    the per-molecule additivity residual, and the metadata needed to reproduce
    the run.
    """
    if not shap_available():
        raise ExplainError(
            "未安装 shap，无法做模型解释；安装 `pip install shap==0.54.1` 后重试"
        )
    if not molecules:
        raise ExplainError("没有需要解释的分子")
    import shap

    from v3.model import score_features

    background, background_smiles = background_matrix(card, training_smiles, background_limit)
    features = list(card["features"])
    # shap refuses fewer than 2 * features + 1 evaluations; clamp instead of
    # forwarding a value that would raise inside the library, and report the
    # number actually used in library.max_evals.
    evaluations = max(int(max_evals or (2 * len(features) + 1)), 2 * len(features) + 1)

    def score(matrix):
        rows = np.atleast_2d(np.asarray(matrix, dtype=float))
        return np.asarray([score_features(card, row) for row in rows])

    masker = shap.maskers.Independent(background, max_samples=len(background))
    explainer = shap.PermutationExplainer(
        score, masker, feature_names=features, seed=int(seed)
    )

    results, residuals = [], []
    for item in molecules:
        vector = _vector(card, item["smiles"])
        explanation = explainer(vector.reshape(1, -1), max_evals=evaluations)
        values = np.asarray(explanation.values, dtype=float).reshape(-1)
        base = float(np.ravel(explanation.base_values)[0])
        model_score = float(score(vector)[0])
        residual = abs(base + float(values.sum()) - model_score)
        residuals.append(residual)
        pairs = [
            {"feature": name, "value": round(float(vector[i]), 6),
             "shap": round(float(values[i]), 6)}
            for i, name in enumerate(features)
        ]
        pairs.sort(key=lambda row: -abs(row["shap"]))
        results.append({
            "id": item.get("id") or item["smiles"][:24],
            "smiles": item["smiles"],
            "score": round(model_score, 6),
            "base_value": round(base, 6),
            "additivity_residual": float(f"{residual:.3e}"),
            "contributions": pairs,
        })

    return {
        "method": "shap.PermutationExplainer（模型无关置换 SHAP；背景为训练集确定性抽样）",
        "library": {
            "shap": shap.__version__,
            "seed": int(seed),
            "max_evals": evaluations,
            "background_n": int(len(background_smiles)),
            "background_selection": "训练分子按 SMILES 排序后等距抽取",
        },
        "features": features,
        "max_additivity_residual": float(f"{max(residuals):.3e}"),
        "explanations": results,
        "note": (
            "SHAP 值只解释模型自身的算术：相对训练集平均分子而言，该描述符把分数推动了多少。"
            "它不是因果证据，也不说明训练分布之外的行为。"
        ),
    }


def table_rows(document):
    """Flatten an explanation document into rows for ``tables/``."""
    rows = []
    for entry in document["explanations"]:
        for contribution in entry["contributions"]:
            rows.append({
                "molecule": entry["id"],
                "score": entry["score"],
                "feature": contribution["feature"],
                "value": contribution["value"],
                "shap": contribution["shap"],
            })
    return rows
