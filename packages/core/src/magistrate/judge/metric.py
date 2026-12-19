"""`builtin.judge`: an LLM scores each pair against a rubric (JDG-01..04, ADR-0006).

`build` does everything that can fail before the first case: the rubric, the provider, the API
key in `live`, the recordings in `replay`, the script in `fake`. The scorer is async and returns
a `Scored` with the rationale and the judge call. Failures of one pair (an invalid verdict, a
replay miss, a provider error) are exceptions, which the engine turns into a null score with a
recorded scoring error.
"""

import os
from collections.abc import Callable, Mapping
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ValidationError

from magistrate.datasets._paths import is_absolute
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.judge.clients import FakeClient, FakeScript, JudgeClient, LiveClient, ReplayClient
from magistrate.judge.params import JudgeParams
from magistrate.judge.prompt import PROMPT_VERSION, NotApplicable, build_request
from magistrate.judge.providers import DEFAULT_KEY_ENVS, PROVIDERS, ProviderFactory
from magistrate.judge.recordings import RecordingStore
from magistrate.judge.rubric import LoadedRubric, load_rubric
from magistrate.judge.verdict import parse_verdict
from magistrate.metrics.base import (
    BuildContext,
    MetricParamError,
    Sample,
    Scored,
    TrajectoryLookup,
)
from magistrate_contracts import Direction, JudgeCall, JudgeDefinition, MetricType, Trajectory

__all__ = [
    "DEFAULT_RECORDINGS_DIR",
    "JUDGE",
    "ClientFactory",
    "JudgeMetric",
    "JudgeScorer",
    "MissingTraceRef",
]

DEFAULT_RECORDINGS_DIR = PurePosixPath(".magistrate") / "judge"

ClientFactory = Callable[[JudgeParams, LoadedRubric, BuildContext], JudgeClient]
"""Replaces the choice of client by mode; used by tests to inject a scripted judge."""


class MissingTraceRef(LookupError):  # noqa: N818 - the name starts the scoring error (spec)
    """The rubric needs the trajectory and the outcome has no `trace_ref` to fetch it by."""


class JudgeScorer:
    def __init__(
        self,
        params: JudgeParams,
        rubric: LoadedRubric,
        client: JudgeClient,
        definition: JudgeDefinition,
        trajectories: TrajectoryLookup | None = None,
    ) -> None:
        self.params = params
        self.rubric = rubric
        self.client = client
        self.judge_definition = definition
        self.trajectories = trajectories

    async def _trajectory(self, sample: Sample) -> Trajectory | None:
        if not self.rubric.rubric.include_trajectory:
            return None
        assert self.trajectories is not None  # checked by `build`
        trace_ref = sample.outcome.trace_ref
        if trace_ref is None:
            msg = "the outcome has no trace_ref, so there is no trajectory to show the judge"
            raise MissingTraceRef(msg)
        return await self.trajectories.resolve(trace_ref)

    async def score(self, sample: Sample, /) -> Scored | None:
        settings = self.params.judge
        rubric = self.rubric.rubric
        if rubric.include_expected and sample.case.expected is None:
            return None  # not applicable: do not fetch a trajectory for nothing
        trajectory = await self._trajectory(sample)
        request = build_request(
            self.rubric.rubric,
            provider=settings.provider,
            model=settings.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            input=sample.case.input,
            output=self.params.selected(sample),
            expected=sample.case.expected,
            has_expected=sample.case.expected is not None,
            trajectory=trajectory,
        )
        if isinstance(request, NotApplicable):
            return None
        reply = await self.client.judge(request, sample)
        verdict = parse_verdict(reply.verdict, self.rubric.rubric.scale)
        call = JudgeCall(
            request_hash=request.hash,
            model=reply.model,
            source=reply.source,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )
        return Scored(value=verdict.score, rationale=verdict.rationale, judge=call)

    async def aclose(self) -> None:
        await self.client.aclose()


def _inside(root: Path, raw: str, param: str) -> Path:
    """`raw` resolved against `root`, which it must stay inside; the file need not exist."""
    if is_absolute(raw):
        msg = f"path must be relative to the config directory, got {raw!r}"
        raise MetricParamError(param, msg)
    path = Path(os.path.normpath(root / raw))
    if not path.is_relative_to(root):
        raise MetricParamError(param, f"{raw!r} is outside the config directory ({root})")
    return path


def _load_script(root: Path, raw: str) -> FakeScript:
    from magistrate.datasets._paths import PathRuleError, resolve_inside

    try:
        path, _ = resolve_inside(root, raw)
        document = compose(path.read_text(encoding="utf-8").removeprefix("﻿"))
        data = YamlDocument.construct(document.root) if document.root is not None else {}
        return FakeScript.model_validate(data)
    except PathRuleError as exc:
        raise MetricParamError("script", str(exc)) from None
    except (OSError, UnicodeDecodeError, YamlError) as exc:
        raise MetricParamError("script", f"{raw}: {exc}") from None
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        where = ".".join(map(str, first["loc"]))
        raise MetricParamError("script", f"{raw}: {where}: {first['msg']}") from None


class JudgeMetric:
    """The `builtin.judge` plugin. `environ` and the factories are injectable for tests."""

    types: frozenset[MetricType] = frozenset({"ordinal", "continuous", "binary"})
    default_type: MetricType = "ordinal"
    default_direction: Direction = "higher_is_better"
    params: type[BaseModel] | None = JudgeParams

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        providers: Mapping[str, ProviderFactory] | None = None,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._environ = environ
        self._providers = PROVIDERS if providers is None else providers
        self._client_factory = client_factory

    def build(self, params: BaseModel | None, context: BuildContext, /) -> JudgeScorer:
        assert isinstance(params, JudgeParams)
        settings = params.judge
        if settings.provider not in self._providers:
            known = ", ".join(sorted(self._providers))
            msg = f"unknown judge provider {settings.provider!r} (available: {known})"
            raise MetricParamError("judge.provider", msg)
        rubric = load_rubric(context.root, params.rubric)
        scale = rubric.rubric.scale
        if context.metric_type == "binary" and (scale.min, scale.max) != (0, 1):
            msg = (
                f"type 'binary' needs a rubric scale of 0..1; {params.rubric} has "
                f"{scale.min}..{scale.max}"
            )
            raise MetricParamError("type", msg)
        if rubric.rubric.include_trajectory and context.trace_resolver is None:
            msg = (
                f"{params.rubric} asks for the trajectory (include_trajectory), but the suite "
                "has no trace_resolvers"
            )
            raise MetricParamError("rubric", msg)
        client = (
            self._client_factory(params, rubric, context)
            if self._client_factory is not None
            else self._client(params, rubric, context)
        )
        definition = JudgeDefinition(
            provider=settings.provider,
            model=settings.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            mode=settings.mode,
            rubric_hash=rubric.hash,
            prompt_version=PROMPT_VERSION,
        )
        return JudgeScorer(params, rubric, client, definition, context.trace_resolver)

    def _store(self, params: JudgeParams, context: BuildContext) -> RecordingStore:
        raw = params.recordings or (DEFAULT_RECORDINGS_DIR / f"{context.name}.jsonl").as_posix()
        return RecordingStore(path=_inside(context.root, raw, "recordings"), shown=raw)

    def _client(
        self, params: JudgeParams, rubric: LoadedRubric, context: BuildContext
    ) -> JudgeClient:
        settings = params.judge
        if settings.mode == "fake":
            script = _load_script(context.root, params.script) if params.script else None
            return FakeClient(rubric.rubric.scale, script)
        store = self._store(params, context)
        if settings.mode == "replay":
            store.load(required=True)
            return ReplayClient(store)
        store.load(required=False)
        environ = self._environ if self._environ is not None else context.environ
        if environ is None:
            environ = os.environ
        key_env = settings.api_key_env or DEFAULT_KEY_ENVS.get(settings.provider)
        if not key_env:
            msg = f"provider {settings.provider!r} has no default key variable; set it here"
            raise MetricParamError("judge.api_key_env", msg)
        if not environ.get(key_env):
            msg = f"environment variable {key_env} is not set (needed by judge.mode: live)"
            raise MetricParamError("judge.api_key_env", msg)
        api_key = environ[key_env]
        provider = self._providers[settings.provider](
            api_key=api_key,
            timeout_s=settings.timeout_s,
            retries=settings.retries,
            environ=environ,
        )
        return LiveClient(provider, store)


JUDGE = JudgeMetric()
