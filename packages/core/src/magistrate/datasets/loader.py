"""Entry point of the loader: config + dataset + references + `dataset_hash` (design D7)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from magistrate.datasets.config import load_config
from magistrate.datasets.errors import DatasetError, Issue
from magistrate.datasets.hashing import dataset_hash
from magistrate.datasets.reader import read_cases
from magistrate.datasets.refs import ResolvedRef, resolve_refs
from magistrate.datasets.selection import select_cases
from magistrate_contracts import Case, SuiteConfig

__all__ = ["Dataset", "Suite", "load_dataset", "load_suite"]


@dataclass(frozen=True, slots=True)
class Dataset:
    """Validated cases in file order, their resolved references and the `dataset_hash`."""

    path: Path
    cases: tuple[Case, ...]
    refs: tuple[ResolvedRef, ...]
    hash: str
    total_cases: int
    """Cases of the dataset file before the selection; `cases` holds the selected ones."""

    @property
    def referenced_paths(self) -> tuple[str, ...]:
        """Distinct referenced paths, relative to the config directory, sorted."""
        return tuple(sorted({ref.path for ref in self.refs}))


@dataclass(frozen=True, slots=True)
class Suite:
    """A loaded suite: what the runner needs to start (DS-01 to DS-04)."""

    config_path: Path
    root: Path
    config: SuiteConfig
    dataset: Dataset


def load_dataset(path: Path, *, root: Path | None = None, refs: Sequence[str] = ()) -> Dataset:
    """Load a dataset file; references resolve against `root` (default: the file's directory).

    References are resolved only when every case is valid: resolving the paths of invalid cases
    would only add noise to the errors.
    """
    dataset_path = Path(path).absolute()
    base = (root if root is not None else dataset_path.parent).resolve()
    located = read_cases(dataset_path)
    resolved, issues = resolve_refs(base, dataset_path, located, refs)
    if issues:
        raise DatasetError(sorted(issues, key=lambda issue: issue.line or 0))
    cases = tuple(entry.case for entry in located)
    digests = {ref.path: ref.digest for ref in resolved}
    return Dataset(
        path=dataset_path,
        cases=cases,
        refs=resolved,
        hash=dataset_hash(cases, digests),
        total_cases=len(cases),
    )


def _select(dataset: Dataset, config: SuiteConfig, tags: Collection[str]) -> Dataset:
    """Apply the tag filter and `dataset.sample`; the hash covers only what was selected (D7)."""
    sample = config.dataset.sample
    if not tags and sample is None:
        return dataset
    selected = select_cases(dataset.cases, tags=tags, sample=sample)
    if not selected:
        wanted = ", ".join(sorted(set(tags)))
        message = f"no case has any of the requested tags: {wanted}"
        raise DatasetError([Issue(file=dataset.path, message=message)])
    ids = {case.id for case in selected}
    refs = tuple(ref for ref in dataset.refs if ref.case_id in ids)
    digests = {ref.path: ref.digest for ref in refs}
    return replace(dataset, cases=selected, refs=refs, hash=dataset_hash(selected, digests))


def load_suite(config_path: Path, *, tags: Collection[str] = ()) -> Suite:
    """Read the suite config and its dataset; raises `DatasetError` with every problem found.

    The whole dataset is validated; then `tags` (any of them) and `dataset.sample` select the
    cases, and `dataset_hash` covers only those (DS-06).
    """
    loaded = load_config(config_path)
    dataset = load_dataset(loaded.dataset_path, root=loaded.root, refs=loaded.config.dataset.refs)
    dataset = _select(dataset, loaded.config, tags)
    return Suite(config_path=loaded.path, root=loaded.root, config=loaded.config, dataset=dataset)
