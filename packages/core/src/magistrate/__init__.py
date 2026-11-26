"""Eval and regression CI for AI agents."""

from importlib.metadata import version

from magistrate.metrics import MetricType, Sample, metric

__version__ = version("magistrate")

__all__ = ["MetricType", "Sample", "__version__", "metric"]
