"""Shared rotary numbering. Index 0 is the first knob on the wheel."""

from __future__ import annotations


def encoder_index(encoder_id: str) -> int | None:
    text = str(encoder_id or "")
    if not text.startswith("encoder_"):
        return None
    try:
        number = int(text.split("_", 1)[1])
    except (IndexError, ValueError):
        return None
    if 1 <= number <= 5:
        return number - 1
    return None
