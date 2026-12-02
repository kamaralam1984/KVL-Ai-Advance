"""Safe declarative conditions (spec §7). No eval, no code, no SQL.

A condition is {"all": [...]} / {"any": [...]} / {"not": {...}} or a leaf
{"field": "record.status", "op": "equals", "value": "new"}. Evaluation is tri-state:
"true", "false" or "missing" (a field the rule needs is absent) — missing data is never
silently turned into false. Every evaluation returns a human-readable explanation.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from app.services.workflows.catalog import OPERATORS

Outcome = Literal["true", "false", "missing"]
_MISSING = object()


def lookup(ctx: dict[str, Any], path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return _MISSING
    return cur


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _dt(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def leaf(ctx: dict[str, Any], c: dict[str, Any]) -> tuple[Outcome, str]:
    field, op, want = str(c.get("field", "")), str(c.get("op", "")), c.get("value")
    if op not in OPERATORS:
        return "missing", f"unknown operator {op!r}"
    v = lookup(ctx, field)
    if op in ("empty", "not_empty"):
        is_empty = v is _MISSING or v in (None, "", [], {})
        res = is_empty if op == "empty" else not is_empty
        return ("true" if res else "false"), f"{field} {'is' if is_empty else 'is not'} empty"
    if v is _MISSING or v is None:
        return "missing", f"{field} is missing"
    try:
        if op in ("equals", "not_equals"):
            eq = str(v).lower() == str(want).lower() if isinstance(v, str) else v == want
            res = eq if op == "equals" else not eq
        elif op in ("contains", "not_contains"):
            hay = [str(x).lower() for x in v] if isinstance(v, list) else str(v).lower()
            has = str(want).lower() in hay
            res = has if op == "contains" else not has
        elif op == "starts_with":
            res = str(v).lower().startswith(str(want).lower())
        elif op == "ends_with":
            res = str(v).lower().endswith(str(want).lower())
        elif op in ("gt", "gte", "lt", "lte"):
            a, b = _num(v), _num(want)
            if a is None or b is None:
                return "missing", f"{field} is not a number"
            res = {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
        elif op in ("before", "after"):
            a2, b2 = _dt(v), _dt(want)
            if a2 is None or b2 is None:
                return "missing", f"{field} is not a date"
            res = a2 < b2 if op == "before" else a2 > b2
        elif op in ("is_true", "is_false"):
            if not isinstance(v, bool):
                return "missing", f"{field} is not true/false"
            res = v if op == "is_true" else not v
        elif op == "in":
            res = str(v).lower() in [str(x).lower() for x in (want or [])]
        else:  # count_gt / count_lt
            if not isinstance(v, list):
                return "missing", f"{field} is not a list"
            n = _num(want) or 0
            res = len(v) > n if op == "count_gt" else len(v) < n
    except Exception:  # defensive: never crash an execution on odd data
        return "missing", f"{field} could not be compared"
    return (
        "true" if res else "false"
    ), f"{field}={_short(v)} {op} {_short(want)} → {'true' if res else 'false'}"


def _short(v: Any) -> str:
    s = str(v)
    return s if len(s) <= 40 else s[:37] + "…"


def evaluate(ctx: dict[str, Any], cond: dict[str, Any] | None) -> tuple[Outcome, list[str]]:
    if not cond:
        return "true", ["no condition"]
    if "all" in cond or "any" in cond:
        key = "all" if "all" in cond else "any"
        outs, why = [], []
        for c in cond[key] or []:
            o, w = evaluate(ctx, c)
            outs.append(o)
            why += w
        if key == "all":
            res: Outcome = (
                "false" if "false" in outs else "missing" if "missing" in outs else "true"
            )
        else:
            res = "true" if "true" in outs else "missing" if "missing" in outs else "false"
        return res, why
    if "not" in cond:
        o, w = evaluate(ctx, cond["not"])
        return ("missing" if o == "missing" else "false" if o == "true" else "true"), [
            f"not({'; '.join(w)})"
        ]
    lo, lw = leaf(ctx, cond)
    return lo, [lw]


def validate(cond: dict[str, Any] | None, path: str = "condition") -> list[str]:
    if cond is None:
        return []
    errs: list[str] = []
    if not isinstance(cond, dict):
        return [f"{path}: must be an object"]
    if "all" in cond or "any" in cond:
        items = cond.get("all", cond.get("any"))
        if not isinstance(items, list) or not items:
            return [f"{path}: needs at least one rule"]
        for n, c in enumerate(items):
            errs += validate(c, f"{path}[{n}]")
        return errs
    if "not" in cond:
        return validate(cond["not"], f"{path}.not")
    if not str(cond.get("field", "")).strip():
        errs.append(f"{path}: choose a field")
    if cond.get("op") not in OPERATORS:
        errs.append(f"{path}: unknown operator")
    return errs
