"""Hashes recorded before contracts 0.10.0 stay the same (trace-resolver-and-run-import D7).

The pinned values were computed from the committed examples before `trace_resolvers` and
`include_trajectory` existed. Changing a pin means every stored baseline stops matching.
"""

from pathlib import Path

import yaml

from magistrate.judge.rubric import load_rubric, rubric_hash
from magistrate.runner.artifact import config_data, config_hash
from magistrate_contracts import Rubric, SuiteConfig

ROOT = Path(__file__).resolve().parents[2] / "examples"
CHRONICLE_CONFIG_HASH = "sha256:2d7a629484ba3cfc386ab5d40e4b00f174542b66566a48b00cecc6df5f7c73c0"
JUDGE_CONFIG_HASH = "sha256:99d95e2f6728f5329cb65055e28db4c4e839772cc3e42207796d0733cacab8b2"
RUBRIC_HASH = "sha256:53d1b00236504cfa1bd3a7a09a22346247d84c715eb3b79270d629b01ac918e2"


def load_config(path: Path) -> SuiteConfig:
    return SuiteConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def test_config_hash_of_recorded_configs_is_unchanged() -> None:
    assert config_hash(load_config(ROOT / "chronicle" / "magistrate.yaml")) == CHRONICLE_CONFIG_HASH
    judge = load_config(ROOT / "simple-agent" / "magistrate.judge.yaml")
    assert config_hash(judge) == JUDGE_CONFIG_HASH


def test_empty_trace_resolvers_are_not_hashed() -> None:
    config = load_config(ROOT / "chronicle" / "magistrate.yaml")

    assert "trace_resolvers" not in config_data(config)


def test_configured_trace_resolvers_change_the_hash() -> None:
    config = load_config(ROOT / "chronicle" / "magistrate.yaml")
    data = config.model_dump(mode="json") | {
        "trace_resolvers": {"chronicle": {"kind": "builtin.directory", "params": {"path": "t"}}}
    }
    other = SuiteConfig.model_validate(data)

    assert "trace_resolvers" in config_data(other)
    assert config_hash(other) != CHRONICLE_CONFIG_HASH


def test_rubric_hash_of_a_recorded_rubric_is_unchanged() -> None:
    loaded = load_rubric(ROOT / "simple-agent", "rubrics/tool-choice.yaml")

    assert loaded.hash == RUBRIC_HASH


def test_include_trajectory_changes_the_rubric_hash_only_when_true() -> None:
    base = {"criteria": "x", "scale": {"min": 1, "max": 5}}

    assert rubric_hash(Rubric.model_validate({**base, "include_trajectory": False})) == rubric_hash(
        Rubric.model_validate(base)
    )
    assert rubric_hash(Rubric.model_validate({**base, "include_trajectory": True})) != rubric_hash(
        Rubric.model_validate(base)
    )
