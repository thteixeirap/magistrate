"""`rescore_run`: a stored run scored again with new or changed metrics, without a target."""

import asyncio
import random
from pathlib import Path

import pytest

from magistrate.datasets import Dataset, Suite
from magistrate.metrics.resolve import MetricConfigError
from magistrate.rescore import RescoreError, RescoreResult, rescore_run
from magistrate.runner.execute import run_suite
from magistrate_contracts import (
    Case,
    CaseOutcome,
    CaseRequest,
    Executed,
    GitInfo,
    InfraFailure,
    JudgeMode,
    RunArtifact,
    TargetResult,
)
from tests.runner.helpers import FakeClock, FakeTarget, fake_factory, make_suite

EXACT: dict[str, object] = {"name": "exact", "kind": "builtin.exact_match"}
PROTOCOL: dict[str, object] = {"name": "protocol", "kind": "builtin.regex", "pattern": "ABC"}


def cases() -> list[Case]:
    return [
        Case.model_validate({"id": f"c{i}", "input": {"n": i}, "expected": f"ticket ABC-{i}"})
        for i in range(3)
    ]


def script(request: CaseRequest, attempt: int) -> TargetResult:
    if request.case.id == "c2":
        return InfraFailure("target exited with code 1", exit_code=1)
    output = f"ticket ABC-{request.case.input['n']}"
    return Executed(CaseOutcome(case_id=request.case.id, output=output))


def record(suite: Suite) -> RunArtifact:
    artifact = asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            rng=random.Random(1),
            target_factory=fake_factory(FakeTarget(script)),
            target_version="v1",
        )
    )
    return artifact.model_copy(update={"git": GitInfo(commit="abc123", branch="main", pr=None)})


def rescore(
    source: RunArtifact,
    suite: Suite,
    *,
    metric_names: list[str] | None = None,
    judge_mode: JudgeMode | None = None,
) -> RescoreResult:
    return asyncio.run(
        rescore_run(
            source,
            suite,
            metric_names=metric_names,
            judge_mode=judge_mode,
            environ={},
            rng=random.Random(2),
        )
    )


def test_new_metric_scores_the_recorded_outputs() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT, PROTOCOL])

    result = rescore(source, suite, metric_names=["protocol"])

    assert result.rescored == ("protocol",)
    derived = result.artifact
    assert list(derived.metrics) == ["exact", "protocol"]
    by_id = {case.case_id: case for case in derived.cases}
    assert by_id["c0"].scores == {"exact": 1, "protocol": 1}
    assert by_id["c2"].scores == {"exact": None, "protocol": None}
    assert derived.aggregates["protocol"].n == 2
    assert derived.aggregates["exact"] == source.aggregates["exact"]


def test_replaced_metric_and_kept_metric() -> None:
    first = make_suite(cases(), metrics=[EXACT, PROTOCOL])
    source = record(first)
    changed = {**PROTOCOL, "pattern": "ZZZ"}
    suite = make_suite(cases(), metrics=[EXACT, changed])

    derived = rescore(source, suite, metric_names=["protocol"]).artifact

    assert derived.metrics["exact"] == source.metrics["exact"]
    assert [case.scores["exact"] for case in derived.cases] == [
        case.scores["exact"] for case in source.cases
    ]
    assert source.aggregates["protocol"].mean == 1
    assert derived.aggregates["protocol"].mean == 0
    assert derived.aggregates["exact"] == source.aggregates["exact"]


def test_without_names_every_metric_is_rescored() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT, PROTOCOL])

    assert rescore(source, suite).rescored == ("exact", "protocol")


def test_provenance() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT, PROTOCOL])

    derived = rescore(source, suite).artifact

    assert derived.derived_from == source.run_id
    assert derived.run_id != source.run_id
    assert derived.config_hash != source.config_hash
    for field in ("git", "target_version", "mode", "dataset_hash", "totals", "suite"):
        assert getattr(derived, field) == getattr(source, field), field
    assert derived.git == GitInfo(commit="abc123", branch="main", pr=None)
    assert derived.target_version == "v1"
    for old, new in zip(source.cases, derived.cases, strict=True):
        assert (new.outcome, new.latency_ms, new.infra_error) == (
            old.outcome,
            old.latency_ms,
            old.infra_error,
        )
        assert (new.cached, new.baseline_trace_ref) == (old.cached, old.baseline_trace_ref)
    infra = next(case for case in derived.cases if case.case_id == "c2")
    assert infra.infra_error is not None
    assert infra.score_errors == {}


def test_rescoring_a_derived_run() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT, PROTOCOL])
    first = rescore(source, suite).artifact

    second = rescore(first, suite).artifact

    assert second.derived_from == first.run_id


def test_changed_dataset_is_refused() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT])
    other = Dataset(
        path=suite.dataset.path,
        cases=suite.dataset.cases,
        refs=(),
        hash="sha256:" + "1" * 64,
        total_cases=len(suite.dataset.cases),
    )
    changed = Suite(
        config_path=suite.config_path, root=suite.root, config=suite.config, dataset=other
    )

    with pytest.raises(RescoreError) as caught:
        rescore(source, changed)

    assert source.dataset_hash in str(caught.value)
    assert other.hash in str(caught.value)


def test_other_suite_is_refused() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), metrics=[EXACT])
    renamed = suite.config.model_copy(update={"suite": "other"})
    other = Suite(
        config_path=suite.config_path, root=suite.root, config=renamed, dataset=suite.dataset
    )

    with pytest.raises(RescoreError, match=r"'demo'.*'other'"):
        rescore(source, other)


def test_case_missing_from_the_dataset_is_refused() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases()[:2], metrics=[EXACT])

    with pytest.raises(RescoreError, match="c2"):
        rescore(source, suite)


def test_unknown_metric_name_is_refused() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))

    with pytest.raises(RescoreError, match=r"nope.*exact"):
        rescore(source, make_suite(cases(), metrics=[EXACT]), metric_names=["nope"])


def test_invalid_metric_scores_nothing() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    bad: dict[str, object] = {"name": "protocol", "kind": "builtin.regex", "pattern": "([a-z]"}
    suite = make_suite(cases(), metrics=[EXACT, bad])

    with pytest.raises(MetricConfigError, match="protocol"):
        rescore(source, suite, metric_names=["protocol"])


def test_only_selected_metrics_are_resolved() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    bad: dict[str, object] = {"name": "protocol", "kind": "builtin.regex", "pattern": "([a-z]"}
    suite = make_suite(cases(), metrics=[EXACT, bad])

    assert rescore(source, suite, metric_names=["exact"]).rescored == ("exact",)


def test_judge_mode_override(tmp_path: Path) -> None:
    (tmp_path / "rubric.yaml").write_text(
        "criteria: Is it right?\nscale: {min: 1, max: 5}\n", encoding="utf-8"
    )
    judge: dict[str, object] = {
        "name": "quality",
        "kind": "builtin.judge",
        "rubric": "rubric.yaml",
        "recordings": "rec.jsonl",
        "judge": {"provider": "anthropic", "model": "claude-sonnet-5-5", "mode": "live"},
    }
    source = record(make_suite(cases(), metrics=[EXACT]))
    suite = make_suite(cases(), root=tmp_path, metrics=[EXACT, judge])

    derived = rescore(source, suite, metric_names=["quality"], judge_mode="fake").artifact

    definition = derived.metrics["quality"]
    assert definition.judge is not None
    assert definition.judge.mode == "fake"
    assert derived.aggregates["quality"].n == 2


def test_invalid_selected_metric_keeps_its_config_index() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))
    bad: dict[str, object] = {"name": "protocol", "kind": "builtin.regex", "pattern": "([a-z]"}
    suite = make_suite(cases(), metrics=[EXACT, bad])

    with pytest.raises(MetricConfigError) as caught:
        rescore(source, suite, metric_names=["protocol"])

    assert [issue.field for issue in caught.value.issues] == ["metrics[1].pattern"]


def test_empty_selection_is_refused() -> None:
    source = record(make_suite(cases(), metrics=[EXACT]))

    with pytest.raises(RescoreError, match="no metric"):
        rescore(source, make_suite(cases(), metrics=[EXACT]), metric_names=[])
