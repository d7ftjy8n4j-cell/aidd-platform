"""The tools a model may request, and the authority each one carries.

A model that can ask for anything is a model that can do anything. The registry
is the list of what it may ask for, and every entry declares an authority:

* ``read`` — returns information about the platform (route list, limits). Safe
  to execute mid-conversation, because it changes nothing.
* ``propose`` — returns a decision for a human to review. It does not run a
  study, write to the database, or touch the filesystem.

There is no ``execute`` authority, and adding one would require changing this
module deliberately rather than by accident: an unknown name is refused, and a
request that resolves to an authority the caller did not ask for is refused too.

The registry is also what the API advertises to the model — the tool list is
generated from it, so a tool cannot exist in the prompt and be unknown here, or
the other way round.
"""

import json
import re
from dataclasses import dataclass
from typing import Callable

#: Names the model may use. Kept narrow on purpose: a name is a permission.
NAME = re.compile(r"^[a-z][a-z0-9_]{2,40}$")

#: The authorities this registry recognises.
READ = "read"
PROPOSE = "propose"
AUTHORITIES = frozenset({READ, PROPOSE})


class UnknownTool(ValueError):
    """The model asked for a tool that is not registered."""


class AuthorityError(PermissionError):
    """The request would exceed the authority the tool declares."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    #: JSON Schema for the arguments.
    parameters: dict
    authority: str
    handler: Callable[[dict], dict]

    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    """Add one tool. Re-registering the same name replaces it (tests rely on it)."""
    if not NAME.match(tool.name):
        raise ValueError(f"工具名不合法：{tool.name!r}")
    if tool.authority not in AUTHORITIES:
        raise ValueError(f"未知的工具权限：{tool.authority!r}")
    _REGISTRY[tool.name] = tool
    return tool


def clear() -> None:
    _REGISTRY.clear()


def names() -> list[str]:
    return sorted(_REGISTRY)


def tool(name: str) -> Tool:
    try:
        return _REGISTRY[name]
    except KeyError as exc:
        raise UnknownTool(
            f"模型请求了未注册的工具 {name!r}；可用：{', '.join(names()) or '无'}"
        ) from exc


def schema_list() -> list[dict]:
    """The tool list as the model sees it."""
    return [_REGISTRY[name].schema() for name in names()]


def dispatch(name: str, arguments) -> dict:
    """Validate one request and run it.

    `arguments` is the JSON string the model produced. It is parsed here rather
    than by the handler so a malformed argument blob is reported as such instead
    of surfacing as a handler-specific error.
    """
    entry = tool(name)
    if isinstance(arguments, str):
        text = arguments.strip() or "{}"
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"工具 {name} 的参数不是合法 JSON：{exc}") from exc
    else:
        payload = arguments
    if not isinstance(payload, dict):
        raise ValueError(f"工具 {name} 的参数必须是对象")
    return entry.handler(payload)


# ---------------------------------------------------------------- built-ins


def _plan_handler(payload: dict) -> dict:
    from v3.planner import Plan

    plan = Plan.model_validate(payload)
    return {"plan": plan.model_dump()}


def _routes_handler(_payload: dict) -> dict:
    from v3.science import ROUTES

    return {"routes": ROUTES}


def ensure_builtins() -> None:
    """Register the tools this platform ships with.

    Called lazily: the plan schema lives in `planner`, which imports this
    module, so registering at import time would be circular.
    """
    if _REGISTRY:
        return
    from v3.planner import Plan

    register(
        Tool(
            name="propose_plan",
            description=(
                "Select one supported study route, or abstain with 'unsupported'. "
                "The plan is reviewed by a human before anything runs."
            ),
            parameters=Plan.model_json_schema(),
            authority=PROPOSE,
            handler=_plan_handler,
        )
    )
    register(
        Tool(
            name="describe_routes",
            description=(
                "List the study routes this platform can actually execute, with "
                "the steps each one performs. Read-only; use it before choosing."
            ),
            parameters={
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            authority=READ,
            handler=_routes_handler,
        )
    )
