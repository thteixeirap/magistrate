"""Reading text files as UTF-8, with every failure turned into a `DatasetError`."""

from pathlib import Path

from pydantic import ValidationError

from magistrate.datasets.errors import DatasetError, Issue

__all__ = ["read_text", "validation_issues"]

_BOM = "\ufeff"


def read_text(path: Path) -> str:
    """The content of `path` decoded as UTF-8, without a leading BOM."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise DatasetError([Issue(file=path, message="file not found")]) from None
    except IsADirectoryError:
        raise DatasetError([Issue(file=path, message="is a directory, not a file")]) from None
    except OSError as exc:
        raise DatasetError([Issue(file=path, message=f"cannot read: {exc.strerror}")]) from None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        line = data[: exc.start].count(b"\n") + 1
        issue = Issue(file=path, line=line, message="file is not valid UTF-8")
        raise DatasetError([issue]) from None
    return text.removeprefix(_BOM)


def validation_issues(
    exc: ValidationError,
    file: Path,
    *,
    line: int | None = None,
    item: int | None = None,
    case_id: str | None = None,
) -> list[Issue]:
    """One `Issue` per Pydantic error, with the dotted field path (`run.concurrency`)."""
    issues = []
    for error in exc.errors(include_url=False):
        field = ".".join(str(part) for part in error["loc"]) or None
        issues.append(
            Issue(
                file=file,
                line=line,
                item=item,
                case_id=case_id,
                field=field,
                message=error["msg"].removeprefix("Value error, "),
            )
        )
    return issues
