"""Reading `magistrate.yaml` into a `SuiteConfig`, with `dataset.path` resolved (design D6)."""

import os
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from magistrate.datasets._files import read_text, validation_issues
from magistrate.datasets._paths import PathRuleError, resolve_inside
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.datasets.errors import DatasetError, Issue
from magistrate.datasets.selection import sample_issues
from magistrate_contracts import SuiteConfig

__all__ = ["LoadedConfig", "load_config"]


@dataclass(frozen=True, slots=True)
class LoadedConfig:
    """A validated config and where it lives. Paths are absolute and resolved."""

    path: Path
    root: Path
    """The directory of the config: every relative path is resolved against it."""
    config: SuiteConfig
    dataset_path: Path


def load_config(path: Path, *, check_dataset: bool = True) -> LoadedConfig:
    """Read and validate a suite config; raises `DatasetError` with every problem found.

    With `check_dataset` off, `dataset.path` is not resolved nor checked: `dataset_path` is
    only the joined path (for commands that read other sections, such as `stats`).
    """
    config_path = Path(path).absolute()
    text = read_text(config_path)
    try:
        document = compose(text)
        if document.root is None:
            raise DatasetError([Issue(file=config_path, message="config is empty")])
        data = YamlDocument.construct(document.root)
    except YamlError as exc:
        raise DatasetError([Issue(file=config_path, line=exc.line, message=exc.message)]) from None
    if not isinstance(data, dict):
        issue = Issue(file=config_path, line=1, message="config must be a mapping")
        raise DatasetError([issue])
    try:
        config = SuiteConfig.model_validate(data)
    except ValidationError as exc:
        raise DatasetError(validation_issues(exc, config_path)) from None

    root = config_path.parent.resolve()
    issues = sample_issues(config.dataset.sample, config_path)
    if not check_dataset:
        if issues:
            raise DatasetError(issues)
        dataset_path = Path(os.path.normpath(root / config.dataset.path))
        return LoadedConfig(
            path=config_path.resolve(), root=root, config=config, dataset_path=dataset_path
        )
    try:
        dataset_path, _ = resolve_inside(root, config.dataset.path)
    except PathRuleError as exc:
        issue = Issue(file=config_path, field="dataset.path", message=str(exc))
        raise DatasetError([issue, *issues]) from None
    if not dataset_path.is_file():
        issue = Issue(file=config_path, field="dataset.path", message=f"not a file: {dataset_path}")
        raise DatasetError([issue, *issues])
    if issues:
        raise DatasetError(issues)
    return LoadedConfig(
        path=config_path.resolve(), root=root, config=config, dataset_path=dataset_path
    )
