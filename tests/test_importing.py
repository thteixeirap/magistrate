"""Importing recorded executions as regression cases (DS-07, ADR-0018)."""

import json
from pathlib import Path

import pytest

from magistrate.datasets import load_suite
from magistrate.datasets.reader import read_cases
from magistrate.importing import (
    JSONL,
    JsonlImporter,
    RunImportError,
    append_cases,
    execution_to_case,
    load_executions,
    to_cases,
)
from magistrate_contracts import Case, PluginContext, PluginParamError, RecordedExecution

REF = {"system": "chronicle", "id": "task_01", "url": "http://localhost:3000/tasks/task_01"}


def execution(**fields: object) -> RecordedExecution:
    return RecordedExecution.model_validate(
        {"trace_ref": REF, "input": {"task": "t"}, "output": "wrong"} | fields
    )


def write_lines(path: Path, *lines: str) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def importer(root: Path, **params: object) -> JsonlImporter:
    return JSONL.build(params, PluginContext(root=root, environ={}))  # type: ignore[arg-type]


# ------------------------------------------------------------------ builtin.jsonl


def test_reads_one_execution_per_line_in_order(tmp_path: Path) -> None:
    first = json.dumps({"trace_ref": REF, "input": {"a": 1}})
    second = json.dumps({"trace_ref": {"system": "x", "id": "2"}, "input": {"a": 2}})
    write_lines(tmp_path / "runs.jsonl", first, "", second)

    found = importer(tmp_path, path="runs.jsonl").executions()

    assert [e.trace_ref.id for e in found] == ["task_01", "2"]


def test_invalid_line_names_file_line_and_field(tmp_path: Path) -> None:
    ok = json.dumps({"trace_ref": REF, "input": {}})
    write_lines(tmp_path / "runs.jsonl", ok, json.dumps({"input": {}}))

    with pytest.raises(RunImportError, match=r"runs\.jsonl:2: trace_ref"):
        importer(tmp_path, path="runs.jsonl").executions()


def test_invalid_json_and_missing_file(tmp_path: Path) -> None:
    write_lines(tmp_path / "runs.jsonl", "{nope")

    with pytest.raises(RunImportError, match=r"runs\.jsonl:1"):
        importer(tmp_path, path="runs.jsonl").executions()
    with pytest.raises(RunImportError, match=r"gone\.jsonl: cannot read"):
        importer(tmp_path, path="gone.jsonl").executions()


@pytest.mark.parametrize(
    ("params", "param"),
    [({}, "path"), ({"path": ""}, "path"), ({"path": "a", "x": "y"}, "x")],
)
def test_parameters_are_checked(tmp_path: Path, params: dict[str, str], param: str) -> None:
    with pytest.raises(PluginParamError) as excinfo:
        importer(tmp_path, **params)

    assert excinfo.value.param == param


def test_a_failing_plugin_is_reported_with_its_kind() -> None:
    class Boom:
        def executions(self) -> list[RecordedExecution]:
            msg = "store down"
            raise ConnectionError(msg)

    with pytest.raises(RunImportError, match=r"importer 'acme\.x' failed: ConnectionError: store"):
        load_executions(Boom(), "acme.x")


def test_plugin_dicts_are_validated_and_bad_items_are_reported() -> None:
    # Regression: a plugin yielding dicts crashed the CLI with an AttributeError.
    class Dicts:
        def executions(self) -> list[object]:
            return [{"trace_ref": REF, "input": {"task": "t"}}, {"input": {"task": "t"}}]

    with pytest.raises(RunImportError, match=r"invalid execution \(item 2\): trace_ref"):
        load_executions(Dicts(), "acme.x")  # type: ignore[arg-type]

    class GoodDicts:
        def executions(self) -> list[object]:
            return [{"trace_ref": REF, "input": {"task": "t"}}]

    [found] = load_executions(GoodDicts(), "acme.x")  # type: ignore[arg-type]
    assert isinstance(found, RecordedExecution)


# ------------------------------------------------------------------ execution -> case


def test_id_is_derived_from_the_trace_ref() -> None:
    ref = {"system": "Chronicle", "id": "task_01/ABC"}

    case = execution_to_case(execution(trace_ref=ref))

    assert case.id == "chronicle-task_01-abc"


def test_suggested_case_id_wins() -> None:
    assert execution_to_case(execution(case_id="my-case")).id == "my-case"


def test_long_derived_ids_are_cut_at_128() -> None:
    case = execution_to_case(execution(trace_ref={"system": "c", "id": "x" * 300}))

    assert len(case.id) == 128


def test_origin_and_tags() -> None:
    case = execution_to_case(
        execution(tags=["from-exec", "imported"], metadata={"imported_from": "old", "k": 1}),
        tags=["batch-1", "from-exec"],
    )

    assert case.tags == ["from-exec", "imported", "batch-1"]
    assert case.metadata == {"k": 1, "imported_from": REF}


def test_expected_stays_empty_by_default_and_can_come_from_the_output() -> None:
    assert execution_to_case(execution()).expected is None
    assert execution_to_case(execution(), expected_from_output=True).expected == "wrong"
    own = execution(expected="right")
    assert execution_to_case(own, expected_from_output=True).expected == "right"


def test_a_case_that_does_not_validate_names_the_execution() -> None:
    with pytest.raises(RunImportError, match=r"execution !/\?: id:"):
        execution_to_case(execution(trace_ref={"system": "!", "id": "?"}))


def test_repeated_ids_in_the_batch_are_an_error() -> None:
    batch = [execution(case_id="same"), execution(case_id="same")]

    with pytest.raises(RunImportError, match="repeated case ids: same"):
        to_cases(batch)


# ------------------------------------------------------------------ writing


def cases_of(*ids: str) -> list[Case]:
    return to_cases([execution(case_id=i) for i in ids])


def test_creates_the_file_and_the_directories(tmp_path: Path) -> None:
    path = tmp_path / "datasets" / "regressions.jsonl"

    result = append_cases(cases_of("a", "b"), path)

    assert [case.id for case in result.added] == ["a", "b"]
    assert [located.case.id for located in read_cases(path)] == ["a", "b"]
    line = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert line["metadata"]["imported_from"] == REF
    assert "schema_version" not in line


def test_importing_again_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    append_cases(cases_of("a", "b"), path)
    before = path.read_bytes()

    again = append_cases(cases_of("a", "b"), path)

    assert path.read_bytes() == before
    assert again.added == ()
    assert again.skipped == ("a", "b")


def test_appends_only_the_new_cases_keeping_the_old_lines(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    old = json.dumps(
        {"id": "old", "input": {"q": 1}, "metadata": {"imported_from": REF}}, indent=None
    )
    path.write_text(old, encoding="utf-8")  # no trailing newline

    result = append_cases(cases_of("old", "new"), path)

    assert [case.id for case in result.added] == ["new"]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == old
    assert len(lines) == 2


def test_same_id_from_another_execution_is_an_error_not_a_skip(tmp_path: Path) -> None:
    # Regression: `run/1` and `run-1` share the slug `sys-run-1`; the second import used to be
    # reported as "skipped" and the new regression case was lost.
    path = tmp_path / "r.jsonl"
    first = to_cases([execution(trace_ref={"system": "sys", "id": "run/1"})])
    append_cases(first, path)
    before = path.read_bytes()
    second = to_cases([execution(trace_ref={"system": "sys", "id": "run-1"})])
    assert second[0].id == first[0].id == "sys-run-1"

    with pytest.raises(RunImportError, match=r"already has case\(s\) sys-run-1 from another"):
        append_cases(second, path)
    assert path.read_bytes() == before


def test_a_hand_written_case_with_the_same_id_is_an_error(tmp_path: Path) -> None:
    path = write_lines(tmp_path / "r.jsonl", json.dumps({"id": "a", "input": {"q": 1}}))

    with pytest.raises(RunImportError, match="from another source"):
        append_cases(cases_of("a"), path)


def test_the_file_keeps_its_mode(tmp_path: Path) -> None:
    # Regression: mkstemp creates 0600 and os.replace used to leave the dataset unreadable by
    # group and others after an import.
    path = write_lines(tmp_path / "r.jsonl", json.dumps({"id": "x", "input": {"q": 1}}))
    path.chmod(0o644)

    append_cases(cases_of("a"), path)

    assert path.stat().st_mode & 0o777 == 0o644


def test_a_new_file_gets_the_umask_default(tmp_path: Path) -> None:
    import os

    old = os.umask(0o022)
    try:
        path = tmp_path / "new.jsonl"
        append_cases(cases_of("a"), path)
    finally:
        os.umask(old)

    assert path.stat().st_mode & 0o777 == 0o644


def test_yaml_destination_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RunImportError, match="only JSONL"):
        append_cases(cases_of("a"), tmp_path / "r.yaml")


def test_invalid_existing_file_is_not_touched(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text('{"id": "a"}\n', encoding="utf-8")  # no input

    with pytest.raises(RunImportError, match="problem"):
        append_cases(cases_of("b"), path)

    assert path.read_text(encoding="utf-8") == '{"id": "a"}\n'


def test_an_empty_existing_file_is_fine(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text("", encoding="utf-8")

    append_cases(cases_of("a"), path)

    assert len(read_cases(path)) == 1


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "r.jsonl"

    result = append_cases(cases_of("a"), path, dry_run=True)

    assert [case.id for case in result.added] == ["a"]
    assert not path.parent.exists()


def test_a_write_failure_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")

    with pytest.raises(RunImportError, match="cannot write"):
        append_cases(cases_of("a"), blocker / "r.jsonl")


def test_the_imported_dataset_loads_as_a_suite(tmp_path: Path) -> None:
    append_cases(cases_of("a", "b"), tmp_path / "regressions.jsonl")
    (tmp_path / "magistrate.yaml").write_text(
        "suite: demo\n"
        "target: {kind: shell, command: [agent]}\n"
        "dataset: {path: regressions.jsonl}\n"
        "metrics: [{name: m, kind: builtin.exact_match}]\n",
        encoding="utf-8",
    )

    suite = load_suite(tmp_path / "magistrate.yaml")

    assert [case.id for case in suite.dataset.cases] == ["a", "b"]
    assert suite.dataset.cases[0].tags == ["imported"]
