"""LLM-as-judge: the `builtin.judge` metric, its rubric, modes and providers (spec `judge`).

See `docs/judge.md` and ADR-0006.
"""

from magistrate.judge.clients import (
    FakeClient,
    FakeScript,
    FakeScriptMiss,
    JudgeClient,
    JudgeReply,
    LiveClient,
    ReplayClient,
    ReplayMiss,
)
from magistrate.judge.metric import JUDGE, JudgeMetric, JudgeScorer
from magistrate.judge.params import JudgeParams, JudgeSettings
from magistrate.judge.prompt import PROMPT_VERSION, JudgeRequest, build_request
from magistrate.judge.providers import JudgeProvider, JudgeProviderError, ProviderReply
from magistrate.judge.recordings import Recording, RecordingStore
from magistrate.judge.verdict import InvalidJudgeResponse, Verdict, parse_verdict

__all__ = [
    "JUDGE",
    "PROMPT_VERSION",
    "FakeClient",
    "FakeScript",
    "FakeScriptMiss",
    "InvalidJudgeResponse",
    "JudgeClient",
    "JudgeMetric",
    "JudgeParams",
    "JudgeProvider",
    "JudgeProviderError",
    "JudgeReply",
    "JudgeRequest",
    "JudgeScorer",
    "JudgeSettings",
    "LiveClient",
    "ProviderReply",
    "Recording",
    "RecordingStore",
    "ReplayClient",
    "ReplayMiss",
    "Verdict",
    "build_request",
    "parse_verdict",
]
