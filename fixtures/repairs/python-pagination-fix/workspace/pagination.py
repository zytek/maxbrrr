"""Cursor-based export of audit events."""

from collections.abc import Iterable
from itertools import islice

Event = tuple[int, int]


def page(
    rows: Iterable[Event], limit: int, cursor: Event | None = None
) -> tuple[list[Event], Event | None]:
    if limit <= 0:
        raise ValueError("limit must be positive")

    remaining = (row for row in rows if cursor is None or row[0] > cursor[0])
    items = list(islice(remaining, limit))
    next_cursor = items[-1] if len(items) == limit else None
    return items, next_cursor
