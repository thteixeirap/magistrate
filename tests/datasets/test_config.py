"""Reading `magistrate.yaml` from disk."""

from pathlib import Path

import pytest

from magistrate.datasets import DatasetError
from magistrate.datasets.config import load_config
from magistrate_contracts import ShellTarget
from tests.datasets.helpers import chronicle_suite, suite_config, write


def test_chronicle_config(tmp_path: Path) -> None:
    config_path = chronicle_suite(tmp_path)

    loaded = load_config(config_path)

    assert isinstance(loaded.config.target, ShellTarget)
    assert loaded.config.dataset.refs == ["input.fixture"]
    assert loaded.root == tmp_path.resolve()
    assert loaded.path == config_path.resolve()
    assert loaded.dataset_path == (tmp_path / "evals/datasets/coding-tasks.yaml").resolve()


def test_paths_do_not_depend_on_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = chronicle_suite(tmp_path / "repo")
    expected = load_config(config_path).dataset_path
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")

    assert load_config(Path("..") / "repo" / "magistrate.yaml").dataset_path == expected


def test_typo_names_file_and_field(tmp_path: Path) -> None:
    write(tmp_path / "cases.jsonl", "")
    config_path = write(tmp_path / "magistrate.yaml", suite_config() + "run: {concurency: 16}\n")

    with pytest.raises(DatasetError) as excinfo:
        load_config(config_path)

    [issue] = excinfo.value.issues
    assert issue.file == config_path.absolute()
    assert issue.field == "run.concurency"
    assert "magistrate.yaml" in str(issue)


def test_root_must_be_a_mapping(tmp_path: Path) -> None:
    config_path = write(tmp_path / "magistrate.yaml", "- suite: demo\n")

    with pytest.raises(DatasetError, match="config must be a mapping"):
        load_config(config_path)


def test_empty_config(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="config is empty"):
        load_config(write(tmp_path / "magistrate.yaml", "# nothing\n"))


def test_yaml_error_in_config_has_line(tmp_path: Path) -> None:
    config_path = write(tmp_path / "magistrate.yaml", suite_config() + "suite: other\n")

    with pytest.raises(DatasetError, match="duplicate key 'suite'") as excinfo:
        load_config(config_path)

    assert excinfo.value.issues[0].line == 5


def test_missing_config_shows_path(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="file not found") as excinfo:
        load_config(tmp_path / "magistrate.yaml")

    assert excinfo.value.issues[0].file == tmp_path / "magistrate.yaml"


def test_config_that_is_a_directory(tmp_path: Path) -> None:
    (tmp_path / "magistrate.yaml").mkdir()

    with pytest.raises(DatasetError, match="is a directory"):
        load_config(tmp_path / "magistrate.yaml")


def test_config_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "magistrate.yaml"
    path.write_bytes(b"suite: demo\nname: \xff\n")

    with pytest.raises(DatasetError, match="not valid UTF-8") as excinfo:
        load_config(path)

    assert excinfo.value.issues[0].line == 2


def test_missing_dataset_shows_resolved_path(tmp_path: Path) -> None:
    config_path = write(tmp_path / "magistrate.yaml", suite_config("data/cases.jsonl"))

    with pytest.raises(DatasetError) as excinfo:
        load_config(config_path)

    [issue] = excinfo.value.issues
    assert issue.field == "dataset.path"
    assert str(tmp_path.resolve() / "data" / "cases.jsonl") in issue.message


@pytest.mark.parametrize("dataset_path", ["../cases.jsonl", "/etc/passwd"])
def test_dataset_path_must_stay_inside(tmp_path: Path, dataset_path: str) -> None:
    write(tmp_path / "cases.jsonl", "")
    config_path = write(tmp_path / "suite" / "magistrate.yaml", suite_config(dataset_path))

    with pytest.raises(DatasetError) as excinfo:
        load_config(config_path)

    assert excinfo.value.issues[0].field == "dataset.path"


def test_dataset_path_that_is_a_directory(tmp_path: Path) -> None:
    (tmp_path / "cases.jsonl").mkdir()
    config_path = write(tmp_path / "magistrate.yaml", suite_config())

    with pytest.raises(DatasetError, match="not a file"):
        load_config(config_path)
