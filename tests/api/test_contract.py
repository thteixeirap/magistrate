"""Snapshots of the responses the dashboard reads (design D7).

The files in `tests/api/contract/` are checked by the dashboard's `tsc` (`satisfies`). A response
that changes shape fails here until the snapshots are rewritten with `MAGISTRATE_UPDATE_CONTRACT=1`.
"""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from magistrate_api.api import Settings, create_app
from tests.api.helpers import make_run

CONTRACT_DIR = Path(__file__).parent / "contract"
UPDATE = "MAGISTRATE_UPDATE_CONTRACT"
CHRONICLE_UI = "http://localhost:3000/tasks"


@pytest.fixture
def api(database_url: str, tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(database_url=database_url, artifacts_dir=tmp_path / "artifacts")
    with TestClient(create_app(settings)) as client:
        yield client


def check(name: str, data: Any) -> None:  # noqa: ANN401
    path = CONTRACT_DIR / f"{name}.json"
    text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if os.environ.get(UPDATE) == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert path.exists(), f"{path} is missing: run with {UPDATE}=1 to record it"
    assert json.loads(path.read_text(encoding="utf-8")) == data, (
        f"{name}.json differs from the response; rewrite it with {UPDATE}=1 if intended"
    )


def test_contract_snapshots(api: TestClient) -> None:
    base = make_run(
        1, {"a": 1.0, "b": 0.5, "c": 0.0}, latencies=[10, 20, 30], output="four", trace_url=None
    )
    head = make_run(
        2,
        {"a": 0.0, "b": 0.5, "c": 0.5},
        latencies=[15, 25, 90],
        output="five",
        trace_url=CHRONICLE_UI,
    )
    for run in (base, head):
        assert api.post("/runs", content=run.model_dump_json()).status_code == 201

    check("suites", api.get("/suites").json())
    check("history", api.get("/suites/demo/history").json())
    check("compare", api.get("/compare", params={"base": base.run_id, "head": head.run_id}).json())
    check("run", api.get(f"/runs/{head.run_id}").json())
