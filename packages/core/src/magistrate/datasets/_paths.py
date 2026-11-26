"""Path rules shared by `dataset.path` and the references (design D6).

A path written in a config or a case is relative to the config directory, must exist and must
stay inside that directory once symbolic links are resolved. The canonical form of a path is
POSIX and relative to the config directory, so it does not depend on where the checkout lives.
"""

import os
from pathlib import Path, PurePosixPath, PureWindowsPath

__all__ = ["PathRuleError", "is_absolute", "resolve_inside"]


class PathRuleError(ValueError):
    """A path that breaks the rules; the message says which and shows the resolved path."""


def is_absolute(raw: str) -> bool:
    """Absolute on any platform: `/etc`, `C:\\x`, `C:x`, `\\\\server\\share` or `\\x`."""
    return PurePosixPath(raw).is_absolute() or bool(PureWindowsPath(raw).anchor)


def resolve_inside(root: Path, raw: str) -> tuple[Path, str]:
    """Resolve `raw` against `root` (already resolved): `(absolute path, relative POSIX path)`."""
    if not raw:
        msg = "path is empty"
        raise PathRuleError(msg)
    if is_absolute(raw):
        msg = f"path must be relative to the config directory, got {raw!r}"
        raise PathRuleError(msg)
    candidate = root / raw
    outside = f"{raw!r} is outside the config directory ({root})"
    if not Path(os.path.normpath(candidate)).is_relative_to(root):
        raise PathRuleError(outside)
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError:
        msg = f"not found: {Path(os.path.normpath(candidate))}"
        raise PathRuleError(msg) from None
    except OSError as exc:
        msg = f"cannot resolve {Path(os.path.normpath(candidate))}: {exc.strerror or exc}"
        raise PathRuleError(msg) from None
    if not resolved.is_relative_to(root):
        raise PathRuleError(f"{outside}: a symbolic link points to {resolved}")
    relative = resolved.relative_to(root).as_posix()
    return resolved, relative
