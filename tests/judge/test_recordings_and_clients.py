"""Recordings and the clients of each mode (llm-judge D8, D9; spec "Modos do juiz")."""

import asyncio
import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.judge.clients import (
    FakeClient,
    FakeScript,
    FakeScriptMiss,
    LiveClient,
    ReplayClient,
    ReplayMiss,
)
from magistrate.judge.recordings import Recording, RecordingStore
from magistrate.metrics.base import MetricParamError
from magistrate_contracts import RubricScale
from tests.judge.helpers import ScriptedProvider, case, constant, judge_sample
from tests.judge.test_prompt import request

HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


def recording(request_hash: str, score: int) -> Recording:
    return Recording(
        request_hash=request_hash,
        provider="anthropic",
        model="m",
        prompt_version=1,
        verdict={"score": score, "rationale": "x"},
    )


def store(tmp_path: Path, name: str = "rec.jsonl") -> RecordingStore:
    return RecordingStore(path=tmp_path / name, shown=name)


# ---------------------------------------------------------------- recordings


def test_last_recording_of_a_hash_wins(tmp_path: Path) -> None:
    lines = [recording(HASH_A, 1), recording(HASH_B, 2), recording(HASH_A, 3)]
    (tmp_path / "rec.jsonl").write_text(
        "".join(line.model_dump_json() + "\n" for line in lines) + "\n", encoding="utf-8"
    )
    loaded = store(tmp_path)

    loaded.load(required=True)

    assert len(loaded) == 2
    found = loaded.get(HASH_A)
    assert found is not None
    assert found.verdict == {"score": 3, "rationale": "x"}


def test_malformed_line_is_located(tmp_path: Path) -> None:
    (tmp_path / "rec.jsonl").write_text(
        recording(HASH_A, 1).model_dump_json() + "\n{not json\n", encoding="utf-8"
    )

    with pytest.raises(MetricParamError, match=r"rec\.jsonl:2: invalid recording") as excinfo:
        store(tmp_path).load(required=True)
    assert excinfo.value.param == "recordings"


def test_missing_file(tmp_path: Path) -> None:
    store(tmp_path).load(required=False)

    with pytest.raises(MetricParamError, match=r"rec\.jsonl not found; record it with judge\.mode"):
        store(tmp_path).load(required=True)


def test_concurrent_appends_keep_whole_lines(tmp_path: Path) -> None:
    target = RecordingStore(path=tmp_path / "deep" / "dir" / "rec.jsonl", shown="rec.jsonl")

    async def append_all() -> None:
        await asyncio.gather(
            *(target.append(recording(f"sha256:{i:064x}", 1 + i % 5)) for i in range(50))
        )

    asyncio.run(append_all())

    lines = target.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 50
    assert all(json.loads(line)["recorded_at"].endswith("Z") for line in lines)
    reloaded = RecordingStore(path=target.path, shown="rec.jsonl")
    reloaded.load(required=True)
    assert len(reloaded) == 50


# ---------------------------------------------------------------- clients


def test_live_records_and_replay_answers(tmp_path: Path) -> None:
    provider = ScriptedProvider(lambda _: constant(4))
    live = LiveClient(provider, store(tmp_path))
    built = request({"tool": "x"})

    reply = asyncio.run(live.judge(built, judge_sample({"tool": "x"})))
    asyncio.run(live.aclose())

    assert (reply.source, reply.input_tokens, provider.closed) == ("live", 100, True)
    replayed_store = store(tmp_path)
    replayed_store.load(required=True)
    replayed = asyncio.run(ReplayClient(replayed_store).judge(built, judge_sample({"tool": "x"})))
    assert replayed.source == "replay"
    assert replayed.verdict == reply.verdict
    assert replayed.model == reply.model


def test_replay_miss_names_the_hash(tmp_path: Path) -> None:
    built = request("changed output")
    client = ReplayClient(store(tmp_path))

    with pytest.raises(ReplayMiss, match=r"no recorded judge response for sha256:[0-9a-f]{64}"):
        asyncio.run(client.judge(built, judge_sample("changed output")))


def test_fake_by_script() -> None:
    script = FakeScript.model_validate(
        {
            "default": {"score": 5, "rationale": "y"},
            "cases": {"refund-007": {"score": 2, "rationale": "x"}},
        }
    )
    client = FakeClient(RubricScale(min=1, max=5), script)

    scripted = asyncio.run(client.judge(request("a"), judge_sample("a", case("refund-007"))))
    default = asyncio.run(client.judge(request("a"), judge_sample("a", case("other"))))

    assert scripted.verdict == {"score": 2, "rationale": "x"}
    assert default.verdict == {"score": 5, "rationale": "y"}
    assert scripted.source == "fake"


def test_fake_script_without_default() -> None:
    client = FakeClient(RubricScale(min=1, max=5), FakeScript())

    with pytest.raises(FakeScriptMiss, match="no answer for case 'c1' and no default"):
        asyncio.run(client.judge(request("a"), judge_sample("a")))


@given(st.integers(-10, 10), st.integers(1, 10), st.text(max_size=20))
def test_fake_without_script_is_deterministic_and_in_scale(low: int, span: int, text: str) -> None:
    scale = RubricScale(min=low, max=low + span)
    client = FakeClient(scale)
    built = request(text)

    first = asyncio.run(client.judge(built, judge_sample(text)))
    second = asyncio.run(client.judge(built, judge_sample(text)))

    assert first == second
    assert isinstance(first.verdict, dict)
    score = first.verdict["score"]
    assert isinstance(score, int)
    assert scale.min <= score <= scale.max


def test_interrupted_append_is_ignored_and_recovered(tmp_path: Path) -> None:
    whole = recording(HASH_A, 4).model_dump_json()
    (tmp_path / "rec.jsonl").write_text(whole + '\n{"request_hash":"sha256:ab', encoding="utf-8")
    loaded = store(tmp_path)

    loaded.load(required=False)
    asyncio.run(loaded.append(recording(HASH_B, 2)))

    assert loaded.get(HASH_A) is not None
    reloaded = store(tmp_path)
    reloaded.load(required=True)
    assert reloaded.get(HASH_B) is not None
    lines = (tmp_path / "rec.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert reloaded.get(HASH_A) is not None


def test_invalid_line_in_the_middle_is_still_an_error(tmp_path: Path) -> None:
    whole = recording(HASH_A, 4).model_dump_json()
    (tmp_path / "rec.jsonl").write_text(f"{{broken\n{whole}", encoding="utf-8")

    with pytest.raises(MetricParamError, match=r"rec\.jsonl:1: invalid recording"):
        store(tmp_path).load(required=True)
