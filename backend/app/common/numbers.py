"""Small number helpers shared by the model catalog, Ollama and the VRAM estimate."""

from __future__ import annotations


def positive_int(value: object) -> int | None:
    """A positive whole number from JSON (floats are cut), else None. True and False are no numbers."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, float) and value > 0:
        return int(value)
    return None
