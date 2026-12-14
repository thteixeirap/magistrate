"""Holm-Bonferroni correction for a family of comparisons (STA-07).

Pure: p-values in, adjusted p-values and step levels out, always in the order of the input.
Ties are broken by that order, so the result does not depend on the sort being stable by luck.
"""

from collections.abc import Sequence

__all__ = ["holm_adjust", "holm_levels"]


def _order(p_values: Sequence[float]) -> list[int]:
    return sorted(range(len(p_values)), key=lambda index: (p_values[index], index))


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values: the running maximum of `min(1, (m - k + 1) * p_(k))`."""
    m = len(p_values)
    adjusted = [0.0] * m
    running = 0.0
    for rank, index in enumerate(_order(p_values)):
        running = max(running, min(1.0, (m - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def holm_levels(p_values: Sequence[float], confidence: float) -> list[float]:
    """Confidence level of the Holm step of each p-value: `1 - alpha / (m - k + 1)`."""
    m = len(p_values)
    alpha = 1 - confidence
    levels = [0.0] * m
    for rank, index in enumerate(_order(p_values)):
        levels[index] = 1 - alpha / (m - rank)
    return levels
