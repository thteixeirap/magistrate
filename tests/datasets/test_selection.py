"""Tag filter and deterministic sampling (DS-06): the scenarios of the spec and its properties."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.datasets import DatasetError, load_suite
from magistrate.datasets.config import load_config
from magistrate.datasets.selection import select_cases
from magistrate_contracts import Case, SampleConfig
from tests.datasets.helpers import suite_config, write, write_jsonl


def make(case_id: str, tags: list[str] | None = None, **metadata: object) -> Case:
    return Case.model_validate(
        {"id": case_id, "input": {}, "tags": tags or [], "metadata": dict(metadata)}
    )


def ids(cases: tuple[Case, ...]) -> list[str]:
    return [case.id for case in cases]


def sample(strategy: str, n: int, by: str | None = None) -> SampleConfig:
    return SampleConfig.model_validate({"strategy": strategy, "n": n, "by": by})


def test_no_selection_keeps_everything() -> None:
    cases = [make("a"), make("b")]

    assert select_cases(cases) == tuple(cases)


def test_tags_keep_cases_with_any_of_them_in_file_order() -> None:
    cases = [make("a", ["x"]), make("b", ["y"]), make("c", ["x", "y"]), make("d")]

    assert ids(select_cases(cases, tags=["y", "x"])) == ["a", "b", "c"]
    assert ids(select_cases(cases, tags=["y"])) == ["b", "c"]


def test_random_sample_takes_the_smallest_hashes_in_file_order() -> None:
    cases = [make(f"case-{i}") for i in range(50)]

    first = select_cases(cases, sample=sample("random", 10))
    second = select_cases(list(reversed(cases)), sample=sample("random", 10))

    assert len(first) == 10
    assert sorted(ids(first)) == sorted(ids(second))
    assert ids(first) == [case.id for case in cases if case.id in set(ids(first))]


def test_stratified_by_tags_is_proportional() -> None:
    cases = [make(f"r{i}", ["refund"]) for i in range(30)] + [
        make(f"b{i}", ["billing"]) for i in range(20)
    ]

    chosen = select_cases(cases, sample=sample("stratified", 10, "tags"))

    assert sum(case.tags == ["refund"] for case in chosen) == 6
    assert sum(case.tags == ["billing"] for case in chosen) == 4


def test_small_stratum_gets_at_least_one_case() -> None:
    cases = [make(f"big{i}", ["big"]) for i in range(99)] + [make("rare", ["rare"])]

    chosen = select_cases(cases, sample=sample("stratified", 5, "tags"))

    assert len(chosen) == 5
    assert "rare" in ids(chosen)


def test_stratified_by_field_keeps_missing_in_its_own_stratum() -> None:
    cases = [make(f"e{i}", difficulty="easy") for i in range(10)]
    cases += [make(f"n{i}") for i in range(10)]

    chosen = select_cases(cases, sample=sample("stratified", 4, "metadata.difficulty"))

    assert sum(case.id.startswith("e") for case in chosen) == 2
    assert sum(case.id.startswith("n") for case in chosen) == 2


def test_n_larger_than_the_pool_selects_everything() -> None:
    cases = [make(f"r{i}", ["refund"]) for i in range(12)] + [make("o", ["other"])]

    chosen = select_cases(cases, tags=["refund"], sample=sample("random", 100))

    assert len(chosen) == 12


def test_fewer_slots_than_strata_still_picks_n() -> None:
    cases = [make(f"{tag}{i}", [tag]) for tag in "abcd" for i in range(3)]

    assert len(select_cases(cases, sample=sample("stratified", 2, "tags"))) == 2


_case_ids = st.lists(st.from_regex(r"\A[a-z0-9]{1,6}\Z"), min_size=1, max_size=40, unique=True)
_tag_names = st.sampled_from(["a", "b", "c"])


@given(
    case_ids=_case_ids, n=st.integers(min_value=1, max_value=50), extra=st.text("xyz", min_size=7)
)
def test_random_sample_properties(case_ids: list[str], n: int, extra: str) -> None:
    cases = [make(case_id) for case_id in case_ids]
    config = sample("random", n)

    chosen = select_cases(cases, sample=config)

    assert len(chosen) == min(n, len(cases))
    assert select_cases(cases, sample=config) == chosen
    grown = select_cases([*cases, make(extra)], sample=config)  # `extra` has 7 chars: always new
    assert len(set(ids(chosen)) - set(ids(grown))) <= 1


@given(
    tags=st.lists(_tag_names, min_size=1, max_size=40),
    n=st.integers(min_value=1, max_value=50),
)
def test_stratified_sample_properties(tags: list[str], n: int) -> None:
    cases = [make(f"c{i}", [tag]) for i, tag in enumerate(tags)]

    chosen = select_cases(cases, sample=sample("stratified", n, "tags"))

    assert len(chosen) == min(n, len(cases))
    strata = set(tags)
    if n >= len(strata):
        assert {case.tags[0] for case in chosen} == strata


# --- the loader --------------------------------------------------------------------------


def _suite(root: Path, cases: list[dict[str, object]], sample_yaml: str = "") -> Path:
    write_jsonl(root / "cases.jsonl", cases)
    config = suite_config().replace("dataset: {", f"dataset: {{{sample_yaml}", 1)
    return write(root / "magistrate.yaml", config)


def _cases(count: int = 50) -> list[dict[str, object]]:
    return [
        {"id": f"c{i:02}", "input": {"q": i}, "tags": ["refund"] if i % 4 == 0 else ["other"]}
        for i in range(count)
    ]


def test_loader_filters_by_tag_and_reports_the_total(tmp_path: Path) -> None:
    config = _suite(tmp_path, _cases())

    suite = load_suite(config, tags=["refund"])

    assert len(suite.dataset.cases) == 13
    assert suite.dataset.total_cases == 50
    assert all("refund" in case.tags for case in suite.dataset.cases)


def test_loader_without_selection_is_the_whole_dataset(tmp_path: Path) -> None:
    config = _suite(tmp_path, _cases())

    suite = load_suite(config)

    assert suite.dataset.total_cases == len(suite.dataset.cases) == 50


def test_loader_unknown_tag_names_it(tmp_path: Path) -> None:
    config = _suite(tmp_path, _cases())

    with pytest.raises(DatasetError, match="nao-existe"):
        load_suite(config, tags=["nao-existe"])


def test_slice_hash_equals_the_hash_of_a_dataset_with_only_the_slice(tmp_path: Path) -> None:
    cases = _cases()
    config = _suite(tmp_path / "full", cases)
    only = _suite(tmp_path / "only", [case for case in cases if case["tags"] == ["refund"]])

    assert load_suite(config, tags=["refund"]).dataset.hash == load_suite(only).dataset.hash
    assert load_suite(config).dataset.hash != load_suite(config, tags=["refund"]).dataset.hash


def test_changing_a_case_outside_the_slice_keeps_the_hash(tmp_path: Path) -> None:
    cases = _cases()
    config = _suite(tmp_path, cases)
    before = load_suite(config, tags=["refund"]).dataset.hash
    cases[1]["input"] = {"q": "changed"}
    write_jsonl(tmp_path / "cases.jsonl", cases)

    assert load_suite(config, tags=["refund"]).dataset.hash == before


def test_loader_applies_the_configured_sample(tmp_path: Path) -> None:
    config = _suite(tmp_path, _cases(), "sample: {strategy: random, n: 10}, ")

    suite = load_suite(config)

    assert len(suite.dataset.cases) == 10
    assert suite.dataset.total_cases == 50


def test_invalid_sample_is_a_config_error(tmp_path: Path) -> None:
    for sample_yaml, message in [
        ("sample: {strategy: stratified, n: 10}, ", "needs `by`"),
        ("sample: {strategy: random, by: tags, n: 10}, ", "only applies"),
        ("sample: {strategy: stratified, by: 'a..b', n: 10}, ", "invalid field path"),
        ("sample: {strategy: stratified, by: 'a[].b', n: 10}, ", "invalid field path"),
    ]:
        config = _suite(tmp_path, _cases(), sample_yaml)
        with pytest.raises(DatasetError) as excinfo:
            load_suite(config)
        issue = excinfo.value.issues[0]
        assert issue.field == "dataset.sample.by"
        assert message in issue.message

    # without checking the dataset (compare/report read only `stats`) a bad sample is not an error
    assert load_config(config, check_dataset=False).config.dataset.sample is not None
