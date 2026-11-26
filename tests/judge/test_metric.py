"""The `builtin.judge` metric (llm-judge D9, D13; spec "Métrica de juiz", "Modos do juiz")."""

import asyncio
from pathlib import Path

import pytest

from magistrate.judge.providers import JudgeProviderError, ProviderReply
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import MetricConfigError
from magistrate.runner.execute import run_suite
from tests.judge.helpers import (
    ScriptedProvider,
    case,
    constant,
    judge_metric,
    judge_sample,
    registry_with,
    resolve_in,
    score_pair,
    write_rubric,
)
from tests.runner.helpers import FakeClock, make_cases, make_suite


def problems(
    root: Path, metric: dict[str, object], registry: MetricRegistry | None = None
) -> list[str]:
    with pytest.raises(MetricConfigError) as excinfo:
        resolve_in(root, metric, registry=registry)
    return [str(issue) for issue in excinfo.value.issues]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write_rubric(tmp_path)
    return tmp_path


def test_prd_config_in_replay(root: Path) -> None:
    (root / "judge").mkdir()
    (root / "judge" / "helpfulness.jsonl").write_text("", encoding="utf-8")
    metric = judge_metric(
        "helpfulness",
        rubric="rubric.yaml",
        recordings="judge/helpfulness.jsonl",
        judge={"temperature": 0, "mode": "replay"},
    )

    [resolved] = resolve_in(root, metric)

    assert resolved.definition.type == "ordinal"
    judge = resolved.definition.judge
    assert judge is not None
    assert (judge.provider, judge.model, judge.mode) == ("anthropic", "claude-sonnet-5-5", "replay")
    assert judge.prompt_version == 1


def test_missing_recordings_in_replay(root: Path) -> None:
    [problem] = problems(root, judge_metric(judge={"mode": "replay"}))

    assert "metrics[0].recordings" in problem
    assert ".magistrate/judge/quality.jsonl not found" in problem


def test_absolute_recordings_path(root: Path) -> None:
    [problem] = problems(root, judge_metric(recordings="/abs/x.jsonl", judge={"mode": "replay"}))

    assert "must be relative" in problem


def test_missing_key_in_live_starts_no_target(root: Path) -> None:
    created: list[object] = []

    def factory(*_: object) -> object:
        created.append(1)
        raise AssertionError("the target must not be created")

    suite = make_suite(make_cases(1), root=root.resolve(), metrics=[judge_metric()])

    with pytest.raises(MetricConfigError) as excinfo:
        asyncio.run(
            run_suite(
                suite,
                environ={},
                target_factory=factory,  # type: ignore[arg-type]
                registry=registry_with(environ={}),
            )
        )

    [issue] = excinfo.value.issues
    assert "ANTHROPIC_API_KEY is not set (needed by judge.mode: live)" in str(issue)
    assert "metrics[0].judge.api_key_env" in str(issue)
    assert created == []


def test_custom_key_variable(root: Path) -> None:
    provider = ScriptedProvider(lambda _: constant(3))
    registry = registry_with(provider, environ={"MY_KEY": "sk-x"})

    [metric] = resolve_in(root, judge_metric(judge={"api_key_env": "MY_KEY"}), registry=registry)

    assert score_pair(metric, judge_sample("x")).scores == {"quality": 3}


def test_score_and_details(root: Path) -> None:
    provider = ScriptedProvider(lambda _: constant(4, "Right tool."))
    [metric] = resolve_in(root, judge_metric(), registry=registry_with(provider))

    result = score_pair(metric, judge_sample({"tool": "create_refund"}))

    assert result.scores == {"quality": 4}
    detail = result.score_details["quality"]
    assert detail.rationale == "Right tool."
    assert detail.judge is not None
    assert detail.judge.source == "live"
    assert detail.judge.request_hash == provider.calls[0].hash
    assert detail.judge.model == "claude-sonnet-5-5-x"


def test_output_path_selects_what_is_judged(root: Path) -> None:
    provider = ScriptedProvider(lambda _: constant(4))
    [metric] = resolve_in(root, judge_metric(output_path="tool"), registry=registry_with(provider))

    score_pair(metric, judge_sample({"tool": "create_refund", "debug": "noise"}))

    assert '"create_refund"' in provider.calls[0].user
    assert "noise" not in provider.calls[0].user


def test_case_without_expected_is_not_judged(root: Path) -> None:
    write_rubric(root, "criteria: x\nscale: {min: 1, max: 5}\ninclude_expected: true\n")
    provider = ScriptedProvider(lambda _: constant(4))
    [metric] = resolve_in(root, judge_metric(), registry=registry_with(provider))

    without = score_pair(metric, judge_sample("x", case("a")))
    with_expected = score_pair(metric, judge_sample("x", case("b", expected={"tool": "t"})))

    assert without.scores == {"quality": None}
    assert without.score_errors == {}
    assert with_expected.scores == {"quality": 4}
    assert len(provider.calls) == 1


@pytest.mark.parametrize(
    ("reply", "prefix"),
    [
        (
            ProviderReply(verdict={"score": 7, "rationale": "ótimo"}, model="m"),
            "InvalidJudgeResponse",
        ),
        (ProviderReply(verdict=None, model="m"), "InvalidJudgeResponse"),
    ],
)
def test_invalid_answer_is_a_scoring_error(root: Path, reply: ProviderReply, prefix: str) -> None:
    [metric] = resolve_in(
        root, judge_metric(), registry=registry_with(ScriptedProvider(lambda _: reply))
    )

    result = score_pair(metric, judge_sample("x"))

    assert result.scores == {"quality": None}
    assert result.score_errors["quality"].startswith(prefix)
    assert result.score_details == {}


def test_provider_error_is_a_scoring_error(root: Path) -> None:
    def fail(_: object) -> ProviderReply:
        raise JudgeProviderError("anthropic returned 400: invalid_request_error: bad")

    [metric] = resolve_in(root, judge_metric(), registry=registry_with(ScriptedProvider(fail)))

    result = score_pair(metric, judge_sample("x"))

    assert result.score_errors["quality"].startswith("JudgeProviderError: anthropic returned 400")


def test_replay_miss_is_a_scoring_error(root: Path) -> None:
    (root / "rec.jsonl").write_text("", encoding="utf-8")
    [metric] = resolve_in(root, judge_metric(recordings="rec.jsonl", judge={"mode": "replay"}))

    result = score_pair(metric, judge_sample("x"))

    assert result.scores == {"quality": None}
    assert result.score_errors["quality"].startswith("ReplayMiss: no recorded judge response for")


def test_fake_script_from_file(root: Path) -> None:
    (root / "fake.yaml").write_text(
        "default: {score: 5, rationale: y}\ncases:\n  refund-007: {score: 2, rationale: x}\n",
        encoding="utf-8",
    )
    [metric] = resolve_in(root, judge_metric(script="fake.yaml", judge={"mode": "fake"}))

    scripted = score_pair(metric, judge_sample("x", case("refund-007")))
    other = score_pair(metric, judge_sample("x", case("other")))

    assert scripted.scores == {"quality": 2}
    assert other.scores == {"quality": 5}
    detail = scripted.score_details["quality"].judge
    assert detail is not None
    assert (detail.source, detail.model) == ("fake", "fake")


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("cases:\n  a: {score: 1.5}\n", "cases.a.score"),
        ("defaults: {score: 1}\n", "defaults"),
        ("cases: [unclosed\n", "fake.yaml"),
    ],
)
def test_invalid_fake_script(root: Path, text: str, fragment: str) -> None:
    (root / "fake.yaml").write_text(text, encoding="utf-8")

    [problem] = problems(root, judge_metric(script="fake.yaml", judge={"mode": "fake"}))

    assert "metrics[0].script" in problem
    assert fragment in problem


def test_missing_fake_script(root: Path) -> None:
    [problem] = problems(root, judge_metric(script="nope.yaml", judge={"mode": "fake"}))

    assert "metrics[0].script" in problem
    assert "not found" in problem


def test_scorer_closes_the_provider(root: Path) -> None:
    provider = ScriptedProvider(lambda _: constant(4))
    [metric] = resolve_in(root, judge_metric(), registry=registry_with(provider))

    asyncio.run(metric.scorer.aclose())  # type: ignore[attr-defined]

    assert provider.closed


def test_run_suite_closes_the_judge_and_records_its_definition(root: Path) -> None:
    from tests.runner.helpers import FakeTarget, fake_factory

    provider = ScriptedProvider(lambda _: constant(4))
    suite = make_suite(make_cases(3), root=root.resolve(), metrics=[judge_metric()])

    artifact = asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            target_factory=fake_factory(FakeTarget()),
            registry=registry_with(provider),
        )
    )

    assert provider.closed
    assert len(provider.calls) == 3
    definition = artifact.metrics["quality"]
    assert definition.judge is not None
    assert definition.judge.mode == "live"
    assert artifact.aggregates["quality"].mean == 4


def test_key_from_the_run_environment(root: Path) -> None:
    from tests.runner.helpers import FakeTarget, fake_factory

    provider = ScriptedProvider(lambda _: constant(4))

    def factory(**kwargs: object) -> ScriptedProvider:
        assert kwargs["api_key"] == "from-run-env"
        return provider

    from magistrate.judge.metric import JudgeMetric
    from magistrate.metrics.builtin import BUILTINS
    from magistrate.metrics.registry import JUDGE_KIND

    registry = MetricRegistry(
        [], builtins={**BUILTINS, JUDGE_KIND: JudgeMetric(providers={"anthropic": factory})}
    )
    suite = make_suite(make_cases(1), root=root.resolve(), metrics=[judge_metric()])

    artifact = asyncio.run(
        run_suite(
            suite,
            environ={"ANTHROPIC_API_KEY": "from-run-env"},
            clock=FakeClock(),
            target_factory=fake_factory(FakeTarget()),
            registry=registry,
        )
    )

    assert artifact.cases[0].scores == {"quality": 4}


def test_provider_without_a_default_key_variable(root: Path) -> None:
    from magistrate.judge.metric import JudgeMetric
    from magistrate.metrics.builtin import BUILTINS
    from magistrate.metrics.registry import JUDGE_KIND

    metric = JudgeMetric(environ={}, providers={"acme": ScriptedProvider})
    registry = MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: metric})

    [problem] = problems(root, judge_metric(judge={"provider": "acme", "model": "m"}), registry)

    assert "provider 'acme' has no default key variable" in problem


def test_recordings_outside_the_config_directory(root: Path) -> None:
    [problem] = problems(root, judge_metric(recordings="../elsewhere.jsonl"))

    assert "metrics[0].recordings" in problem
    assert "outside the config directory" in problem


@pytest.mark.parametrize("raw", ["\\\\x.jsonl", "C:x.jsonl"])
def test_windows_absolute_recordings(root: Path, raw: str) -> None:
    [problem] = problems(root, judge_metric(recordings=raw, judge={"mode": "replay"}))

    assert "must be relative" in problem
