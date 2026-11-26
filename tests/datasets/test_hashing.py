"""Digests of referenced paths (design D3 and D5)."""

import os
from pathlib import Path

import pytest

from magistrate.datasets.hashing import canonical_json, digest_path
from tests.datasets.helpers import write


@pytest.fixture
def fixture(tmp_path: Path) -> Path:
    root = tmp_path / "fizzbuzz-py"
    write(root / "fizzbuzz.py", "def fizzbuzz(n): ...\n")
    write(root / "tests" / "test_fizzbuzz.py", "def test(): ...\n")
    return root


def test_canonical_json_is_compact_sorted_utf8() -> None:
    assert canonical_json({"b": [1, 1.0, None], "a": "ç"}) == '{"a":"ç","b":[1,1.0,null]}'.encode()


def test_canonical_json_rejects_nan() -> None:
    with pytest.raises(ValueError, match="not JSON compliant"):
        canonical_json({"a": float("nan")})


def test_file_digest_depends_on_content(tmp_path: Path) -> None:
    first = digest_path(write(tmp_path / "a.txt", "x"))
    same = digest_path(write(tmp_path / "b.txt", "x"))
    other = digest_path(write(tmp_path / "c.txt", "y"))

    assert first == same
    assert first.files == 1
    assert first.value != other.value


def test_file_and_directory_never_collide(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    write(tmp_path / "f", "")

    assert digest_path(tmp_path / "empty").value != digest_path(tmp_path / "f").value


def test_tree_digest_counts_files(fixture: Path) -> None:
    assert digest_path(fixture).files == 2


@pytest.mark.parametrize(
    "generated",
    [
        "__pycache__/fizzbuzz.cpython-313.pyc",
        ".pytest_cache/v/cache/lastfailed",
        "tests/__pycache__/x.pyc",
        "stray.pyc",
        ".DS_Store",
        ".git/HEAD",
        ".hg/x",
        ".svn/x",
        ".mypy_cache/x",
        ".ruff_cache/x",
        ".hypothesis/x",
        ".venv/bin/python",
        "node_modules/x/index.js",
    ],
)
def test_generated_entries_are_ignored(fixture: Path, generated: str) -> None:
    before = digest_path(fixture)
    write(fixture / generated, "junk")

    assert digest_path(fixture) == before


def test_empty_directory_is_ignored(fixture: Path) -> None:
    before = digest_path(fixture)
    (fixture / "empty" / "nested").mkdir(parents=True)

    assert digest_path(fixture) == before


def test_permission_is_ignored(fixture: Path) -> None:
    before = digest_path(fixture)
    (fixture / "fizzbuzz.py").chmod(0o755)

    assert digest_path(fixture) == before


def test_mtime_is_ignored(fixture: Path) -> None:
    before = digest_path(fixture)
    os.utime(fixture / "fizzbuzz.py", (0, 0))

    assert digest_path(fixture) == before


@pytest.mark.parametrize(
    "change",
    [
        lambda root: write(root / "fizzbuzz.py", "def fizzbuzz(n): pass\n"),
        lambda root: (root / "fizzbuzz.py").rename(root / "fb.py"),
        lambda root: write(root / "README.md", ""),
        lambda root: (root / "tests" / "test_fizzbuzz.py").unlink(),
        lambda root: write(root / "pycache" / "x", ""),
    ],
    ids=["content", "rename", "add", "remove", "similar-name-not-ignored"],
)
def test_tree_changes_change_the_digest(fixture: Path, change: object) -> None:
    before = digest_path(fixture)
    assert callable(change)
    change(fixture)

    assert digest_path(fixture).value != before.value


def test_symlink_is_hashed_by_target_not_followed(fixture: Path) -> None:
    os.symlink("fizzbuzz.py", fixture / "link.py")
    with_link = digest_path(fixture)

    assert with_link.files == 3
    (fixture / "link.py").unlink()
    os.symlink("tests", fixture / "link.py")
    assert digest_path(fixture).value != with_link.value
    write(fixture / "fizzbuzz.py", "changed\n")
    assert digest_path(fixture).files == 3


def test_symlink_to_directory_is_not_followed(fixture: Path, tmp_path: Path) -> None:
    write(tmp_path / "big" / "file", "x" * 100)
    os.symlink(tmp_path / "big", fixture / "big")

    assert digest_path(fixture).files == 3


def test_digest_does_not_depend_on_location(fixture: Path, tmp_path: Path) -> None:
    copy = tmp_path / "elsewhere" / "deep" / "copy"
    copy.parent.mkdir(parents=True)
    os.rename(fixture, copy)
    moved = digest_path(copy)

    os.rename(copy, fixture)
    assert digest_path(fixture) == moved


def test_large_file_is_read_in_chunks(tmp_path: Path) -> None:
    path = tmp_path / "big.bin"
    path.write_bytes(b"\0" * (3 << 20) + b"x")

    assert digest_path(path) != digest_path(write(tmp_path / "other", ""))
