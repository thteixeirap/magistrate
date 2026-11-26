"""Shared helpers for the dataset loader tests."""

import json
from collections.abc import Iterable
from pathlib import Path

CHRONICLE_CONFIG = """\
schema_version: 1
suite: chronicle-coding-tasks
target:
  kind: shell
  command: ["uv", "run", "chronicle", "eval-case"]
  mode: hybrid
run:
  timeout_s: 900
dataset:
  path: evals/datasets/coding-tasks.yaml
  refs: [input.fixture]
metrics:
  - { name: reviewer_score, kind: builtin.field, field: reviewer_score, critical: true }
  - { name: success, kind: builtin.field, field: tests_passed }
  - { name: iterations, kind: builtin.field, field: iterations, direction: lower_is_better }
  - { name: cost, kind: builtin.cost, direction: lower_is_better }
"""

CHRONICLE_DATASET = """\
# Coding tasks over fixtures (Chronicle EV-1).
- id: fizzbuzz-py-001
  input:
    fixture: fixtures/fizzbuzz-py
    task: Implement fizzbuzz
  tags: [py]
"""


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def write_jsonl(path: Path, cases: Iterable[object]) -> Path:
    return write(path, "".join(json.dumps(case) + "\n" for case in cases))


def suite_config(dataset_path: str = "cases.jsonl", refs: Iterable[str] = ()) -> str:
    refs_yaml = json.dumps(list(refs))
    return (
        "suite: demo\n"
        "target: {kind: shell, command: [agent]}\n"
        f"dataset: {{path: {json.dumps(dataset_path)}, refs: {refs_yaml}}}\n"
        "metrics: [{name: exact, kind: builtin.exact_match}]\n"
    )


def chronicle_suite(root: Path) -> Path:
    """The Chronicle layout of PRD §7.2: config at the root, dataset and fixture below it."""
    write(root / "evals" / "datasets" / "coding-tasks.yaml", CHRONICLE_DATASET)
    write(root / "fixtures" / "fizzbuzz-py" / "fizzbuzz.py", "def fizzbuzz(n): ...\n")
    write(root / "fixtures" / "fizzbuzz-py" / "tests" / "test_fizzbuzz.py", "def test(): ...\n")
    return write(root / "magistrate.yaml", CHRONICLE_CONFIG)
