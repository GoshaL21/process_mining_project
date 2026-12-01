"""Subprocess naming. The LLM-based namer is added in a later step; this
module already provides the deterministic fallback used without an LLM."""

from __future__ import annotations


def fallback_name(activities: list[str], activity_counts: dict[str, int], index: int) -> str:
    """Name a subprocess after its most frequent activity, e.g. ``"Test Repair +2"``.

    Falls back to ``"Subprocess <index>"`` if no counts are available.
    """
    if not activities:
        return f"Subprocess {index}"
    top = max(activities, key=lambda a: (activity_counts.get(a, 0), a))
    if activity_counts.get(top, 0) == 0:
        return f"Subprocess {index}"
    rest = len(activities) - 1
    return f"{top} +{rest}" if rest else top
