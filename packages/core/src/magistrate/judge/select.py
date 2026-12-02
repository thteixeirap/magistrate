"""Choosing a `builtin.judge` metric of a suite by name, for the commands that reuse it.

`magistrate judge pairwise` and `magistrate judge calibrate` do not declare a judge of their
own: the rubric, the provider, the model, the mode and the recordings come from a metric of the
config (ADR-0016). The metric is resolved through the same code as a run, so every rule of the
pointwise judge (pinned model, API key, recordings, script) holds.
"""

from collections.abc import Mapping

from magistrate.datasets import Suite
from magistrate.judge.metric import JudgeScorer
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.metrics.resolve import resolve_metrics
from magistrate.runner.execute import with_judge_mode
from magistrate_contracts import JudgeMode

__all__ = ["NotAJudgeMetricError", "select_judge"]


class NotAJudgeMetricError(ValueError):
    """The name is not a `builtin.judge` metric of the config (a usage error)."""


def judge_metric_names(suite: Suite) -> list[str]:
    return [metric.name for metric in suite.config.metrics if metric.kind == JUDGE_KIND]


def select_judge(
    suite: Suite,
    name: str,
    *,
    judge_mode: JudgeMode | None = None,
    registry: MetricRegistry | None = None,
    environ: Mapping[str, str] | None = None,
) -> JudgeScorer:
    """The judge of the metric `name`, built like a run builds it.

    Raises `NotAJudgeMetricError` for a name that is not a `builtin.judge` metric of the config
    and `MetricConfigError` when the metric cannot be built (missing recordings or key...).
    The caller closes the scorer (`aclose`).
    """
    judges = judge_metric_names(suite)
    if name not in judges:
        known = [metric.name for metric in suite.config.metrics]
        listing = ", ".join(judges) if judges else "none"
        if name in known:
            kind = next(m.kind for m in suite.config.metrics if m.name == name)
            reason = f"metric {name!r} is of kind {kind}, not {JUDGE_KIND}"
        else:
            reason = f"the config has no metric {name!r}"
        msg = f"{reason}; {JUDGE_KIND} metrics of the config: {listing}"
        raise NotAJudgeMetricError(msg)
    [resolved] = resolve_metrics(
        with_judge_mode(suite.config, judge_mode),
        config_path=suite.config_path,
        root=suite.root,
        registry=registry,
        environ=dict(environ) if environ is not None else None,
        only={name},
    )
    scorer = resolved.scorer
    assert isinstance(scorer, JudgeScorer)
    return scorer
