"""Loading a rubric file (llm-judge D4).

The file is strict YAML (or JSON) validated by the `Rubric` contract. Its hash is the SHA-256
of the canonical JSON of the validated model, not of the file bytes: reformatting the YAML or
editing a comment keeps the hash; changing any field changes it.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from magistrate.datasets._json import StrictJsonError, loads_strict
from magistrate.datasets._paths import PathRuleError, resolve_inside
from magistrate.datasets._yaml import YamlDocument, YamlError, compose
from magistrate.datasets.hashing import canonical_json
from magistrate.metrics.base import MetricParamError
from magistrate_contracts import Rubric

__all__ = ["LoadedRubric", "load_rubric", "rubric_hash"]

_SUFFIXES = {".json": "json", ".yaml": "yaml", ".yml": "yaml"}


@dataclass(frozen=True, slots=True)
class LoadedRubric:
    rubric: Rubric
    hash: str
    path: str
    """As written in the config, for messages."""


def rubric_hash(rubric: Rubric) -> str:
    """Hash of the validated rubric; `include_trajectory` is left out when false, so a rubric
    written before contracts 0.10.0 keeps its hash."""
    data = rubric.model_dump(mode="json")
    if not data.get("include_trajectory"):
        data.pop("include_trajectory", None)
    return "sha256:" + hashlib.sha256(canonical_json(data)).hexdigest()


def _problem(raw: str, message: str) -> MetricParamError:
    return MetricParamError("rubric", f"{raw}: {message}")


def load_rubric(root: Path, raw: str) -> LoadedRubric:
    """Read and validate the rubric at `raw` (relative to `root`, inside it)."""
    try:
        path, _ = resolve_inside(root, raw)
    except PathRuleError as exc:
        raise MetricParamError("rubric", str(exc)) from None
    syntax = _SUFFIXES.get(path.suffix.lower())
    if syntax is None:
        raise _problem(raw, "must be a .yaml, .yml or .json file")
    try:
        text = path.read_text(encoding="utf-8").removeprefix("﻿")
    except (OSError, UnicodeDecodeError) as exc:
        raise _problem(raw, f"cannot read: {exc}") from None
    try:
        if syntax == "json":
            data = loads_strict(text)
        else:
            document = compose(text)
            data = YamlDocument.construct(document.root) if document.root is not None else None
    except (StrictJsonError, YamlError) as exc:
        raise _problem(raw, str(exc)) from None
    try:
        rubric = Rubric.model_validate(data)
    except ValidationError as exc:
        found = []
        for error in exc.errors(include_url=False):
            where = ".".join(str(part) for part in error["loc"])
            message = str(error["msg"]).removeprefix("Value error, ")
            found.append(f"{where}: {message}" if where else message)
        raise _problem(raw, "; ".join(found)) from None
    return LoadedRubric(rubric=rubric, hash=rubric_hash(rubric), path=raw)
