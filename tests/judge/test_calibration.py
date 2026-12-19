"""Calibration of the judge against human labels (JDG-06, ADR-0016).

No LLM and no network: the judge is a scripted client injected through `ClientFactory`.
"""

import asyncio
import json
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.datasets import Suite
from magistrate.judge.calibration import (
    CalibrationError,
    CalibrationResult,
    agreement,
    load_calibration_set,
    run_calibration,
)
from magistrate.judge.clients import JudgeReply, ReplayMiss
from magistrate.judge.metric import JudgeMetric, JudgeScorer
from magistrate.judge.prompt import build_request
from magistrate.judge.select import NotAJudgeMetricError, select_judge
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate_contracts import Case, RubricScale
from tests.runner.helpers import make_suite

SCALE = RubricScale(min=1, max=5)
JUDGE_PARAMS: dict[str, object] = {
    "name": "quality",
    "kind": JUDGE_KIND,
    "rubric": "rubric.yaml",
    "judge": {"provider": "anthropic", "model": "claude-sonnet-5-5", "mode": "fake"},
}
RUBRIC = "criteria: Right tool?\nscale: {min: 1, max: 5}\ninclude_expected: true\n"


# ------------------------------------------------------------------ the measures


def reference(labels: list[int], scores: list[int], size: int, *, weighted: bool) -> Fraction:
    """Cohen's kappa by the textbook definition, with exact fractions."""
    n = len(labels)
    rows = [Fraction(sum(1 for x in labels if x == i + 1), n) for i in range(size)]
    cols = [Fraction(sum(1 for y in scores if y == j + 1), n) for j in range(size)]

    def weight(i: int, j: int) -> Fraction:
        if weighted:
            return Fraction((i - j) ** 2, (size - 1) ** 2)
        return Fraction(int(i != j))

    observed = sum(weight(x - 1, y - 1) for x, y in zip(labels, scores, strict=True)) / n
    expected = sum(weight(i, j) * rows[i] * cols[j] for i in range(size) for j in range(size))
    return Fraction(1) - Fraction(observed) / Fraction(expected)


LABELS = [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
SCORES = [1, 2, 3, 4, 4, 2, 2, 3, 5, 5]


def test_known_value_by_hand() -> None:
    result = agreement(LABELS, SCORES, SCALE)

    # Worked by hand: observed disagreement 3/160, expected 37/160 -> 1 - 3/37.
    assert result.weighted_kappa == pytest.approx(34 / 37, abs=1e-9)
    assert result.kappa == pytest.approx(0.625, abs=1e-9)
    assert result.exact == pytest.approx(0.7)


def test_known_value_against_the_reference() -> None:
    result = agreement(LABELS, SCORES, SCALE)

    assert result.weighted_kappa == pytest.approx(
        float(reference(LABELS, SCORES, 5, weighted=True)), abs=1e-9
    )
    assert result.kappa == pytest.approx(
        float(reference(LABELS, SCORES, 5, weighted=False)), abs=1e-9
    )


def test_confusion_matrix_covers_the_whole_scale() -> None:
    result = agreement([1, 1, 5], [1, 2, 5], SCALE)

    assert len(result.confusion) == 5
    assert all(len(row) == 5 for row in result.confusion)
    assert result.confusion[0][:2] == [1, 1]
    assert result.confusion[4][4] == 1
    assert sum(map(sum, result.confusion)) == 3


def test_perfect_agreement() -> None:
    labels = [1, 2, 3, 4, 5, 3, 2, 4, 5, 1]

    result = agreement(labels, labels, SCALE)

    assert result.weighted_kappa == pytest.approx(1)
    assert result.kappa == pytest.approx(1)
    assert result.spearman == pytest.approx(1)
    assert result.exact == 1


def test_constant_judge_has_no_spearman() -> None:
    result = agreement([1, 2, 3, 4], [3, 3, 3, 3], SCALE)

    assert result.spearman is None
    assert result.weighted_kappa == pytest.approx(0)


def test_undefined_kappa_is_null() -> None:
    # Everybody gives 3: the expected agreement is 1.
    result = agreement([3, 3, 3], [3, 3, 3], SCALE)

    assert result.kappa is None
    assert result.weighted_kappa is None
    assert result.exact == 1


def test_no_items() -> None:
    result = agreement([], [], SCALE)

    assert result.weighted_kappa is None
    assert result.kappa is None
    assert result.spearman is None
    assert result.exact is None


def test_different_lengths() -> None:
    with pytest.raises(ValueError, match="2 labels and 1 scores"):
        agreement([1, 2], [1], SCALE)


def test_binary_scale_weighted_equals_unweighted() -> None:
    result = agreement([0, 0, 1, 1, 1, 0], [0, 1, 1, 1, 0, 0], RubricScale(min=0, max=1))

    assert result.weighted_kappa == pytest.approx(result.kappa)


scores_pair = st.lists(st.integers(1, 5), min_size=2, max_size=40).flatmap(
    lambda labels: st.tuples(
        st.just(labels), st.lists(st.integers(1, 5), min_size=len(labels), max_size=len(labels))
    )
)


@given(st.lists(st.integers(1, 5), min_size=2, max_size=40))
def test_property_equal_scores_give_kappa_one(labels: list[int]) -> None:
    result = agreement(labels, labels, SCALE)

    if len(set(labels)) > 1:
        assert result.weighted_kappa == pytest.approx(1)
        assert result.kappa == pytest.approx(1)
    else:
        assert result.weighted_kappa is None


@given(scores_pair)
def test_property_kappa_is_symmetric(pair: tuple[list[int], list[int]]) -> None:
    labels, scores = pair
    forward, backward = agreement(labels, scores, SCALE), agreement(scores, labels, SCALE)

    for first, second in (
        (forward.weighted_kappa, backward.weighted_kappa),
        (forward.kappa, backward.kappa),
    ):
        if first is None or second is None:
            assert first is None
            assert second is None
        else:
            assert first == pytest.approx(second)


@given(scores_pair)
def test_property_kappa_matches_the_reference(pair: tuple[list[int], list[int]]) -> None:
    labels, scores = pair
    result = agreement(labels, scores, SCALE)

    if result.weighted_kappa is not None:
        assert result.weighted_kappa == pytest.approx(
            float(reference(labels, scores, 5, weighted=True)), abs=1e-9
        )
        assert result.weighted_kappa <= 1 + 1e-12


# ------------------------------------------------------------------ the labels file


class LabelClient:
    """A judge that answers from the `expected` and `output` blocks of the request."""

    def __init__(self, answer: Callable[[str], int | Exception]) -> None:
        self.answer = answer
        self.hashes: list[str] = []

    async def judge(self, request: object, sample: object, /) -> JudgeReply:
        user: str = request.user  # type: ignore[attr-defined]
        self.hashes.append(request.hash)  # type: ignore[attr-defined]
        result = self.answer(sample.case.id)  # type: ignore[attr-defined]
        if isinstance(result, Exception):
            raise result
        return JudgeReply(
            verdict={"score": result, "rationale": f"scripted ({len(user)})"},
            model="scripted",
            source="fake",
        )

    async def aclose(self) -> None:
        return None


def suite_in(root: Path) -> Suite:
    (root / "rubric.yaml").write_text(RUBRIC, encoding="utf-8")
    dataset = [Case.model_validate({"id": "c1", "input": {}, "expected": "x"})]
    return make_suite(dataset, root=root, metrics=[JUDGE_PARAMS])


def labels_doc(*labels: int, with_expected: bool = True) -> dict[str, object]:
    items = []
    for number, label in enumerate(labels, start=1):
        item: dict[str, object] = {
            "id": f"cal-{number:03d}",
            "input": {"message": "refund"},
            "output": {"tool": "create_refund"},
            "label": label,
        }
        if with_expected:
            item["expected"] = {"tool": "create_refund"}
        items.append(item)
    return {"rubric": "tool-choice", "items": items}


def write_labels(path: Path, document: object, name: str = "labels.json") -> Path:
    file = path / name
    file.write_text(json.dumps(document), encoding="utf-8")
    return file


def scorer_for(suite: Suite, client: LabelClient) -> JudgeScorer:
    judge = JudgeMetric(client_factory=lambda params, rubric, context: client)
    registry = MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: judge})
    return select_judge(suite, "quality", registry=registry, environ={})


def calibrate(
    suite: Suite, file: Path, client: LabelClient, min_kappa: float = 0.6
) -> CalibrationResult:
    scorer = scorer_for(suite, client)
    labels = load_calibration_set(file, scorer)
    return asyncio.run(
        run_calibration(labels, suite, scorer, metric="quality", min_kappa=min_kappa)
    )


def test_yaml_and_json_are_read(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    scorer = scorer_for(suite, LabelClient(lambda _: 3))
    yaml_file = tmp_path / "labels.yaml"
    yaml_file.write_text(
        "items:\n  - {id: a, input: {m: x}, output: {tool: t}, expected: {tool: t}, label: 3}\n",
        encoding="utf-8",
    )

    assert load_calibration_set(yaml_file, scorer).items[0].label == 3
    assert load_calibration_set(write_labels(tmp_path, labels_doc(4)), scorer).items[0].label == 4


def test_label_outside_the_scale_names_the_item(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    document = labels_doc(3, 3, 3, 7)
    file = write_labels(tmp_path, document)
    client = LabelClient(lambda _: 3)

    with pytest.raises(CalibrationError) as caught:
        calibrate(suite, file, client)

    assert "cal-004" in str(caught.value)
    assert "1..5" in str(caught.value)
    assert "labels.json" in str(caught.value)
    assert client.hashes == []


def test_item_without_label_names_the_item(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    document = labels_doc(3, 3)
    del document["items"][1]["label"]  # type: ignore[index]
    file = write_labels(tmp_path, document)
    client = LabelClient(lambda _: 3)

    with pytest.raises(CalibrationError, match=r"labels\.json: item cal-002: label"):
        calibrate(suite, file, client)

    assert client.hashes == []


def test_expected_is_needed_when_the_rubric_asks(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    file = write_labels(tmp_path, labels_doc(3, with_expected=False))

    with pytest.raises(CalibrationError, match=r"cal-001.*expected"):
        calibrate(suite, file, LabelClient(lambda _: 3))


def test_bad_file(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    scorer = scorer_for(suite, LabelClient(lambda _: 3))
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    text = tmp_path / "labels.txt"
    text.write_text("x", encoding="utf-8")

    with pytest.raises(CalibrationError, match=r"broken\.json"):
        load_calibration_set(broken, scorer)
    with pytest.raises(CalibrationError, match=r"\.yaml, \.yml or \.json"):
        load_calibration_set(text, scorer)
    with pytest.raises(CalibrationError, match="cannot read"):
        load_calibration_set(tmp_path / "missing.json", scorer)
    with pytest.raises(CalibrationError, match="items"):
        load_calibration_set(write_labels(tmp_path, {"items": []}, "empty.json"), scorer)


# ------------------------------------------------------------------ the result


def test_perfect_judge_passes(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    labels = [1, 2, 3, 4, 5, 3, 2, 4]
    file = write_labels(tmp_path, labels_doc(*labels))
    client = LabelClient(lambda case_id: labels[int(case_id.split("-")[1]) - 1])

    result = calibrate(suite, file, client)

    assert result.passed
    assert result.weighted_kappa == pytest.approx(1)
    assert (result.items, result.scored) == (8, 8)
    assert result.threshold == 0.6
    assert (result.provider, result.model, result.mode) == (
        "anthropic",
        "claude-sonnet-5-5",
        "fake",
    )
    assert result.results[0].rationale is not None
    assert all(item.error is None for item in result.results)


def test_threshold_decides(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    labels = [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
    file = write_labels(tmp_path, labels_doc(*labels))
    scores = dict(zip((f"cal-{n:03d}" for n in range(1, 11)), SCORES, strict=True))

    def run(min_kappa: float) -> CalibrationResult:
        return calibrate(suite, file, LabelClient(lambda case_id: scores[case_id]), min_kappa)

    assert run(0.6).passed
    below = run(0.95)
    assert not below.passed
    assert below.weighted_kappa == pytest.approx(34 / 37)
    assert below.threshold == 0.95


def test_item_without_score_fails_the_calibration(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    labels = [1, 2, 3, 4, 5, 3, 2, 4]
    file = write_labels(tmp_path, labels_doc(*labels))

    def answer(case_id: str) -> int | Exception:
        if case_id == "cal-003":
            return ReplayMiss("no recorded judge response for sha256:x in rec.jsonl")
        return labels[int(case_id.split("-")[1]) - 1]

    result = calibrate(suite, file, LabelClient(answer))

    assert not result.passed
    assert result.weighted_kappa == pytest.approx(1)
    assert (result.items, result.scored) == (8, 7)
    [missing] = [item for item in result.results if item.error]
    assert missing.id == "cal-003"
    assert missing.score is None
    assert missing.error is not None
    assert missing.error.startswith("ReplayMiss")


def test_constant_judge_fails_with_a_null_kappa(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    file = write_labels(tmp_path, labels_doc(3, 3, 3))

    result = calibrate(suite, file, LabelClient(lambda _: 3))

    assert result.weighted_kappa is None
    assert not result.passed


def test_item_hash_is_the_hash_of_a_pair(tmp_path: Path) -> None:
    suite = suite_in(tmp_path)
    file = write_labels(tmp_path, labels_doc(4))
    client = LabelClient(lambda _: 4)

    result = calibrate(suite, file, client)

    scorer = scorer_for(suite, client)
    settings = scorer.params.judge
    pair_request = build_request(
        scorer.rubric.rubric,
        provider=settings.provider,
        model=settings.model,
        temperature=settings.temperature,
        max_tokens=settings.max_tokens,
        input={"message": "refund"},
        output={"tool": "create_refund"},
        expected={"tool": "create_refund"},
        has_expected=True,
    )
    assert result.results[0].request_hash == pair_request.hash  # type: ignore[union-attr]
    assert result.results[0].source == "fake"


def test_a_trajectory_rubric_is_refused_with_an_accurate_message(tmp_path: Path) -> None:
    # Regression: with trace_resolvers declared, the error said "the suite has no
    # trace_resolvers"; calibration items have no trace_ref, whatever the suite declares.
    suite = suite_in(tmp_path)
    (tmp_path / "rubric.yaml").write_text(RUBRIC + "include_trajectory: true\n", encoding="utf-8")

    with pytest.raises(NotAJudgeMetricError, match="judges trajectories"):
        select_judge(suite, "quality", environ={})
