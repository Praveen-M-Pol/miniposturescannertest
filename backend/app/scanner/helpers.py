"""Small, defensive helpers shared by checks.

Every value in the inventory is untrusted. These helpers validate types and
raise :class:`MalformedResource` with a readable reason instead of letting a
``TypeError`` or ``KeyError`` escape.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any

from app.scanner.registry import CheckResult, MalformedResource, failed, passed

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
MAX_TEXT = 256


def clean(value: Any, max_len: int = MAX_TEXT) -> str:
    """Turn an untrusted value into a short, single-line plain string.

    This is not HTML escaping (the UI renders text, never HTML); it just keeps
    stored strings bounded and free of control characters.
    """
    text = _CONTROL_CHARS.sub(" ", str(value))
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def show(value: Any) -> str:
    """repr() of an untrusted value for use inside a message, kept short."""
    return clean(repr(value), 60)


def require_bool(resource: dict[str, Any], field: str) -> bool:
    value = resource.get(field)
    if not isinstance(value, bool):
        raise MalformedResource(f"{field} must be true or false, got {show(value)}")
    return value


def require_str(resource: dict[str, Any], field: str, default: str | None = None) -> str:
    value = resource.get(field, default)
    if not isinstance(value, str):
        raise MalformedResource(f"{field} must be a string, got {show(value)}")
    return value


def require_list(resource: dict[str, Any], field: str, *, default: list | None = None) -> list:
    value = resource.get(field, default)
    if value is None and default is not None:
        return default
    if not isinstance(value, list):
        raise MalformedResource(f"{field} must be a list, got {show(value)}")
    return value


def require_dict(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MalformedResource(f"{what} must be an object, got {show(value)}")
    return value


def parse_timestamp(value: Any, field: str = "timestamp") -> datetime:
    """Parse an ISO 8601 timestamp; a naive value is treated as UTC."""
    if not isinstance(value, str):
        raise MalformedResource(f"{field} must be an ISO 8601 string, got {show(value)}")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise MalformedResource(
            f"{field} is not a valid ISO 8601 timestamp: {show(value)}"
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def evaluate_items(
    items: Iterable[Any],
    evaluate: Callable[[Any, int], list[str]],
    *,
    label: str,
    pass_details: str,
) -> CheckResult:
    """Evaluate each sub-item (e.g. firewall rule) of one resource.

    ``evaluate`` returns a list of problem descriptions for one item and may
    raise :class:`MalformedResource`. If any item has a problem the resource
    FAILs, even when other items are unreadable, because a confirmed exposure
    is more useful than "couldn't scan". If nothing failed but some item was
    unreadable, the resource is CANNOT_SCAN.
    """
    problems: list[str] = []
    unreadable: list[str] = []
    for index, item in enumerate(items, start=1):
        try:
            problems.extend(evaluate(item, index))
        except MalformedResource as exc:
            unreadable.append(f"{label} #{index}: {exc}")
    if problems:
        details = "; ".join(problems)
        if unreadable:
            details += f" (also could not evaluate {'; '.join(unreadable)})"
        return failed(details)
    if unreadable:
        raise MalformedResource("; ".join(unreadable))
    return passed(pass_details)
