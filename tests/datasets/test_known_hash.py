"""The `dataset_hash` of a committed reference suite is pinned (ADR-0003).

If this test fails, the hash algorithm (or a dependency that feeds it, such as Pydantic's
`model_dump`) changed: every recorded baseline stops matching. Either revert the change, or
bump the algorithm version in `magistrate.datasets.hashing`, update ADR-0003 and this value in
the same pull request.
"""

import shutil
from pathlib import Path

from magistrate.datasets import load_suite

REFERENCE = Path(__file__).parent / "data" / "reference"

REFERENCE_HASH = "sha256:78e4578779f873930c63b45457c1b3de797b309c2873c3e2617e846ba85a8852"
FIXTURE_DIGEST = "sha256:5073494d772d95c2a6a458eaa40faefbf0fe39af390a48b47395b631e54b7057"


def test_reference_hash_is_pinned() -> None:
    dataset = load_suite(REFERENCE / "magistrate.yaml").dataset

    assert dataset.hash == REFERENCE_HASH
    assert [(ref.path, ref.digest, ref.files) for ref in dataset.refs] == [
        ("fixtures/fizzbuzz-py", FIXTURE_DIGEST, 2)
    ]


def test_reference_hash_survives_generated_files(tmp_path: Path) -> None:
    copy = shutil.copytree(REFERENCE, tmp_path / "checkout")
    generated = copy / "fixtures" / "fizzbuzz-py" / "__pycache__"
    generated.mkdir()
    (generated / "fizzbuzz.cpython-313.pyc").write_bytes(b"\0")
    (copy / "fixtures" / "fizzbuzz-py" / ".pytest_cache").mkdir()

    assert load_suite(copy / "magistrate.yaml").dataset.hash == REFERENCE_HASH
