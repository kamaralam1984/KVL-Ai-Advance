# ruff: noqa: E501
"""Workflow definition validation (spec §4, §7, §8): the same rules run on save (as
warnings), on publish (blocking) and in the builder (the API returns them)."""

from __future__ import annotations

from typing import Any

from app.services.workflows import conditions, schedule
from app.services.workflows.catalog import (
    ACTIONS,
    MAX_NODES,
    MAX_WAIT_MINUTES,
    NODE_TYPES,
    TRIGGERS,
)

EXITS: dict[str, tuple[str, ...]] = {
    "condition": ("true", "false"),
    "action": ("default",),
    "delay": ("default",),
    "approval": ("approved", "rejected"),
    "wait_event": ("received", "timeout"),
    "branch": ("default",),
    "end": (),
}


def validate(d: dict[str, Any]) -> dict[str, Any]:
    """Returns {"errors": [...], "warnings": [...], "sensitive": [...]}."""
    errors: list[str] = []
    warnings: list[str] = []
    sensitive: list[str] = []
    trig = d.get("trigger") or {}
    ttype = trig.get("type")
    if ttype not in ("event", "schedule", "webhook", "manual"):
        errors.append("Choose a trigger.")
    elif ttype == "event" and trig.get("event") not in TRIGGERS:
        errors.append("Choose an event from the trigger catalog.")
    elif ttype == "schedule":
        errors += [f"Schedule: {e}" for e in schedule.validate(trig.get("schedule") or {})]
    errors += conditions.validate(trig.get("filter"), "Trigger filter")
    nodes = d.get("nodes") or []
    if not isinstance(nodes, list) or not nodes:
        return {
            "errors": [*errors, "Add at least one step."],
            "warnings": warnings,
            "sensitive": sensitive,
        }
    if len(nodes) > MAX_NODES:
        errors.append(f"At most {MAX_NODES} steps.")
    by: dict[str, dict[str, Any]] = {}
    for n in nodes:
        k = str(n.get("key") or "")
        if not k or len(k) > 40:
            errors.append("Every step needs a short key.")
            continue
        if k in by:
            errors.append(f"Duplicate step key {k!r}.")
        by[k] = n
    start = d.get("start")
    if start not in by:
        errors.append("Choose the first step.")
    for k, n in by.items():
        t = n.get("type")
        label = n.get("label") or k
        if t not in NODE_TYPES:
            errors.append(f"{label}: unknown step type.")
            continue
        nxt = n.get("next") or {}
        for exit_ in EXITS[t]:
            to = nxt.get(exit_)
            if to is None:
                errors.append(f"{label}: connect the “{exit_}” path.")
            elif to not in by:
                errors.append(f"{label}: “{exit_}” goes to a missing step.")
        if t == "condition":
            errors += conditions.validate(n.get("condition"), label)
            if nxt.get("missing") is None:
                warnings.append(
                    f"{label}: missing data follows the “false” path (add a “missing” path to handle it separately)."
                )
            elif nxt["missing"] not in by:
                errors.append(f"{label}: “missing” goes to a missing step.")
        elif t == "branch":
            br = n.get("branches") or []
            if not br:
                errors.append(f"{label}: add at least one branch.")
            for i, b in enumerate(br):
                errors += conditions.validate(b.get("condition"), f"{label} branch {i + 1}")
                if b.get("to") not in by:
                    errors.append(f"{label} branch {i + 1}: connect it to a step.")
        elif t == "action":
            a = ACTIONS.get(str(n.get("action")))
            if a is None:
                errors.append(f"{label}: choose an action from the catalog.")
                continue
            cfg = n.get("config") or {}
            for field, kind in a["config"].items():
                v = cfg.get(field)
                if (
                    kind in ("text", "template", "lead_status", "member", "endpoint", "campaign")
                    and not str(v or "").strip()
                ):
                    errors.append(f"{label}: “{field}” is required.")
                if kind == "hours" and not (isinstance(v, (int, float)) and 0 < v <= 24 * 90):
                    errors.append(f"{label}: “{field}” must be 1-2160 hours.")
                if kind == "recipient" and not (
                    isinstance(v, dict) and v.get("type") in ("user", "lead_owner", "permission")
                ):
                    errors.append(f"{label}: choose who receives it.")
            needs = a.get("needs")
            if needs and ttype == "event":
                fields = TRIGGERS.get(str(trig.get("event")), {}).get("fields", [])
                if needs not in fields:
                    errors.append(
                        f"{label}: needs a {needs.replace('_', ' ')}, which the “{trig.get('event')}” event does not provide."
                    )
            if a["sensitive"]:
                sensitive.append(f"{label}: {a['label']}")
        elif t == "delay":
            m = n.get("minutes")
            if not (isinstance(m, int) and 1 <= m <= MAX_WAIT_MINUTES):
                errors.append(f"{label}: delay must be 1 minute to 30 days.")
        elif t == "approval":
            h = n.get("expires_hours", 24)
            if not (isinstance(h, int) and 1 <= h <= 24 * 14):
                errors.append(f"{label}: approval must expire within 1 hour to 14 days.")
            if not str(n.get("title") or "").strip():
                errors.append(f"{label}: give the approval a title.")
        elif t == "wait_event":
            if n.get("event") not in TRIGGERS:
                errors.append(f"{label}: choose the event to wait for.")
            m = n.get("timeout_minutes")
            if not (isinstance(m, int) and 1 <= m <= MAX_WAIT_MINUTES):
                errors.append(f"{label}: timeout must be 1 minute to 30 days.")
    # Reachability and cycles (graph must be acyclic: no infinite loops).
    if start in by:
        seen: set[str] = set()
        stack: list[tuple[str, frozenset[str]]] = [(start, frozenset())]
        cyc = False
        while stack:
            k, path = stack.pop()
            if k in path:
                cyc = True
                continue
            seen.add(k)
            n = by.get(k) or {}
            targets = list((n.get("next") or {}).values()) + [
                b.get("to") for b in n.get("branches") or []
            ]
            for to in targets:
                if to in by:
                    stack.append((to, path | {k}))
        if cyc:
            errors.append("The steps form a loop. Workflows must always move forward to an end.")
        for k in by:
            if k not in seen:
                warnings.append(f"{by[k].get('label') or k}: not reachable from the first step.")
        if not any(by[k].get("type") == "end" for k in seen):
            errors.append("Add an End step.")
    return {"errors": errors, "warnings": warnings, "sensitive": sensitive}
