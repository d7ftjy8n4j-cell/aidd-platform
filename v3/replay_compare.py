"""Classify a recomputed payload against an archived one without hiding drift.

A byte-exact match is the strongest claim and is reported as such. Different
CPUs, C math libraries and BLAS reduction orders can move the last bit of a
double while leaving every scientific quantity unchanged, so a second, weaker
verdict is available: structurally identical with bounded floating-point
deviation. Anything else is divergent and must fail.

The verdict never upgrades a difference into equivalence silently: the caller
receives the maximum relative deviation so it can be reported verbatim.
"""

import csv
import io
import json
import math

# ULP-scale drift on binary64 is ~2.3e-16 relative. 1e-12 accepts that while
# still rejecting any difference a researcher could act on.
DEFAULT_REL_TOL = 1e-12
DEFAULT_ABS_TOL = 1e-15

BYTE_IDENTICAL = "byte-identical"
NUMERIC_EQUIVALENT = "numerically-equivalent"
DIVERGENT = "divergent"
UNCOMPARABLE = "uncomparable"
#: The bytes differ only because the archive was written by an older renderer
#: (e.g. before reports carried an evidence-level paragraph). The archived
#: renderer's output is reproduced byte-for-byte once the archive's own renderer
#: is applied; the scientific content is untouched. This is not equivalence of
#: content — the caller still receives which renderer was applied.
RENDERER_EQUIVALENT = "renderer-equivalent"
#: A route whose engine is not bit-reproducible declares this class. It is a
#: weaker claim than `numerically-equivalent`, and the observed deviation is
#: reported with it rather than absorbed into a tolerance nobody can see.
ENVIRONMENT_DEPENDENT = "environment-dependent"


class Comparison:
    """Outcome of comparing one archived member with its recomputation."""

    __slots__ = ("verdict", "reason", "max_relative_deviation", "float_fields")

    def __init__(self, verdict, reason="", max_relative_deviation=0.0, float_fields=0):
        self.verdict = verdict
        self.reason = reason
        self.max_relative_deviation = max_relative_deviation
        self.float_fields = float_fields

    @property
    def ok(self):
        return self.verdict in (
            BYTE_IDENTICAL,
            NUMERIC_EQUIVALENT,
            RENDERER_EQUIVALENT,
        )

    def as_dict(self):
        return {
            "verdict": self.verdict,
            "reason": self.reason,
            "max_relative_deviation": self.max_relative_deviation,
            "float_fields_compared": self.float_fields,
        }


def _close(left: float, right: float, rel_tol: float, abs_tol: float) -> bool:
    if left == right:
        return True
    if math.isnan(left) and math.isnan(right):
        return True
    if math.isinf(left) or math.isinf(right):
        return False
    return math.isclose(left, right, rel_tol=rel_tol, abs_tol=abs_tol)


def _relative_deviation(left: float, right: float) -> float:
    if left == right:
        return 0.0
    scale = max(abs(left), abs(right))
    if scale == 0.0 or math.isnan(scale):
        return 0.0 if left == right else math.inf
    return abs(left - right) / scale


class _Budget(Exception):
    """Raised when a payload is structurally different; aborts comparison."""


def _compare_json(left, right, rel_tol, abs_tol, state):
    if type(left) is not type(right) and not (
        isinstance(left, (int, float)) and isinstance(right, (int, float))
        and not isinstance(left, bool) and not isinstance(right, bool)
    ):
        raise _Budget(f"类型不同: {type(left).__name__} != {type(right).__name__}")
    if isinstance(left, dict):
        if set(left) != set(right):
            missing = sorted(set(left) - set(right))[:3]
            extra = sorted(set(right) - set(left))[:3]
            raise _Budget(f"键集合不同 (缺少 {missing}, 新增 {extra})")
        for key in left:
            _compare_json(left[key], right[key], rel_tol, abs_tol, state)
        return
    if isinstance(left, list):
        if len(left) != len(right):
            raise _Budget(f"数组长度不同: {len(left)} != {len(right)}")
        for a, b in zip(left, right):
            _compare_json(a, b, rel_tol, abs_tol, state)
        return
    if isinstance(left, bool) or left is None or isinstance(left, str):
        if left != right:
            raise _Budget(f"取值不同: {left!r} != {right!r}")
        return
    if isinstance(left, (int, float)):
        if isinstance(left, int) and isinstance(right, int):
            if left != right:
                raise _Budget(f"整数不同: {left} != {right}")
            return
        a, b = float(left), float(right)
        state["floats"] += 1
        if not _close(a, b, rel_tol, abs_tol):
            raise _Budget(f"数值超出容差: {a!r} != {b!r}")
        state["max_rel"] = max(state["max_rel"], _relative_deviation(a, b))
        return
    raise _Budget(f"不支持的 JSON 值: {type(left).__name__}")


def _parse_float(text):
    if text is None:
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    # Keep integers and non-numeric labels out of the float path.
    if text.strip().lstrip("+-").isdigit():
        return None
    return value


def _compare_csv(left, right, rel_tol, abs_tol, state):
    a = list(csv.reader(io.StringIO(left)))
    b = list(csv.reader(io.StringIO(right)))
    if len(a) != len(b):
        raise _Budget(f"行数不同: {len(a)} != {len(b)}")
    if not a:
        return
    if a[0] != b[0]:
        raise _Budget("表头不同")
    width = len(a[0])
    for index, (row_a, row_b) in enumerate(zip(a[1:], b[1:]), start=2):
        if len(row_a) != width or len(row_b) != width:
            raise _Budget(f"第 {index} 行列数不同")
        for column, (x, y) in enumerate(zip(row_a, row_b)):
            if x == y:
                continue
            fx, fy = _parse_float(x), _parse_float(y)
            if fx is None or fy is None:
                raise _Budget(
                    f"第 {index} 行 {a[0][column]} 单元格不同: {x!r} != {y!r}"
                )
            state["floats"] += 1
            if not _close(fx, fy, rel_tol, abs_tol):
                raise _Budget(
                    f"第 {index} 行 {a[0][column]} 超出容差: {x} != {y}"
                )
            state["max_rel"] = max(state["max_rel"], _relative_deviation(fx, fy))


def compare(name, archived: bytes, recomputed: bytes, *,
            rel_tol=DEFAULT_REL_TOL, abs_tol=DEFAULT_ABS_TOL) -> Comparison:
    """Compare one archived payload with its recomputation.

    Returns a Comparison whose verdict is one of BYTE_IDENTICAL,
    NUMERIC_EQUIVALENT, DIVERGENT or UNCOMPARABLE. Never raises.
    """
    if archived == recomputed:
        return Comparison(BYTE_IDENTICAL)

    if name.endswith(".json"):
        kind = "json"
    elif name.endswith(".csv"):
        kind = "csv"
    else:
        return Comparison(
            DIVERGENT,
            f"二进制或未支持的成员内容不同（{len(archived)} != {len(recomputed)} 字节）",
        )

    state = {"max_rel": 0.0, "floats": 0}
    try:
        left_text = archived.decode("utf-8")
        right_text = recomputed.decode("utf-8")
    except UnicodeDecodeError:
        return Comparison(UNCOMPARABLE, "成员无法按 UTF-8 解码，不能做结构比较")

    try:
        if kind == "json":
            _compare_json(
                json.loads(left_text), json.loads(right_text), rel_tol, abs_tol, state
            )
        else:
            _compare_csv(left_text, right_text, rel_tol, abs_tol, state)
    except _Budget as exc:
        return Comparison(DIVERGENT, str(exc))
    except (json.JSONDecodeError, csv.Error) as exc:
        return Comparison(UNCOMPARABLE, f"成员不是有效 {kind.upper()}: {exc}")

    if state["floats"] == 0:
        return Comparison(DIVERGENT, "存在非数值差异但结构一致，无法归因于浮点漂移")
    return Comparison(
        NUMERIC_EQUIVALENT,
        f"结构与标签一致；{state['floats']} 个浮点字段在 rel_tol={rel_tol:g} 内",
        state["max_rel"],
        state["floats"],
    )
